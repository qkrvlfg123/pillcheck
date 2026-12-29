"""5단계 앞에 붙는 normalize: 질문에 쓰인 제품명·약어·옛 이름을 문서의 표현으로 넓힙니다.

왜 필요한가. 이 앱의 검색은 질문 문자열을 그대로 임베딩합니다. 다국어 임베딩이
뜻으로 맞춰 주기는 하지만, '타이레놀'처럼 문서에 한 번도 나오지 않는 상품명은
기댈 글자가 없습니다. 문서는 '아세트아미노펜'이라고만 적혀 있기 때문입니다.

무엇을 하는가. 질문에서 사전의 표제어를 찾아, 문서가 쓰는 표현을 질문 뒤에
덧붙입니다. 바꾸는 것이 아니라 더하는 것입니다.

    타이레놀 하루 최대 용량  →  타이레놀 하루 최대 용량 (아세트아미노펜)

설계에서 정한 것과 그 이유.

- **질문 쪽에만 적용합니다.** 문서 쪽에 동의어를 심어 다시 색인하는 방법도
  있지만, 청크 하나에 여러 이름을 밀어 넣으면 그 청크의 벡터가 주제에서 멀어집니다.
  질문 확장은 색인을 건드리지 않아 되돌리기도 쉽습니다.
- **바꾸지 않고 덧붙입니다.** 사용자가 쓴 말을 지우면, 임베딩이 이미 잘 맞히던
  경우까지 망가집니다. 원래 질문을 앞에 그대로 두어 질문의 중심을 지킵니다.
- **문서가 이미 쓰는 말은 사전에 없습니다.** 사전을 만들 때 걸러 둡니다
  (build_synonyms.py). 이 모듈은 사전에 있는 말만 넓힙니다.
- **덧붙이는 개수에 상한을 둡니다.** 용어를 많이 붙일수록 질문 벡터가 원래
  질문에서 멀어집니다. config.MAX_EXPANSION_TERMS 개까지만 붙입니다.
- **긴 표제어를 먼저 맞힙니다.** 'HbA1c' 가 맞으면 그 안의 'A1c' 는 다시 세지
  않습니다.
"""

import json
import re
from functools import lru_cache

import config

# 한글이 한 글자라도 들어 있는지 봅니다. 들어 있으면 부분 문자열로 찾고,
# 영문·숫자뿐이면 앞뒤가 영문·숫자가 아닌 자리에서만 찾습니다.
HANGUL = re.compile(r"[가-힣ㄱ-ㅎㅏ-ㅣ]")


@lru_cache(maxsize=1)
def load_dictionary() -> dict[str, tuple[str, ...]]:
    """사전 파일을 읽어 '표제어 → 덧붙일 용어들' 표로 만듭니다.

    파일이 없으면 빈 표를 돌려줍니다. 사전이 없다고 앱이 멈추지는 않게 하려는
    것입니다. 이 경우 확장은 아무 일도 하지 않고 질문이 그대로 나갑니다.
    """
    path = config.SYNONYMS_PATH
    if not path.exists():
        return {}

    data = json.loads(path.read_text(encoding="utf-8"))
    table: dict[str, tuple[str, ...]] = {}
    for entry in data.get("entries", []):
        targets = tuple(entry["expand_to"])
        for term in entry["terms"]:
            table[term] = targets
    return table


def _pattern(term: str) -> re.Pattern:
    """영문·숫자로만 된 표제어를 찾을 정규식입니다.

    \\b 를 쓰지 않는 이유는 한글도 낱말 글자로 세기 때문입니다. 'TC가' 에서
    \\bTC\\b 는 맞지 않습니다. 대신 앞뒤가 영문·숫자가 아닌 자리만 봅니다.
    그러면 'TC가' 는 맞고 'OGTTC' 는 맞지 않습니다.
    """
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)


@lru_cache(maxsize=512)
def _compiled(term: str) -> re.Pattern | None:
    return None if HANGUL.search(term) else _pattern(term)


def find_terms(question: str) -> list[tuple[str, tuple[str, ...]]]:
    """질문에 들어 있는 표제어를 긴 것부터 찾습니다.

    이미 맞힌 표제어 안에 들어 있는 짧은 표제어는 건너뜁니다. 같은 말을 두 번
    세어 덧붙이는 용어가 불어나는 것을 막습니다.
    """
    table = load_dictionary()
    squeezed = question.replace(" ", "")
    found: list[tuple[str, tuple[str, ...]]] = []
    matched_text: list[str] = []

    for term in sorted(table, key=len, reverse=True):
        # 띄어쓰기만 다른 표제어('ACE 억제제'와 'ACE억제제')도 같은 것으로 봅니다.
        bare = term.replace(" ", "").lower()
        if any(bare in seen for seen in matched_text):
            continue

        pattern = _compiled(term)
        if pattern is not None:
            hit = pattern.search(question) is not None
        else:
            # 한글 표제어는 조사가 붙어 나오므로 부분 문자열로 찾습니다.
            # 띄어쓰기는 사람마다 달라 공백을 지운 쪽도 함께 봅니다.
            hit = term in question or term.replace(" ", "") in squeezed

        if hit:
            found.append((term, table[term]))
            matched_text.append(bare)
    return found


def expand_query(question: str, max_terms: int | None = None) -> dict:
    """질문을 넓힌 결과를 돌려줍니다.

    돌려주는 값
      query    : 검색에 쓸 질문. 넓힐 것이 없으면 원래 질문 그대로입니다.
      original : 원래 질문.
      matched  : 질문에서 찾은 (표제어, 덧붙일 용어들) 목록.
      added    : 실제로 덧붙인 용어들.
    """
    max_terms = config.MAX_EXPANSION_TERMS if max_terms is None else max_terms
    matched = find_terms(question)

    squeezed = question.replace(" ", "").lower()
    added: list[str] = []
    for _, targets in matched:
        for target in targets:
            # 질문에 이미 들어 있는 말은 덧붙여도 바뀌는 것이 없습니다.
            if target.replace(" ", "").lower() in squeezed:
                continue
            if target in added:
                continue
            added.append(target)

    added = added[:max_terms]
    query = f"{question} ({', '.join(added)})" if added else question
    return {"query": query, "original": question, "matched": matched, "added": added}

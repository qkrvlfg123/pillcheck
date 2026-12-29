"""동의어·약어 확장(rag/normalize.py)의 단위 테스트.

임베딩 모델을 부르지 않으므로 모델을 내려받지 않아도 돌아갑니다.
"""

import json

import pytest

import config
from rag import normalize
from rag.normalize import expand_query, find_terms, load_dictionary


@pytest.fixture(autouse=True)
def _clear_cache():
    """사전은 lru_cache 로 한 번만 읽으므로, 테스트마다 비워 둡니다."""
    load_dictionary.cache_clear()
    yield
    load_dictionary.cache_clear()


def _write_dictionary(tmp_path, entries):
    path = tmp_path / "synonyms.json"
    path.write_text(json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def fake_dict(tmp_path, monkeypatch):
    """테스트용 작은 사전으로 바꿔 끼웁니다. 실제 사전이 바뀌어도 테스트가 흔들리지 않게 합니다."""
    path = _write_dictionary(
        tmp_path,
        [
            {"terms": ["타이레놀", "paracetamol"], "expand_to": ["아세트아미노펜"]},
            {"terms": ["HbA1c", "A1c"], "expand_to": ["당화혈색소"]},
            {"terms": ["TC"], "expand_to": ["총콜레스테롤"]},
            {"terms": ["피 묽어지는 약"], "expand_to": ["항응고제", "와파린"]},
        ],
    )
    monkeypatch.setattr(config, "SYNONYMS_PATH", path)
    load_dictionary.cache_clear()
    return path


# --- 기본 동작 ---------------------------------------------------------------

def test_한글_표제어는_조사가_붙어도_찾는다(fake_dict):
    result = expand_query("타이레놀은 하루에 얼마까지 먹어도 돼?")
    assert result["added"] == ["아세트아미노펜"]
    assert result["query"].startswith("타이레놀은 하루에")
    assert "아세트아미노펜" in result["query"]


def test_원래_질문을_지우지_않고_덧붙인다(fake_dict):
    question = "타이레놀 최대 용량"
    result = expand_query(question)
    assert result["query"].startswith(question)
    assert result["original"] == question


def test_맞는_표제어가_없으면_질문이_그대로다(fake_dict):
    result = expand_query("폭염경보는 언제 발표돼?")
    assert result["added"] == []
    assert result["query"] == "폭염경보는 언제 발표돼?"


def test_확장_대상이_여러_개면_모두_붙인다(fake_dict):
    result = expand_query("피 묽어지는 약 먹을 때 주의할 음식")
    assert result["added"] == ["항응고제", "와파린"]


# --- 영문 약어의 경계 ---------------------------------------------------------

def test_영문_약어는_한글_조사가_붙어도_찾는다(fake_dict):
    # \b 를 쓰면 한글도 낱말 글자라 'TC가' 에서 맞지 않습니다.
    assert expand_query("TC가 240 이상이면?")["added"] == ["총콜레스테롤"]


def test_영문_약어가_다른_낱말_안에_있으면_찾지_않는다(fake_dict):
    # 'OGTTC' 안의 'TC' 를 약어로 세면 엉뚱한 용어가 붙습니다.
    assert expand_query("OGTTC 라는 검사가 있어?")["added"] == []


def test_영문_표제어는_대소문자를_가리지_않는다(fake_dict):
    assert expand_query("PARACETAMOL 복용량")["added"] == ["아세트아미노펜"]


# --- 겹치는 표제어 -------------------------------------------------------------

def test_긴_표제어를_먼저_맞히고_그_안의_짧은_것은_세지_않는다(fake_dict):
    result = expand_query("HbA1c 수치가 뭐야?")
    assert [term for term, _ in find_terms("HbA1c 수치가 뭐야?")] == ["HbA1c"]
    assert result["added"] == ["당화혈색소"]


def test_질문에_이미_있는_용어는_덧붙이지_않는다(fake_dict):
    # '당화혈색소'가 이미 있으므로 붙여도 질문이 달라지지 않습니다.
    result = expand_query("당화혈색소랑 HbA1c는 같은 거야?")
    assert result["added"] == []
    assert result["query"] == "당화혈색소랑 HbA1c는 같은 거야?"


# --- 상한과 사전 없음 -----------------------------------------------------------

def test_덧붙이는_용어_개수에_상한이_있다(fake_dict):
    result = expand_query("피 묽어지는 약 먹을 때 주의할 음식", max_terms=1)
    assert result["added"] == ["항응고제"]


def test_사전_파일이_없으면_질문이_그대로_나간다(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SYNONYMS_PATH", tmp_path / "없는파일.json")
    load_dictionary.cache_clear()
    assert load_dictionary() == {}
    assert expand_query("타이레놀 최대 용량")["query"] == "타이레놀 최대 용량"


# --- 실제 사전 ------------------------------------------------------------------

def test_실제_사전은_문서에_있는_말을_표제어로_두지_않는다():
    """사전의 표제어는 문서에 없는 말이어야 합니다 (build_synonyms.py 의 규칙).

    문서에 이미 있는 말을 넓히면, 진단 기준을 물었는데 약물 치료 대목이
    끌려오는 식으로 엉뚱한 청크가 올라옵니다.
    """
    if not config.SYNONYMS_PATH.exists():
        pytest.skip("사전이 아직 없습니다. python build_synonyms.py 를 실행하세요.")

    corpus = "".join(
        path.read_text(encoding="utf-8")
        for path in sorted(config.DATA_DIR.iterdir())
        if path.suffix.lower() in {".txt", ".md"} and not path.name.lower().startswith("readme")
    ).replace(" ", "")

    offenders = [term for term in load_dictionary() if term.replace(" ", "") in corpus]
    assert offenders == [], f"문서에 이미 있는 표제어: {offenders}"


def test_실제_사전의_확장_대상은_모두_문서에_있다():
    """반대쪽 규칙입니다. 문서에 없는 말을 붙여 봐야 가까워질 청크가 없습니다."""
    if not config.SYNONYMS_PATH.exists():
        pytest.skip("사전이 아직 없습니다. python build_synonyms.py 를 실행하세요.")

    corpus = "".join(
        path.read_text(encoding="utf-8")
        for path in sorted(config.DATA_DIR.iterdir())
        if path.suffix.lower() in {".txt", ".md"} and not path.name.lower().startswith("readme")
    ).replace(" ", "")

    data = json.loads(config.SYNONYMS_PATH.read_text(encoding="utf-8"))
    missing = [
        target
        for entry in data["entries"]
        for target in entry["expand_to"]
        if target.replace(" ", "") not in corpus
    ]
    assert missing == [], f"문서에 없는 확장 대상: {missing}"


def test_동의어_평가_세트의_in_dict_표시가_실제_동작과_맞는다():
    """in_dict=true 면 확장이 일어나고, false 면 일어나지 않아야 합니다.

    대조군이 실제로는 확장되고 있으면 before/after 비교가 대조군 구실을 못 합니다.
    """
    path = config.ROOT / "eval" / "qa_set_synonym.json"
    if not (path.exists() and config.SYNONYMS_PATH.exists()):
        pytest.skip("동의어 평가 세트나 사전이 아직 없습니다.")

    mismatched = [
        item["id"]
        for item in json.loads(path.read_text(encoding="utf-8"))
        if bool(expand_query(item["question"])["added"]) != item["in_dict"]
    ]
    assert mismatched == [], f"in_dict 표시와 동작이 다른 질문: {mismatched}"

"""동의어·약어 사전(dict/synonyms.json)을 만듭니다. 문서가 바뀔 때 다시 실행합니다.

사전을 손으로만 적으면 "평가에 나오는 말만 골라 적은" 사전이 되기 쉽습니다.
그래서 약 이름 부분은 이 저장소에 이미 있는 데이터에서 그대로 가져옵니다.

  packages/shared/data/drug_dictionary.json          성분명 ↔ 국내 제품명·별칭 27줄
  apps/10-review-chatbot/shared/data/colloquial_drugs.json  일상어('혈압약') ↔ 약물군

약 이름이 아닌 항목(약어, 옛 이름, 검사 이름)은 이 파일 아래 MANUAL_ENTRIES 에
손으로 적되, 왜 넣었는지를 note 에 함께 적습니다.

마지막으로 **확장 대상 용어가 data/ 문서에 실제로 들어 있는 항목만 남깁니다.**
문서에 없는 말로 질문을 늘려 봐야 가까워질 청크가 없고, 질문 벡터만 흐려지기
때문입니다. 몇 개가 걸러졌는지는 실행할 때 출력합니다.

사용법:
    python build_synonyms.py
    python build_synonyms.py --no-filter   # 문서에 없는 항목도 남깁니다(확인용)
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
REPO_ROOT = ROOT.parent.parent
OUT_PATH = ROOT / "dict" / "synonyms.json"

DRUG_DICT = REPO_ROOT / "packages" / "shared" / "data" / "drug_dictionary.json"
COLLOQUIAL = REPO_ROOT / "apps" / "10-review-chatbot" / "shared" / "data" / "colloquial_drugs.json"


# --- 손으로 적는 부분 ---------------------------------------------------------
# 약 이름이 아닌 항목입니다. expand_to 에 적는 말은 data/ 문서가 실제로 쓰는 표현이어야
# 합니다. note 에는 그 항목을 넣은 이유를 적습니다.
MANUAL_ENTRIES = [
    # 01 제2형 당뇨병
    {"terms": ["HbA1c", "A1c", "헤모글로빈A1c", "당화혈색소수치"], "expand_to": ["당화혈색소"],
     "note": "검사 이름의 영문 약어. 문서는 한글 이름만 쓴다"},
    {"terms": ["DM", "당뇨"], "expand_to": ["당뇨병"], "note": "약어와 줄임말"},
    {"terms": ["FBS", "공복 혈당", "금식혈당"], "expand_to": ["공복혈당"], "note": "약어와 띄어쓰기 변형"},
    {"terms": ["OGTT", "당부하검사"], "expand_to": ["경구당부하검사"], "note": "검사 이름 약어"},
    {"terms": ["인슐린저항성"], "expand_to": ["인슐린 저항성"], "note": "띄어쓰기 변형"},
    {"terms": ["당뇨망막병증"], "expand_to": ["망막병증"], "note": "문서는 합병증 이름만 쓴다"},

    # 02 고혈압
    {"terms": ["HTN", "하이퍼텐션"], "expand_to": ["고혈압"], "note": "약어"},
    {"terms": ["SBP", "윗혈압", "위 혈압"], "expand_to": ["수축기 혈압"], "note": "약어와 일상어"},
    {"terms": ["DBP", "아랫혈압", "아래 혈압"], "expand_to": ["이완기 혈압"], "note": "약어와 일상어"},
    {"terms": ["ACE억제제", "ACEI", "ACE 억제제", "에이스억제제"],
     "expand_to": ["안지오텐신전환효소 억제제"], "note": "문서는 전체 이름만 쓴다"},
    {"terms": ["ARB", "안지오텐신수용체차단제"], "expand_to": ["안지오텐신 수용체 차단제"], "note": "약어"},
    {"terms": ["CCB", "칼슘채널차단제", "칼슘길항제"], "expand_to": ["칼슘통로차단제"],
     "note": "같은 약을 가리키는 다른 번역어. 10 챗봇 사전은 '칼슘채널차단제'라고 쓴다"},
    {"terms": ["화이트코트", "white coat"], "expand_to": ["백의 고혈압"], "note": "영어 표현"},
    {"terms": ["기립성저혈압", "일어설 때 어지러움"], "expand_to": ["기립성 저혈압"], "note": "띄어쓰기와 증상 서술"},

    # 03 이상지질혈증
    {"terms": ["고지혈증", "고지혈", "이상지질혈증"], "expand_to": ["이상지질혈증", "고지혈증"],
     "note": "옛 이름. 문서 본문이 둘을 함께 적고 있어 어느 쪽으로 물어도 닿게 둔다"},
    {"terms": ["나쁜 콜레스테롤", "나쁜콜레스테롤", "LDL-C", "저밀도지단백"],
     "expand_to": ["LDL 콜레스테롤"], "note": "별명과 약어"},
    {"terms": ["좋은 콜레스테롤", "좋은콜레스테롤", "HDL-C", "고밀도지단백"],
     "expand_to": ["HDL 콜레스테롤"], "note": "별명과 약어"},
    {"terms": ["TG", "트리글리세라이드", "트리글리세리드"], "expand_to": ["중성지방"], "note": "약어와 음역"},
    {"terms": ["TC", "총 콜레스테롤"], "expand_to": ["총콜레스테롤"], "note": "약어와 띄어쓰기 변형"},
    {"terms": ["횡문근용해증", "횡문근융해", "rhabdomyolysis"], "expand_to": ["횡문근융해증"],
     "note": "자주 틀리는 표기"},
    {"terms": ["죽상동맥경화증", "동맥경화"], "expand_to": ["죽상경화증"], "note": "다른 표기"},

    # 04 해열진통제
    {"terms": ["NSAID", "NSAIDs", "엔세이드", "소염제"], "expand_to": ["비스테로이드성 소염진통제"],
     "note": "약어와 줄임말. 문서는 전체 이름으로 쓴다"},
    {"terms": ["파라세타몰", "paracetamol", "APAP", "acetaminophen"], "expand_to": ["아세트아미노펜"],
     "note": "같은 성분의 다른 이름(영국·WHO 표기)"},
    {"terms": ["ASA"], "expand_to": ["아스피린"], "note": "약어"},
    {"terms": ["레이증후군", "Reye", "라이 증후군"], "expand_to": ["라이증후군"], "note": "다른 표기"},
    {"terms": ["해열제", "열내리는약", "열 내리는 약"], "expand_to": ["해열진통제"], "note": "줄임말과 일상어"},

    # 05 항생제
    {"terms": ["항생물질", "antibiotics", "염증약"], "expand_to": ["항생제"],
     "note": "'염증약'은 항생제와 소염진통제 양쪽에 두루 쓰이는 말이다. 어느 쪽인지는 "
             "말만으로 가릴 수 없어 항생제로만 넓힌다 — 한 낱말을 두 쪽으로 넓히면 "
             "질문이 어느 쪽으로도 뚜렷해지지 않기 때문이고, 그만큼 소염진통제를 뜻한 "
             "질문은 이 항목이 돕지 못한다"},
    {"terms": ["AMR", "항생제내성", "내성균"], "expand_to": ["항생제 내성", "내성"], "note": "약어와 띄어쓰기 변형"},
    {"terms": ["아나필락시스쇼크", "과민성쇼크", "anaphylaxis"], "expand_to": ["아나필락시스"], "note": "다른 표기"},
    {"terms": ["약 버리는 곳", "폐의약품함", "남은 약 버리기"], "expand_to": ["폐의약품 수거함"],
     "note": "문서의 용어를 모르고 묻는 경우"},

    # 06 약과 음식
    {"terms": ["피 묽어지는 약", "혈전약"], "expand_to": ["항응고제", "와파린"],
     "note": "10 챗봇의 일상어 사전과 같은 매핑. '피멎이약'은 지혈제라 뜻이 반대여서 뺐다"},
    {"terms": ["비타민K", "vitamin K"], "expand_to": ["비타민 K"], "note": "띄어쓰기 변형"},
    {"terms": ["grapefruit", "자몽쥬스"], "expand_to": ["자몽주스"], "note": "영어와 다른 표기"},
    {"terms": ["성요한풀", "St. John's wort", "세인트존스웟"], "expand_to": ["세인트존스워트"], "note": "다른 표기"},
    {"terms": ["알레르기약", "비염약", "항히스타민"], "expand_to": ["항히스타민제"], "note": "일상어와 줄임말"},
    {"terms": ["장용코팅정", "장용제"], "expand_to": ["장용정"], "note": "다른 표기"},

    # 07 탄소공간지도 · 08 도시 폭염 (이 파이프라인에 의료 전용 처리가 없음을 유지하려고 함께 넣습니다)
    {"terms": ["GHG", "온실 가스"], "expand_to": ["온실가스"], "note": "약어와 띄어쓰기 변형"},
    {"terms": ["탄소지도", "탄소 공간 지도"], "expand_to": ["탄소공간지도"], "note": "줄임말과 띄어쓰기 변형"},
    {"terms": ["UHI", "heat island", "열섬현상"], "expand_to": ["열섬"], "note": "약어와 영어"},
    {"terms": ["폭염특보", "폭염 특보"], "expand_to": ["폭염경보", "폭염주의보"],
     "note": "주의보·경보를 아우르는 상위 용어로 묻는 경우"},
    {"terms": ["그리드", "메쉬", "격자단위"], "expand_to": ["격자"], "note": "영어 음역"},
    {"terms": ["배출계수"], "expand_to": ["배출 계수"], "note": "띄어쓰기 변형"},
]


# 약물군 한 줄에 성분이 여럿일 때, 어느 제품이 어느 성분인지는 사전에 적혀 있지
# 않습니다. RX008 은 성분 2개에 제품 3개, RX012 는 성분 4개에 제품 4개입니다.
# 제품을 성분 전부로 넓히면 아마릴(글리메피리드)이 메트포르민으로, 낙센(나프록센)이
# 이부프로펜·아스피린으로 확장돼 뜻이 어긋납니다. 그래서 **대응을 아는 제품만 여기에
# 적고, 여기에 없는 제품은 넓히지 않고 버립니다.** 억지로 이어 붙이는 것보다 사전에서
# 빠지는 편이 낫다는 판단입니다. 성분이 하나뿐인 줄은 대응이 분명하므로 이 표를
# 거치지 않습니다. 버린 제품은 실행할 때 출력합니다.
PRODUCT_INGREDIENT = {
    "RX008": {
        "다이아벡스": ["메트포르민"],
        "글루코파지": ["메트포르민"],
        "아마릴": ["글리메피리드"],
    },
    "RX012": {
        "부루펜": ["이부프로펜"],
        "낙센": ["나프록센"],
        # 이지엔6 는 이부프로펜 제품과 덱시부프로펜 제품이 함께 있는 제품군입니다.
        "이지엔": ["이부프로펜", "덱시부프로펜"],
        # 제품명이 성분명과 같습니다. 같은 말끼리 이어 주는 셈이라 사전에 남아도
        # 넓혀 주는 것이 없습니다(문서에 이미 있는 표제어라 어차피 걸러집니다).
        "아스피린": ["아스피린"],
    },
}


# --- 저장소 데이터에서 가져오는 부분 -------------------------------------------

def from_drug_dictionary(path: Path) -> tuple[list[dict], list[str]]:
    """성분명 ↔ 국내 제품명·별칭을 동의어 항목으로 바꿉니다.

    '국내 제품명·별칭 예시' 는 '타이레놀|써스펜' 처럼 | 로 이어 적혀 있습니다.
    '(처방)' 처럼 괄호로만 된 자리 표시는 제품명이 아니므로 버립니다.

    성분이 여럿인 줄은 PRODUCT_INGREDIENT 에 적힌 제품만 그 제품의 성분으로
    넓히고, 적혀 있지 않은 제품은 버립니다. 버린 제품 이름을 함께 돌려줍니다.
    """
    rows = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    unmapped: list[str] = []
    for row in rows:
        # "아세트아미노펜(Acetaminophen)" → 한글 이름과 영문 이름을 따로 씁니다.
        ingredients = []
        for part in row["대표 성분(영문)"].split("|"):
            part = part.strip()
            if not part or part.startswith("("):
                continue
            korean = part.split("(")[0].strip()
            if korean:
                ingredients.append(korean)
        if not ingredients:
            continue

        brands = []
        for part in row["국내 제품명·별칭 예시"].split("|"):
            part = part.strip()
            # "코자(로사르탄)" 처럼 괄호 안에 성분명이 붙은 경우는 앞의 제품명만 씁니다.
            name = part.split("(")[0].strip()
            if name and not part.startswith("("):
                brands.append(name)
        if not brands:
            continue

        if len(ingredients) == 1:
            # 성분이 하나뿐이면 제품이 몇 개든 대응이 분명합니다.
            groups = {tuple(ingredients): brands}
        else:
            mapping = PRODUCT_INGREDIENT.get(row["drug_id"], {})
            groups = {}
            for brand in brands:
                target = mapping.get(brand)
                if not target:
                    unmapped.append(f"{row['drug_id']} {brand}")
                    continue
                # 사전에 적힌 성분만 씁니다. 표를 잘못 적어 사전에 없는 성분을
                # 가리키면 조용히 넘어가지 않고 드러나야 합니다.
                unknown = [t for t in target if t not in ingredients]
                if unknown:
                    raise ValueError(
                        f"PRODUCT_INGREDIENT[{row['drug_id']}][{brand}] 의 "
                        f"{unknown} 이(가) 사전의 성분 목록에 없습니다"
                    )
                groups.setdefault(tuple(target), []).append(brand)

        for target, group_brands in groups.items():
            entries.append({
                "terms": group_brands,
                "expand_to": list(target),
                "source": f"shared/drug_dictionary.json {row['drug_id']}",
                "note": f"{row['약물군']} 제품명·별칭",
            })
    return entries, unmapped


def from_colloquial(path: Path, drug_path: Path) -> list[dict]:
    """일상어('혈압약') ↔ 약물군·성분명을 동의어 항목으로 바꿉니다."""
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = {r["drug_id"]: r for r in json.loads(drug_path.read_text(encoding="utf-8"))}

    by_target: dict[str, list[str]] = {}
    for word, drug_id in data["colloquial_map"].items():
        by_target.setdefault(drug_id, []).append(word)

    entries = []
    for drug_id, words in by_target.items():
        row = rows.get(drug_id)
        if row is None:
            continue
        targets = []
        for part in row["대표 성분(영문)"].split("|"):
            korean = part.split("(")[0].strip()
            if korean and not korean.startswith("("):
                targets.append(korean)
        # 약물군 이름에서 계열 이름만 떼어 냅니다. "고지혈증약-스타틴" → "스타틴"
        group = row["약물군"].split("-")[-1].split("(")[0].strip()
        if group and group not in targets:
            targets.append(group)
        if not targets:
            continue
        entries.append({
            "terms": sorted(words),
            "expand_to": targets,
            "source": f"10-review-chatbot/colloquial_drugs.json → {drug_id}",
            "note": f"일상어 → {row['약물군']}",
        })
    return entries


# --- 문서에 있는 말만 남기기 ---------------------------------------------------

def corpus_text(data_dir: Path) -> str:
    """data/ 의 문서를 전부 이어 붙인 문자열. 용어가 문서에 있는지 확인하는 데 씁니다."""
    parts = []
    for path in sorted(data_dir.iterdir()):
        if path.suffix.lower() in {".txt", ".md"} and not path.name.lower().startswith("readme"):
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def filter_to_corpus(entries: list[dict], corpus: str) -> tuple[list[dict], list[dict]]:
    """문서 어휘를 기준으로 항목을 거릅니다.

    두 가지를 봅니다.

    1. **확장 대상이 문서에 있어야 합니다.** 문서에 없는 말로 질문을 늘려 봐야
       가까워질 청크가 없고 질문 벡터만 흐려집니다.
    2. **표제어가 문서에 없어야 합니다.** 이 기능이 할 일은 문서가 쓰지 않는 말을
       문서가 쓰는 말로 이어 주는 것입니다. 질문에 쓴 낱말이 문서에 이미 있으면
       임베딩이 그대로 맞히므로 손대지 않습니다. 예를 들어 '소염진통제'는 문서
       본문에 그대로 나오므로 넓히지 않고, '타이레놀'은 문서에 없으므로 넓힙니다.
       이 규칙이 없으면 '고지혈증'(문서에 있는 말)에 '스타틴'이 붙어, 진단 기준을
       물었는데 약물 치료 대목이 끌려오는 일이 생깁니다.

    띄어쓰기는 문서와 사전이 다를 수 있으므로 공백을 지우고 비교합니다.
    """
    squeezed = corpus.replace(" ", "")
    kept, dropped = [], []
    for entry in entries:
        present = [t for t in entry["expand_to"] if t.replace(" ", "") in squeezed]
        if not present:
            dropped.append({**entry, "_why": "확장 대상이 문서에 없음"})
            continue
        terms = [t for t in entry["terms"] if t.replace(" ", "") not in squeezed]
        if not terms:
            dropped.append({**entry, "_why": "표제어가 모두 문서에 이미 있음"})
            continue
        kept.append({**entry, "expand_to": present, "terms": terms})
    return kept, dropped


PRECEDENCE = ["손으로 적음", "shared/drug_dictionary", "10-review-chatbot/colloquial"]


def precedence(entry: dict) -> int:
    """같은 표제어가 여러 출처에 있을 때 어느 쪽을 쓸지 정하는 순서입니다.

    손으로 적은 항목이 가장 앞입니다. 이 문서들에 맞춰 확인하며 적었기 때문입니다.
    일상어 사전이 가장 뒤인 이유는, 그 사전이 약 이름을 찾는 10 챗봇용이라
    '당뇨' 같은 병 이름을 약('메트포르민')에 매핑하기 때문입니다. 문서 검색에서는
    '당뇨'를 '당뇨병'으로 넓히는 쪽이 맞습니다.
    """
    for rank, prefix in enumerate(PRECEDENCE):
        if entry.get("source", "").startswith(prefix):
            return rank
    return len(PRECEDENCE)


def merge(entries: list[dict]) -> list[dict]:
    """같은 확장 대상을 가진 항목을 합치고, 표제어가 두 항목에 겹치지 않게 합니다."""
    merged: dict[tuple, dict] = {}
    for entry in sorted(entries, key=precedence):
        key = tuple(sorted(entry["expand_to"]))
        if key in merged:
            existing = merged[key]
            existing["terms"] = sorted(set(existing["terms"]) | set(entry["terms"]))
            if entry.get("source") and entry["source"] not in existing.get("source", ""):
                existing["source"] = f"{existing.get('source', '')}; {entry['source']}".strip("; ")
        else:
            merged[key] = {**entry, "terms": sorted(set(entry["terms"]))}

    # 앞선 출처가 이미 가져간 표제어는 뒤쪽 항목에서 뺍니다. 한 낱말이 서로 다른
    # 확장 대상 두 개를 동시에 끌고 오면 질문이 어느 쪽으로도 뚜렷해지지 않습니다.
    taken: set[str] = set()
    result = []
    for entry in sorted(merged.values(), key=precedence):
        targets = {t.replace(" ", "") for t in entry["expand_to"]}
        terms = [
            t for t in entry["terms"]
            if t.replace(" ", "") not in targets and t.lower() not in taken
        ]
        if terms:
            taken.update(t.lower() for t in terms)
            result.append({**entry, "terms": terms})
    return sorted(result, key=lambda e: e["expand_to"][0])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="동의어·약어 사전을 만듭니다.")
    parser.add_argument("--no-filter", action="store_true", help="문서에 없는 항목도 남깁니다")
    args = parser.parse_args()

    for path in (DRUG_DICT, COLLOQUIAL):
        if not path.exists():
            print(f"필요한 파일이 없습니다: {path}")
            return 1

    from_dict, unmapped = from_drug_dictionary(DRUG_DICT)
    entries = (
        [{**e, "source": "손으로 적음"} for e in MANUAL_ENTRIES]
        + from_dict
        + from_colloquial(COLLOQUIAL, DRUG_DICT)
    )
    before = len(entries)

    corpus = corpus_text(ROOT / "data")
    if args.no_filter:
        kept, dropped = entries, []
    else:
        kept, dropped = filter_to_corpus(entries, corpus)
    kept = merge(kept)

    payload = {
        "_meta": {
            "설명": "질문에 쓰인 제품명·약어·옛 이름을 문서가 쓰는 표현으로 넓혀 주는 표입니다.",
            "만드는 법": "python build_synonyms.py 로 다시 만듭니다. 이 파일을 직접 고치지 마세요.",
            "출처": [
                "packages/shared/data/drug_dictionary.json (성분명 ↔ 국내 제품명·별칭)",
                "apps/10-review-chatbot/shared/data/colloquial_drugs.json (일상어 ↔ 약물군)",
                "build_synonyms.py 의 MANUAL_ENTRIES (약어·옛 이름·검사 이름)",
            ],
            "거른 기준": "확장 대상은 data/ 문서에 들어 있는 말만, 표제어는 문서에 없는 말만 남겼습니다."
                      if not args.no_filter else "거르지 않았습니다(--no-filter).",
            "제품↔성분 대응": "성분이 여럿인 약물군은 어느 제품이 어느 성분인지를 "
                         "build_synonyms.py 의 PRODUCT_INGREDIENT 에 적은 제품만 넓혔습니다. "
                         f"대응을 적지 않아 버린 제품 {len(unmapped)}개.",
            "정직성": "약 이름 항목은 저장소에 이미 있던 데이터에서 가져왔지만, 약어·옛 이름 항목과 "
                    "동의어 평가 세트를 같은 사람이 썼습니다. 사전이 평가 질문에 유리하게 맞춰졌을 "
                    "수 있으므로, 사전에 없는 말로 묻는 대조군(eval/qa_set_synonym.json 의 "
                    "in_dict=false)과 함께 읽어야 합니다.",
            "항목 수": len(kept),
        },
        "entries": kept,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    terms = sum(len(e["terms"]) for e in kept)
    print(f"항목 {before}개 → 문서에 있는 것만 {len(kept)}개 (표제어 {terms}개)")
    if unmapped:
        print(f"\n제품↔성분 대응을 몰라 넓히지 않은 제품 {len(unmapped)}개:")
        print("  " + ", ".join(unmapped))
        print("  (PRODUCT_INGREDIENT 에 적으면 사전에 들어옵니다)")
    if dropped:
        print(f"\n문서에 없어 걸러진 항목 {len(dropped)}개:")
        for entry in dropped:
            print(f"  [{entry['_why']}] {', '.join(entry['terms'][:3])} → {', '.join(entry['expand_to'])}")
    print(f"\n{OUT_PATH.relative_to(ROOT)} 에 저장했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

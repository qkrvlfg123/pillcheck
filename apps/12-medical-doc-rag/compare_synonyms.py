"""동의어·약어 확장을 켜기 전과 켠 뒤를 같은 색인으로 비교합니다.

확장은 질문 쪽에만 적용하므로 색인을 다시 만들 필요가 없습니다. 같은 청크에
대고 질문 문자열만 바꿔 두 번 검색하므로, 두 수치의 차이는 확장 때문입니다.

세 묶음을 따로 잽니다.

  회귀  eval/qa_set.json 의 24개. 문서의 표현으로 묻는 원래 질문입니다.
        확장이 멀쩡하던 질문을 망가뜨리지 않는지 봅니다. 여기서는 오르지
        않는 것이 정상이고, 내려가지 않아야 합니다.
  동의어 eval/qa_set_synonym.json 의 in_dict=true 19개. 사전에 있는 제품명·
        약어로 묻습니다. 확장이 효과를 낸다면 여기서 올라야 합니다.
  대조군 같은 파일의 in_dict=false 8개. 사전에 **없는** 제품명·약어로 묻습니다.
        사전을 쓴 사람과 질문을 쓴 사람이 같아서 동의어 묶음의 수치는 부풀려
        보일 수 있습니다. 대조군은 사전이 닿지 않는 자리에서 이 기능이
        어디까지인지를 보여 줍니다. 여기서는 before 와 after 가 같아야
        정상입니다(확장이 일어나지 않으므로).

사용법:
    python compare_synonyms.py
    python compare_synonyms.py -k 8
    python compare_synonyms.py --markdown   # README 에 그대로 붙일 표로 출력
"""

import argparse
import json
import sys
from pathlib import Path

import config
from evaluate import (
    QA_PATH,
    evaluate_retrieval,
    find_gold_chunks,
    load_all_chunks,
    load_qa_set,
    summarize_ranks,
)
from rag.normalize import expand_query, load_dictionary

ROOT = Path(__file__).parent
SYNONYM_QA_PATH = ROOT / "eval" / "qa_set_synonym.json"
RESULT_PATH = ROOT / "eval" / "results" / "synonyms.json"


def run_group(items: list[dict], all_chunks: list[dict], top_k: int) -> dict | None:
    """한 묶음을 확장 끈 상태와 켠 상태로 각각 돌립니다.

    정답 청크를 찾지 못하는 질문이 있으면 그 묶음은 재지 않고 None 을 돌려줍니다.
    평가 세트의 잘못을 검색 성능이 낮은 것처럼 읽는 일을 막기 위해서입니다.
    """
    gold_by_id = {item["id"]: find_gold_chunks(item, all_chunks) for item in items}
    broken = [qid for qid, gold in gold_by_id.items() if not gold]
    if broken:
        print(f"  평가 세트 오류: 정답 청크를 찾을 수 없는 질문 → {', '.join(broken)}")
        return None

    before = evaluate_retrieval(items, gold_by_id, top_k, expand=False)
    after = evaluate_retrieval(items, gold_by_id, top_k, expand=True)
    return {
        "before": {"metrics": summarize_ranks([r["rank"] for r in before]), "questions": before},
        "after": {"metrics": summarize_ranks([r["rank"] for r in after]), "questions": after},
    }


def print_table(name: str, result: dict, top_k: int) -> None:
    """한 묶음의 before/after 지표를 표로 찍습니다."""
    b, a = result["before"]["metrics"], result["after"]["metrics"]
    print(f"\n{name} (질문 {b['questions']}개)")
    print(f"  {'':14}{'hit@1':>8}{'hit@' + str(top_k):>8}{'MRR':>8}")
    print(f"  {'확장 끔  before':<13}{b['hit_at_1']:>8.3f}{b['hit_at_k']:>8.3f}{b['mrr']:>8.3f}")
    print(f"  {'확장 켬  after':<13}{a['hit_at_1']:>8.3f}{a['hit_at_k']:>8.3f}{a['mrr']:>8.3f}")
    delta = (a["hit_at_1"] - b["hit_at_1"], a["hit_at_k"] - b["hit_at_k"], a["mrr"] - b["mrr"])
    print(f"  {'차이':<14}{delta[0]:>+8.3f}{delta[1]:>+8.3f}{delta[2]:>+8.3f}")


def print_moves(result: dict, items: list[dict]) -> None:
    """순위가 바뀐 질문만 찍습니다. 지표의 차이가 어느 질문에서 왔는지 보려는 것입니다."""
    by_id = {item["id"]: item for item in items}
    before = {row["id"]: row["rank"] for row in result["before"]["questions"]}
    after = {row["id"]: row["rank"] for row in result["after"]["questions"]}

    moved = [qid for qid in before if before[qid] != after[qid]]
    if not moved:
        print("  순위가 바뀐 질문: 없음")
        return

    def shown(rank: int | None) -> str:
        return f"{rank}위" if rank else "없음"

    print("  순위가 바뀐 질문")
    for qid in moved:
        item = by_id[qid]
        added = expand_query(item["question"])["added"]
        arrow = "↑" if (after[qid] or 99) < (before[qid] or 99) else "↓"
        print(f"    {arrow} {qid}  {shown(before[qid])} → {shown(after[qid])}  "
              f"\"{item['question']}\"  +[{', '.join(added)}]")


def markdown_report(results: dict, top_k: int, table: dict, chunks: int) -> str:
    """README 의 "효과를 어떻게 쟀는가" 절에 그대로 붙일 수 있는 표를 만듭니다.

    수치를 손으로 옮겨 적다가 틀리는 일을 막으려는 것입니다.
    """
    lines = [
        f"측정 환경: 청크 {chunks}개, top-k={top_k}, 사전 표제어 {len(table)}개, "
        f"임베딩 `{config.EMBED_MODEL}`, 덧붙이는 용어 상한 {config.MAX_EXPANSION_TERMS}개.",
        "",
        f"| 묶음 | 질문 | hit@1 before → after | hit@{top_k} before → after | MRR before → after |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, result in results.items():
        b, a = result["before"]["metrics"], result["after"]["metrics"]
        label = name.split(" — ")[0]
        lines.append(
            f"| {label} | {b['questions']} "
            f"| {b['hit_at_1']:.3f} → {a['hit_at_1']:.3f} "
            f"| {b['hit_at_k']:.3f} → {a['hit_at_k']:.3f} "
            f"| {b['mrr']:.3f} → {a['mrr']:.3f} |"
        )
    return "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="동의어·약어 확장의 before/after 를 비교합니다.")
    parser.add_argument("-k", "--top-k", type=int, default=config.TOP_K, help="가져올 청크 수")
    parser.add_argument(
        "--markdown", action="store_true", help="README 에 붙일 표를 함께 출력합니다"
    )
    args = parser.parse_args()
    top_k = args.top_k

    table = load_dictionary()
    if not table:
        print(f"사전이 비어 있습니다: {config.SYNONYMS_PATH}")
        print("먼저 python build_synonyms.py 를 실행하세요.")
        return 1

    all_chunks = load_all_chunks()
    base = [item for item in load_qa_set(QA_PATH) if item["doc_id"] is not None]
    synonym_set = load_qa_set(SYNONYM_QA_PATH)
    in_dict = [item for item in synonym_set if item["in_dict"]]
    control = [item for item in synonym_set if not item["in_dict"]]

    print(f"사전 표제어 {len(table)}개, 청크 {len(all_chunks)}개, top-k={top_k}")
    print(f"확장 대상 질문: 회귀 {len(base)}개 / 동의어 {len(in_dict)}개 / 대조군 {len(control)}개")

    groups = [
        ("회귀 — 문서의 표현으로 묻는 원래 질문", base),
        ("동의어 — 사전에 있는 제품명·약어로 묻는 질문", in_dict),
        ("대조군 — 사전에 없는 제품명·약어로 묻는 질문", control),
    ]

    results = {}
    for name, items in groups:
        result = run_group(items, all_chunks, top_k)
        if result is None:
            return 1
        results[name] = result
        print_table(name, result, top_k)
        print_moves(result, items)

    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(
            {
                "settings": {
                    "embed_model": config.EMBED_MODEL,
                    "chunk_size": config.CHUNK_SIZE,
                    "chunk_overlap": config.CHUNK_OVERLAP,
                    "top_k": top_k,
                    "chunks": len(all_chunks),
                    "max_expansion_terms": config.MAX_EXPANSION_TERMS,
                    "dictionary_terms": len(table),
                },
                "groups": results,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\n결과를 {RESULT_PATH.relative_to(ROOT)} 에 저장했습니다.")

    if args.markdown:
        print("\n" + "=" * 70)
        print("README 에 붙일 표")
        print("=" * 70)
        print(markdown_report(results, top_k, table, len(all_chunks)))
        print("=" * 70)
    print(
        "\n읽는 법. 동의어 묶음이 오르고 회귀 묶음이 내려가지 않아야 쓸 만한 기능입니다.\n"
        "대조군이 그대로인 것은 정상이며, 사전에 없는 말은 이 기능이 돕지 못한다는 뜻입니다.\n"
        "사전의 약어·옛 이름 항목과 동의어 질문을 같은 사람이 썼으므로, 동의어 묶음의\n"
        "수치는 실제 사용자 질문에서보다 높게 나올 수 있습니다."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

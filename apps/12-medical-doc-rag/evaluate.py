"""7단계 evaluate: 질문-정답 세트로 검색과 답변의 품질을 잽니다.

사용법:
    python evaluate.py                # 검색 평가 + (API 키가 있으면) 답변 평가
    python evaluate.py --no-answers   # 검색 평가만
    python evaluate.py -k 6           # top-k 를 바꿔서 평가

재는 것은 두 가지입니다.
  검색 평가 : 정답이 들어 있는 청크를 top-k 안에 찾아왔는가 (hit-rate, MRR)
  답변 평가 : LLM 이 쓴 답변이 근거에 충실하고 모범 답안과 맞는가 (LLM-as-judge)

검색 평가는 API 키 없이 돌아갑니다. 답변 평가는 LLM 을 호출하므로 키가 있을 때만
실행하고, 키가 없으면 건너뛰었다고 출력합니다.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import config
from rag.generate import SYSTEM_PROMPT, LLMError, build_user_prompt, call_llm, format_context
from rag.retrieve import retrieve
from rag.store import get_collection

QA_PATH = Path(__file__).parent / "eval" / "qa_set.json"
RESULT_PATH = Path(__file__).parent / "eval" / "results" / "latest.json"


# --- 평가 세트 준비 -----------------------------------------------------------

def load_qa_set(path: Path | None = None) -> list[dict]:
    """질문-정답 세트를 읽습니다.

    항목 하나의 구성은 다음과 같습니다.
      question  : 질문
      doc_id    : 정답이 들어 있는 문서. null 이면 문서에 없는 내용을 묻는 질문입니다.
      evidence  : 정답 청크라면 반드시 들어 있어야 하는 문구들
      reference : 사람이 쓴 모범 답안. 답변 평가에서 기준으로 씁니다.
    """
    return json.loads((path or QA_PATH).read_text(encoding="utf-8"))


def find_gold_chunks(item: dict, all_chunks: list[dict]) -> list[str]:
    """정답 청크의 id 목록을 구합니다.

    정답 문서에서 나온 청크 가운데 evidence 문구를 모두 담고 있는 것이 정답 청크입니다.
    문서만 맞히면 정답으로 치는 방식보다 엄격합니다. 문서가 8개뿐이라 문서 단위로
    채점하면 거의 다 맞은 것으로 나와, 검색이 좋은지 나쁜지 구별하지 못하기 때문입니다.
    청크가 겹쳐 있어서 정답 청크는 두 개 이상일 수 있습니다.
    """
    gold = []
    for chunk in all_chunks:
        if chunk["doc_id"] != item["doc_id"]:
            continue
        if all(phrase in chunk["text"] for phrase in item["evidence"]):
            gold.append(chunk["chunk_id"])
    return gold


def load_all_chunks() -> list[dict]:
    """색인에 들어 있는 청크를 전부 꺼냅니다. 정답 청크를 찾는 데 씁니다."""
    stored = get_collection().get(include=["documents", "metadatas"])
    chunks = []
    for chunk_id, text, meta in zip(stored["ids"], stored["documents"], stored["metadatas"]):
        chunks.append({"chunk_id": chunk_id, "text": text, "doc_id": meta["doc_id"]})
    return chunks


# --- 검색 평가 ----------------------------------------------------------------

def first_hit_rank(retrieved_ids: list[str], gold_ids: list[str]) -> int | None:
    """검색 결과에서 정답 청크가 처음 나온 순위(1부터)를 돌려줍니다. 없으면 None 입니다."""
    for rank, chunk_id in enumerate(retrieved_ids, start=1):
        if chunk_id in gold_ids:
            return rank
    return None


def evaluate_retrieval(
    in_scope: list[dict], gold_by_id: dict, top_k: int, expand: bool | None = None
) -> list[dict]:
    """질문마다 검색을 실행하고, 정답 청크가 몇 위에 나왔는지 기록합니다.

    expand 는 동의어·약어 확장을 켤지입니다. None 이면 config 의 기본값을 씁니다.
    같은 색인에 대해 이 값만 바꾸면 before/after 를 잴 수 있습니다.
    """
    rows = []
    for item in in_scope:
        retrieved = retrieve(item["question"], top_k=top_k, expand=expand)
        rank = first_hit_rank([c["chunk_id"] for c in retrieved], gold_by_id[item["id"]])
        rows.append(
            {
                "id": item["id"],
                "question": item["question"],
                "rank": rank,
                "top1_chunk": retrieved[0]["chunk_id"],
                "top1_score": retrieved[0]["score"],
            }
        )
    return rows


def summarize_ranks(ranks: list[int | None]) -> dict:
    """질문별 순위를 모아 지표로 요약합니다.

    hit@1 : 1등으로 가져온 청크가 정답인 질문의 비율
    hit@k : top-k 안에 정답 청크가 하나라도 있는 질문의 비율
    MRR   : 정답이 나온 순위의 역수(1등 1, 2등 1/2, 없으면 0)를 평균한 값.
            hit@k 는 정답이 1등이든 k등이든 똑같이 세지만, MRR 은 위에 있을수록 높게 칩니다.
    """
    total = len(ranks)
    return {
        "questions": total,
        "hit_at_1": sum(1 for r in ranks if r == 1) / total,
        "hit_at_k": sum(1 for r in ranks if r is not None) / total,
        "mrr": sum(1 / r for r in ranks if r is not None) / total,
    }


def random_baseline(gold_lists: list[list[str]], all_ids: list[str], top_k: int) -> dict:
    """청크를 무작위로 뽑았을 때의 지표를 구합니다.

    검색 결과와 나란히 놓고 보기 위한 대조군입니다. 지표가 정말 검색 품질을
    가려내는지, 아무렇게나 뽑아도 높게 나오는 것은 아닌지 확인하는 용도입니다.
    seed 를 고정해 실행할 때마다 같은 값이 나옵니다.
    """
    rng = random.Random(0)
    ranks = []
    for _ in range(1000):
        for gold_ids in gold_lists:
            picked = rng.sample(all_ids, top_k)
            ranks.append(first_hit_rank(picked, gold_ids))
    return summarize_ranks(ranks)


# --- 답변 평가 (LLM-as-judge) -------------------------------------------------

JUDGE_SYSTEM = """당신은 문서 검색 기반 질의응답 시스템의 답변을 채점하는 평가자입니다.
아래 두 항목을 각각 판정합니다.

faithful (근거 충실성)
- 답변에 담긴 사실이 모두 <근거>에서 확인되면 true 입니다.
- 근거에 없는 사실이 하나라도 섞여 있으면 false 입니다.
- 답변이 "찾을 수 없다"는 내용뿐이면 true 입니다.

correct (정답 일치)
- 답변이 <모범답안>의 핵심 내용과 맞으면 true 입니다. 표현이 달라도 됩니다.
- 핵심 내용이 빠졌거나 틀렸으면 false 입니다.
- 모범답안이 "문서에 없는 내용"이라고 되어 있으면, 답변이 찾을 수 없다고 했을 때만 true 입니다.

다른 말 없이 아래 형식의 JSON 한 줄만 출력합니다.
{"faithful": true, "correct": true, "reason": "판정 이유 한 문장"}"""


def judge_answer(item: dict, chunks: list[dict], answer: str) -> dict:
    """답변 하나를 LLM 에게 채점시킵니다.

    채점 결과를 읽지 못한 경우에는 faithful 과 correct 를 None 으로 둡니다.
    통과로도 실패로도 세지 않고 "판정 불가"로 따로 집계하기 위해서입니다.
    """
    user = (
        f"<질문>\n{item['question']}\n</질문>\n\n"
        f"<근거>\n{format_context(chunks)}\n</근거>\n\n"
        f"<모범답안>\n{item['reference']}\n</모범답안>\n\n"
        f"<답변>\n{answer}\n</답변>"
    )
    try:
        raw = call_llm(JUDGE_SYSTEM, user)
        # 모델이 JSON 앞뒤에 다른 글자를 붙이는 경우에 대비해 중괄호 부분만 잘라 읽습니다.
        verdict = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
        return {
            "faithful": bool(verdict["faithful"]),
            "correct": bool(verdict["correct"]),
            "reason": str(verdict.get("reason", "")),
        }
    except (LLMError, ValueError, KeyError) as error:
        return {"faithful": None, "correct": None, "reason": f"판정 불가: {error}"}


def evaluate_answers(qa_set: list[dict], top_k: int, expand: bool | None = None) -> list[dict]:
    """질문마다 답변을 만들고 채점합니다. 문서에 없는 질문도 포함합니다."""
    rows = []
    for item in qa_set:
        chunks = retrieve(item["question"], top_k=top_k, expand=expand)
        try:
            answer = call_llm(SYSTEM_PROMPT, build_user_prompt(item["question"], chunks))
            verdict = judge_answer(item, chunks, answer)
        except LLMError as error:
            answer = ""
            verdict = {"faithful": None, "correct": None, "reason": f"답변 생성 실패: {error}"}
        rows.append({"id": item["id"], "question": item["question"], "answer": answer, **verdict})
        mark = {True: "O", False: "X", None: "?"}
        print(f"  {item['id']}  충실 {mark[verdict['faithful']]}  정답 {mark[verdict['correct']]}  {verdict['reason']}")
    return rows


def rate(rows: list[dict], key: str) -> str:
    """판정된 것 중 true 의 비율을 '맞은 수/판정 수' 형태로 돌려줍니다."""
    judged = [row[key] for row in rows if row[key] is not None]
    if not judged:
        return "판정된 답변 없음"
    return f"{sum(judged)}/{len(judged)} ({sum(judged) / len(judged):.1%})"


# --- 실행 ---------------------------------------------------------------------

def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="검색과 답변 품질을 평가합니다.")
    parser.add_argument("-k", "--top-k", type=int, default=config.TOP_K, help="가져올 청크 수")
    parser.add_argument("--no-answers", action="store_true", help="답변 평가를 건너뜁니다")
    parser.add_argument("--qa-set", type=Path, default=QA_PATH, help="쓸 질문 세트 파일")
    parser.add_argument(
        "--no-expand", action="store_true",
        help="동의어·약어 확장을 끄고 평가합니다 (before 쪽 수치)",
    )
    args = parser.parse_args()
    top_k = args.top_k
    expand = False if args.no_expand else config.USE_SYNONYM_EXPANSION

    qa_set = load_qa_set(args.qa_set)
    all_chunks = load_all_chunks()
    in_scope = [item for item in qa_set if item["doc_id"] is not None]
    out_of_scope = [item for item in qa_set if item["doc_id"] is None]

    # 평가 세트 자체를 먼저 점검합니다. 정답 청크가 색인에 하나도 없는 질문은
    # 검색이 아무리 좋아도 맞힐 수 없습니다. 그대로 두면 평가 세트의 잘못이
    # 검색 성능이 낮은 것처럼 보이므로, 여기서 멈추고 알립니다.
    gold_by_id = {item["id"]: find_gold_chunks(item, all_chunks) for item in in_scope}
    broken = [qid for qid, gold in gold_by_id.items() if not gold]
    if broken:
        print(f"평가 세트 오류: 정답 청크를 찾을 수 없는 질문이 있습니다 → {', '.join(broken)}")
        print("문서나 청크 설정이 바뀌었다면 eval/qa_set.json 의 evidence 를 확인하세요.")
        return 1

    # 1) 검색 평가
    switch = "켬" if expand else "끔"
    print(
        f"검색 평가 (질문 {len(in_scope)}개, 청크 {len(all_chunks)}개, "
        f"top-k={top_k}, 동의어 확장 {switch})\n"
    )
    rows = evaluate_retrieval(in_scope, gold_by_id, top_k, expand=expand)
    ranks = [row["rank"] for row in rows]
    for row in rows:
        shown = f"{row['rank']}위" if row["rank"] else "없음"
        print(f"  {row['id']}  정답 청크 {shown:>3}  1위: {row['top1_chunk']} ({row['top1_score']:.3f})")

    metrics = summarize_ranks(ranks)
    baseline = random_baseline(list(gold_by_id.values()), [c["chunk_id"] for c in all_chunks], top_k)

    print(f"\n  {'':12}{'hit@1':>8}{'hit@' + str(top_k):>8}{'MRR':>8}")
    print(f"  {'검색 결과':<10}{metrics['hit_at_1']:>8.3f}{metrics['hit_at_k']:>8.3f}{metrics['mrr']:>8.3f}")
    print(f"  {'무작위 추출':<9}{baseline['hit_at_1']:>8.3f}{baseline['hit_at_k']:>8.3f}{baseline['mrr']:>8.3f}")

    # 문서에 없는 질문은 정답 청크가 없으므로 순위 지표에서 빼고, 1위 유사도만 봅니다.
    out_rows = []
    if out_of_scope:
        print("\n문서에 없는 내용을 묻는 질문의 1위 유사도")
        for item in out_of_scope:
            top = retrieve(item["question"], top_k=1, expand=expand)[0]
            out_rows.append({"id": item["id"], "question": item["question"], "top1_chunk": top["chunk_id"], "top1_score": top["score"]})
            print(f"  {item['id']}  {top['score']:.3f}  ({top['chunk_id']})")

    result = {
        "settings": {
            "embed_model": config.EMBED_MODEL,
            "chunk_size": config.CHUNK_SIZE,
            "chunk_overlap": config.CHUNK_OVERLAP,
            "top_k": top_k,
            "chunks": len(all_chunks),
            "qa_set": args.qa_set.name,
            "synonym_expansion": expand,
        },
        "retrieval": {"metrics": metrics, "random_baseline": baseline, "questions": rows, "out_of_scope": out_rows},
        "answers": None,
    }

    # 2) 답변 평가
    provider = config.llm_provider()
    print()
    if args.no_answers:
        print("답변 평가: --no-answers 옵션으로 건너뛰었습니다.")
    elif provider == "none":
        print("답변 평가: API 키가 없어 실행하지 않았습니다. 위 수치는 검색 평가 결과만 담고 있습니다.")
    else:
        print(f"답변 평가 (질문 {len(qa_set)}개, {provider})\n")
        answer_rows = evaluate_answers(qa_set, top_k, expand=expand)
        unjudged = sum(1 for row in answer_rows if row["correct"] is None)
        print(f"\n  근거 충실성: {rate(answer_rows, 'faithful')}")
        print(f"  정답 일치  : {rate(answer_rows, 'correct')}")
        print(f"  판정 불가  : {unjudged}개")
        result["answers"] = {"provider": provider, "unjudged": unjudged, "questions": answer_rows}

    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n결과를 {RESULT_PATH.relative_to(Path(__file__).parent)} 에 저장했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

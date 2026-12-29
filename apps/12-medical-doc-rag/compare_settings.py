"""설정 비교: 청크 크기·겹침·top-k 를 바꿔 가며 검색 지표가 어떻게 달라지는지 봅니다.

사용법:
    python compare_settings.py

README 의 "설계 선택" 절에 실은 표를 만드는 스크립트입니다. 설정마다 임시 폴더에
색인을 새로 만들고 같은 질문 세트로 평가합니다. 평소 쓰는 chroma_db 폴더는 건드리지 않습니다.
"""

import contextlib
import io
import shutil
import sys
import tempfile
from pathlib import Path

import build_index
import config
from evaluate import evaluate_retrieval, find_gold_chunks, load_all_chunks, load_qa_set

# (청크 크기, 겹침, 임베딩할 때 문서 제목을 붙이는지)
SETTINGS = [
    (200, 40, True),
    (300, 60, True),
    (500, 0, True),
    (500, 100, True),   # 기본 설정
    (500, 100, False),  # 기본 설정에서 제목만 뺀 경우
    (800, 160, True),
    (1200, 240, True),
]
MAX_K = 8  # 한 번에 8개까지 가져온 뒤, 그 순위로 k=1,2,4,8 의 hit-rate 를 모두 계산합니다.


def run_one(chunk_size: int, overlap: int, with_title: bool, in_scope: list[dict]) -> dict:
    """설정 하나로 색인을 만들고 검색 지표를 구합니다."""
    # 다른 모듈들은 호출될 때마다 config 의 값을 읽습니다.
    # 그래서 여기서 값을 바꿔 두면 색인과 검색이 모두 이 설정으로 동작합니다.
    config.CHUNK_SIZE = chunk_size
    config.CHUNK_OVERLAP = overlap
    config.CHROMA_DIR = Path(tempfile.mkdtemp(prefix="rag_compare_"))

    original = build_index.text_for_embedding
    if not with_title:
        build_index.text_for_embedding = lambda chunk: chunk["text"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # 색인 진행 메시지는 숨깁니다.
            build_index.build_index()
    finally:
        build_index.text_for_embedding = original

    all_chunks = load_all_chunks()
    gold_by_id = {item["id"]: find_gold_chunks(item, all_chunks) for item in in_scope}
    # 청크가 작아지면 정답 문구들이 서로 다른 청크로 갈라져 정답 청크가 없어질 수 있습니다.
    # 그 질문은 어떤 청크를 가져와도 답이 온전하지 않으므로 놓친 것으로 셉니다.
    no_gold = sum(1 for gold in gold_by_id.values() if not gold)

    ranks = [row["rank"] for row in evaluate_retrieval(in_scope, gold_by_id, MAX_K)]
    total = len(ranks)
    result = {
        "chunks": len(all_chunks),
        "no_gold": no_gold,
        "mrr": sum(1 / r for r in ranks if r) / total,
    }
    for k in (1, 2, 4, 8):
        result[f"hit@{k}"] = sum(1 for r in ranks if r and r <= k) / total

    shutil.rmtree(config.CHROMA_DIR, ignore_errors=True)
    return result


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    in_scope = [item for item in load_qa_set() if item["doc_id"] is not None]

    print(f"질문 {len(in_scope)}개, 임베딩 모델 {config.EMBED_MODEL}\n")
    print("| 청크 크기 | 겹침 | 제목 | 청크 수 | 정답 청크 없음 | hit@1 | hit@2 | hit@4 | hit@8 | MRR |")
    print("|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|")
    for chunk_size, overlap, with_title in SETTINGS:
        r = run_one(chunk_size, overlap, with_title, in_scope)
        print(
            f"| {chunk_size} | {overlap} | {'O' if with_title else 'X'} | {r['chunks']} | {r['no_gold']} "
            f"| {r['hit@1']:.3f} | {r['hit@2']:.3f} | {r['hit@4']:.3f} | {r['hit@8']:.3f} | {r['mrr']:.3f} |"
        )


if __name__ == "__main__":
    main()

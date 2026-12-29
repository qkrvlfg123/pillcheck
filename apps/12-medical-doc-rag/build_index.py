"""색인 만들기: ingest → chunk → embed → store 를 차례로 실행합니다.

사용법:
    python build_index.py                  # config 의 DATA_DIR 를 색인
    python build_index.py --data-dir 폴더   # 다른 폴더를 색인

문서를 바꾸거나 청크 설정을 바꾸면 다시 실행합니다. 실행할 때마다 기존
색인을 지우고 처음부터 만듭니다. 문서 수가 적어 전체를 다시 만드는 편이
바뀐 부분만 고치는 것보다 단순하고, 지워진 문서의 청크가 남는 문제도 없습니다.
"""

import argparse
import sys

import config
from rag.chunk import chunk_documents
from rag.embed import embed_texts, text_for_embedding
from rag.ingest import load_documents
from rag.store import get_collection, save_chunks


def build_index(data_dir=None) -> int:
    """색인을 만들고 저장한 청크 수를 돌려줍니다."""
    data_dir = data_dir or config.DATA_DIR

    # 1. ingest
    documents = load_documents(data_dir)
    print(f"[1/4] 문서 {len(documents)}개를 읽었습니다. ({data_dir})")

    # 2. chunk
    chunks = chunk_documents(documents, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    lengths = [len(c["text"]) for c in chunks]
    print(
        f"[2/4] 청크 {len(chunks)}개로 나눴습니다. "
        f"(최대 {config.CHUNK_SIZE}자, 겹침 {config.CHUNK_OVERLAP}자 이내, "
        f"평균 {sum(lengths) // len(lengths)}자)"
    )

    # 3. embed
    vectors = embed_texts([text_for_embedding(c) for c in chunks])
    print(f"[3/4] 임베딩을 만들었습니다. ({config.EMBED_MODEL}, {len(vectors[0])}차원)")

    # 4. store
    collection = get_collection(reset=True)
    save_chunks(collection, chunks, vectors)
    print(f"[4/4] Chroma 에 저장했습니다. ({config.CHROMA_DIR}, {collection.count()}개)")

    return collection.count()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔에서 한글이 깨지지 않게 합니다.
    parser = argparse.ArgumentParser(description="문서 폴더를 읽어 벡터 색인을 만듭니다.")
    parser.add_argument("--data-dir", default=None, help="문서 폴더 경로")
    args = parser.parse_args()
    build_index(args.data_dir)

"""5단계 retrieve: 질문과 뜻이 가까운 청크를 찾아옵니다."""

import config
from rag.embed import embed_texts
from rag.normalize import expand_query
from rag.store import get_collection


def retrieve(
    question: str,
    top_k: int | None = None,
    collection=None,
    expand: bool | None = None,
) -> list[dict]:
    """질문을 벡터로 바꾼 뒤, 가장 가까운 청크 top_k 개를 가까운 순서로 돌려줍니다.

    질문도 청크와 같은 모델로 임베딩해야 합니다. 모델이 다르면 두 벡터가
    서로 다른 공간에 놓여 거리를 비교하는 의미가 없어집니다.

    expand 가 참이면 임베딩하기 전에 제품명·약어를 문서의 표현으로 넓힙니다
    (rag/normalize.py). 기본값은 config.USE_SYNONYM_EXPANSION 입니다. 확장은
    질문 쪽에만 적용하므로 색인을 다시 만들 필요가 없고, 이 값만 바꾸면
    같은 색인으로 before/after 를 잴 수 있습니다.
    """
    top_k = top_k or config.TOP_K
    collection = collection or get_collection()
    expand = config.USE_SYNONYM_EXPANSION if expand is None else expand

    if collection.count() == 0:
        raise RuntimeError("색인이 비어 있습니다. 먼저 python build_index.py 를 실행하세요.")

    search_text = expand_query(question)["query"] if expand else question
    question_vector = embed_texts([search_text])[0]
    result = collection.query(
        query_embeddings=[question_vector],
        n_results=min(top_k, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    # Chroma 는 질문 여러 개를 한 번에 받을 수 있어 결과가 이중 리스트입니다.
    # 질문을 하나만 넣었으므로 [0] 만 꺼냅니다.
    ids = result["ids"][0]
    texts = result["documents"][0]
    metadatas = result["metadatas"][0]
    distances = result["distances"][0]

    chunks = []
    for chunk_id, text, meta, distance in zip(ids, texts, metadatas, distances):
        chunks.append(
            {
                "chunk_id": chunk_id,
                "text": text,
                "doc_id": meta["doc_id"],
                "title": meta["title"],
                "source": meta["source"],
                "chunk_index": meta["chunk_index"],
                # 코사인 거리는 0(같은 방향)~2(반대 방향)입니다.
                # 읽기 쉽게 1에서 빼서 유사도로 바꿉니다. 1에 가까울수록 비슷합니다.
                "score": round(1 - distance, 4),
            }
        )
    return chunks

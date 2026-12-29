"""4단계 store: 청크와 벡터를 Chroma 에 저장합니다.

Chroma 는 벡터와 원문, 부가 정보를 함께 보관하고 가까운 벡터를 빠르게
찾아 주는 로컬 벡터 DB 입니다. 폴더 하나에 저장되므로 서버가 따로 필요 없습니다.
"""

import chromadb

import config


def get_collection(reset: bool = False):
    """Chroma 컬렉션을 엽니다. reset=True 면 기존 내용을 지우고 새로 만듭니다.

    "hnsw:space": "cosine" 은 거리를 코사인 거리로 재겠다는 뜻입니다.
    지정하지 않으면 기본값인 유클리드 제곱 거리(l2)를 씁니다. 임베딩을 길이 1로
    맞춰 두었기 때문에 순위는 같지만, 점수를 "1 - 거리 = 코사인 유사도"로
    바로 읽을 수 있어 코사인으로 지정했습니다.
    """
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))

    if reset:
        existing = [c.name for c in client.list_collections()]
        if config.COLLECTION_NAME in existing:
            client.delete_collection(config.COLLECTION_NAME)

    # embedding_function=None: 임베딩은 embed.py 에서 직접 만들어 넘깁니다.
    # Chroma 가 자체 기본 모델로 임베딩을 다시 만드는 일을 막기 위해서입니다.
    return client.get_or_create_collection(
        name=config.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=None,
    )


def save_chunks(collection, chunks: list[dict], vectors: list[list[float]]) -> None:
    """청크와 벡터를 컬렉션에 넣습니다.

    ids        : 청크마다 고유한 이름. 같은 id 로 다시 넣으면 덮어씁니다(upsert).
    embeddings : 검색에 쓰는 벡터.
    documents  : 청크 원문. 검색 결과로 그대로 돌려받습니다.
    metadatas  : 출처 표시에 쓰는 문서 제목, 파일 이름, 청크 번호.
    """
    if len(chunks) != len(vectors):
        raise ValueError("청크 수와 벡터 수가 다릅니다.")

    collection.upsert(
        ids=[c["chunk_id"] for c in chunks],
        embeddings=vectors,
        documents=[c["text"] for c in chunks],
        metadatas=[
            {
                "doc_id": c["doc_id"],
                "title": c["title"],
                "source": c["source"],
                "chunk_index": c["chunk_index"],
            }
            for c in chunks
        ],
    )

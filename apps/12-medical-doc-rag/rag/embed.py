"""3단계 embed: 텍스트를 의미가 담긴 숫자 벡터로 바꿉니다.

뜻이 비슷한 글은 벡터 공간에서 가까이 놓입니다. 질문과 청크를 같은 모델로
벡터로 만든 뒤 가까운 것을 찾는 것이 검색의 원리입니다.
"""

from functools import lru_cache

from sentence_transformers import SentenceTransformer
from transformers.utils import logging as transformers_logging

import config

# 모델을 불러올 때 나오는 진행 막대를 끕니다. 답변 출력에 섞이지 않게 하기 위해서입니다.
transformers_logging.disable_progress_bar()


@lru_cache(maxsize=1)
def get_model() -> SentenceTransformer:
    """임베딩 모델을 불러옵니다.

    모델을 메모리에 올리는 데 수 초에서 수십 초가 걸리므로, 한 번 불러온 뒤에는
    같은 객체를 다시 씁니다. 처음 실행할 때는 모델 파일을 내려받습니다.
    """
    return SentenceTransformer(config.EMBED_MODEL)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """텍스트 목록을 벡터 목록으로 바꿉니다.

    normalize_embeddings=True 로 벡터 길이를 1로 맞춥니다. 길이가 같으면
    두 벡터의 가까움을 방향(코사인 유사도)만으로 비교할 수 있어, 글의 길이가
    점수에 끼어들지 않습니다.
    """
    vectors = get_model().encode(
        texts,
        batch_size=16,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def text_for_embedding(chunk: dict) -> str:
    """청크를 임베딩할 때 쓸 문자열을 만듭니다. 문서 제목을 앞에 붙입니다.

    청크만 떼어 놓으면 어느 문서의 이야기인지가 사라집니다. 예를 들어
    "진단 기준"이라는 대목은 당뇨병 문서에도, 이상지질혈증 문서에도 있습니다.
    제목을 함께 임베딩하면 "당뇨병 진단 기준"을 묻는 질문에 당뇨병 문서의
    청크가 더 가깝게 잡힙니다. 저장하는 본문에는 제목을 붙이지 않습니다.
    """
    return f"{chunk['title']}\n{chunk['text']}"

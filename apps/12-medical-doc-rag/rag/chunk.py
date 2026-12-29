"""2단계 chunk: 문서를 검색 단위인 청크로 나눕니다.

문서 전체를 하나의 벡터로 만들면 여러 주제가 섞여 어느 질문에도 뚜렷하게
가깝지 않은 벡터가 됩니다. 반대로 너무 잘게 자르면 청크 하나만 읽어서는
답을 할 수 없습니다. 그래서 문장을 깨지 않으면서 정해진 길이까지 채우는
방식으로 나눕니다.
"""

import re


def split_sentences(text: str) -> list[str]:
    """본문을 문장 단위로 나눕니다.

    마침표·물음표·느낌표 뒤에 공백이나 줄바꿈이 오는 자리에서만 자릅니다.
    그래서 "6.5%" 같은 소수점에서는 잘리지 않습니다. 또 "진단 기준" 같은
    소제목 줄은 끝에 마침표가 없으므로 바로 다음 문장에 붙은 채로 남습니다.
    소제목이 본문과 떨어지지 않게 하려는 의도입니다.
    """
    sentences = re.split(r"(?<=[.?!])\s+", text)
    return [s.strip() for s in sentences if s.strip()]


def split_long_sentence(sentence: str, chunk_size: int, overlap: int) -> list[str]:
    """한 문장이 청크 크기보다 길 때만 쓰는 예외 처리입니다. 글자 수로 자릅니다."""
    pieces = []
    step = chunk_size - overlap
    for start in range(0, len(sentence), step):
        pieces.append(sentence[start : start + chunk_size])
        if start + chunk_size >= len(sentence):
            break
    return pieces


def chunk_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """텍스트 하나를 청크 문자열 목록으로 나눕니다.

    문장을 차례로 담다가 chunk_size 를 넘게 되면 거기서 청크를 닫습니다.
    다음 청크는 방금 닫은 청크의 끝 문장 몇 개를 다시 담고 시작합니다.
    겹치는 분량은 overlap 글자를 넘지 않습니다. 이렇게 겹쳐 두면 답이
    청크 경계에 걸쳐 있어도 한쪽 청크에는 온전히 들어갑니다.
    """
    if overlap >= chunk_size:
        raise ValueError("overlap 은 chunk_size 보다 작아야 합니다.")

    chunks = []
    current = []  # 지금 만들고 있는 청크에 담긴 문장들

    for sentence in split_sentences(text):
        # 문장 하나가 청크보다 긴 드문 경우입니다. 지금까지 모은 것을 닫고 따로 자릅니다.
        if len(sentence) > chunk_size:
            if current:
                chunks.append(" ".join(current))
                current = []
            chunks.extend(split_long_sentence(sentence, chunk_size, overlap))
            continue

        candidate = " ".join(current + [sentence])
        if current and len(candidate) > chunk_size:
            chunks.append(" ".join(current))
            current = tail_for_overlap(current, overlap)
            # 겹친 문장에 새 문장을 더했을 때 크기를 넘으면 겹침을 포기합니다.
            if len(" ".join(current + [sentence])) > chunk_size:
                current = []
        current.append(sentence)

    if current:
        chunks.append(" ".join(current))
    return chunks


def tail_for_overlap(sentences: list[str], overlap: int) -> list[str]:
    """닫은 청크의 뒤쪽에서 overlap 글자 안에 들어가는 문장들을 골라 돌려줍니다.

    문장 중간에서 자르지 않으려고 문장 단위로 고릅니다. 그래서 마지막 문장이
    overlap 보다 길면 겹치는 부분이 없을 수도 있습니다.
    """
    tail = []
    length = 0
    for sentence in reversed(sentences):
        length += len(sentence) + 1  # 문장 사이 공백 한 칸을 함께 셉니다.
        if length > overlap:
            break
        tail.insert(0, sentence)
    return tail


def chunk_documents(documents: list[dict], chunk_size: int, overlap: int) -> list[dict]:
    """문서 목록 전체를 청크 목록으로 바꿉니다.

    청크마다 어느 문서의 몇 번째 조각인지를 함께 적어 둡니다. 나중에 답변에
    출처를 표시하고, 평가할 때 맞는 문서를 찾았는지 확인하는 데 씁니다.
    """
    chunks = []
    for doc in documents:
        for index, piece in enumerate(chunk_text(doc["text"], chunk_size, overlap)):
            chunks.append(
                {
                    "chunk_id": f"{doc['doc_id']}-{index:03d}",
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "source": doc["source"],
                    "chunk_index": index,
                    "text": piece,
                }
            )
    return chunks

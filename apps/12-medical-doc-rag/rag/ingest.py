"""1단계 ingest: 폴더에서 문서를 읽고 검색에 쓰기 좋게 다듬습니다."""

import re
import unicodedata
from pathlib import Path

# 읽을 파일 확장자입니다. PDF 같은 형식을 추가하려면 load_documents 에
# 그 형식을 텍스트로 바꾸는 부분만 더하면 됩니다.
TEXT_EXTENSIONS = {".txt", ".md"}


def clean_text(raw: str) -> str:
    """원문 텍스트에서 검색 품질을 떨어뜨리는 잡음을 걷어 냅니다.

    내용을 바꾸는 처리는 하지 않습니다. 같은 글자가 다른 바이트로 저장되어
    임베딩이 달라지는 일과, 의미 없는 공백 때문에 청크 길이가 어긋나는 일을
    막는 것이 목적입니다.
    """
    # 한글은 자모를 풀어 쓴 형태(NFD)와 합친 형태(NFC)가 섞여 있을 수 있습니다.
    # macOS 에서 만든 파일이 대표적입니다. 합친 형태로 통일합니다.
    text = unicodedata.normalize("NFC", raw)

    # 파일 맨 앞의 BOM 과 Windows 줄바꿈을 정리합니다.
    text = text.replace("﻿", "").replace("\r\n", "\n").replace("\r", "\n")

    # 줄 끝 공백을 지우고, 줄 안에서 연달아 나오는 공백과 탭은 한 칸으로 줄입니다.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)

    # 빈 줄이 세 줄 이상 이어지면 문단 구분 하나로 봅니다.
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_documents(data_dir: Path) -> list[dict]:
    """폴더 안의 텍스트 파일을 모두 읽어 문서 목록으로 돌려줍니다.

    문서 하나는 아래 네 가지 값을 가진 dict 입니다.
      doc_id : 파일 이름에서 확장자를 뗀 것. 청크 id 를 만들 때 씁니다.
      title  : 첫 줄. 답변에 출처를 표시할 때 씁니다.
      text   : 다듬은 본문 전체.
      source : 파일 이름.
    """
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        raise FileNotFoundError(f"문서 폴더를 찾을 수 없습니다: {data_dir}")

    documents = []
    # 파일 이름순으로 읽어, 언제 실행해도 같은 순서로 색인되게 합니다.
    for path in sorted(data_dir.iterdir()):
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if path.name.lower().startswith("readme"):
            continue  # 폴더 설명 파일은 검색 대상이 아닙니다.

        text = clean_text(path.read_text(encoding="utf-8"))
        if not text:
            continue  # 빈 파일은 건너뜁니다.

        first_line = text.split("\n", 1)[0]
        documents.append(
            {
                "doc_id": path.stem,
                "title": first_line.lstrip("# ").strip(),
                "text": text,
                "source": path.name,
            }
        )

    if not documents:
        raise ValueError(f"읽을 문서가 없습니다: {data_dir}")
    return documents

"""파이프라인 전체에서 쓰는 설정값을 한곳에 모아 둡니다.

값을 바꿀 일이 생기면 이 파일이나 .env 만 고치면 되도록, 다른 모듈은
숫자를 직접 적지 않고 여기서 가져다 씁니다.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# .env 파일이 있으면 읽어 환경변수로 올립니다. 파일이 없어도 오류는 나지 않습니다.
load_dotenv()

ROOT = Path(__file__).parent

# --- 1. ingest ---------------------------------------------------------------
# 문서가 들어 있는 폴더입니다. 실제 문서로 바꿀 때는 이 경로만 바꾸면 됩니다.
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))

# --- 2. chunk ----------------------------------------------------------------
# 청크 하나의 최대 글자 수와, 이웃 청크끼리 겹치는 글자 수입니다.
# 이 값을 고른 이유는 README 의 "설계 선택" 절에 적어 두었습니다.
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 500))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 100))

# --- 3. embed ----------------------------------------------------------------
# 한국어를 포함한 다국어 임베딩 모델입니다. 로컬에서 돌기 때문에 API 키가 필요 없습니다.
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-m3")

# --- 4. store ----------------------------------------------------------------
# Chroma 가 인덱스를 저장하는 폴더와 컬렉션 이름입니다.
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", ROOT / "chroma_db"))
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "documents")

# --- 4.5 normalize (질문 확장) ------------------------------------------------
# 질문에 쓰인 제품명·약어·옛 이름을 문서가 쓰는 표현으로 넓힐지 정합니다.
# 끄면 질문 문자열이 그대로 임베딩됩니다. before/after 비교에 쓰는 스위치입니다.
USE_SYNONYM_EXPANSION = os.getenv("USE_SYNONYM_EXPANSION", "true").strip().lower() not in {
    "false", "0", "no", "off", ""
}

# 사전 파일입니다. build_synonyms.py 가 만듭니다.
SYNONYMS_PATH = Path(os.getenv("SYNONYMS_PATH", ROOT / "dict" / "synonyms.json"))

# 질문 뒤에 덧붙일 용어의 최대 개수입니다. 많이 붙일수록 질문 벡터가 원래
# 질문에서 멀어지므로 상한을 둡니다. 값을 정한 근거는 README 에 적어 두었습니다.
MAX_EXPANSION_TERMS = int(os.getenv("MAX_EXPANSION_TERMS", 4))

# --- 5. retrieve -------------------------------------------------------------
# 질문 하나에 가져올 청크 수입니다.
TOP_K = int(os.getenv("TOP_K", 4))

# --- 6. generate -------------------------------------------------------------
# 키가 없으면 LLM 을 부르지 않고 검색 결과만 보여 주는 모드로 동작합니다.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")


def llm_provider() -> str:
    """LLM 을 쓸 수 있는지 알려 줍니다. 키가 있으면 "anthropic", 없으면 "none" 입니다."""
    return "anthropic" if ANTHROPIC_API_KEY else "none"

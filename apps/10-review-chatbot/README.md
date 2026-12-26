# 10 · 필체크 챗봇

말하듯 물어보면 답하는 FastAPI 챗봇. 약물 상담은 키 없이 바로 작동하고, 쇼핑 리뷰 분석(RAG)은 키를 넣으면 켜집니다.

## 주요 기능

메시지를 보고 자동으로 갈라집니다. 약 이야기면 약물 상담, 그 외면 리뷰 RAG.

| 기능 | 작동 조건 | 근거 |
| --- | --- | --- |
| 약물 상담 | 항상 (키 불필요) | 4축 엔진의 자체 규칙. `/drug-check`에 `use_dur`를 켜고 서버에 키가 있으면 식약처 DUR로 보강 |
| 쇼핑 리뷰 분석 (RAG) | Gemini + Pinecone 키 있을 때 | 리뷰 벡터 검색 + LLM |

- 약 이야기: "타이레놀이랑 게보린 같이 먹어도 돼?" → 약물 상담
- 그 외: "실버 혈압계 어때?" → 리뷰 RAG (키 있을 때)

### 약물 상담, 4축 엔진

`packages/shared/engine/drug_interaction.py`의 공용 엔진이 네 가지 축으로 분석합니다.

1. 병용금기·주의: 함께 쓰면 안 되거나 조심할 약 쌍
2. 효능군(성분) 중복: 같은 성분이 겹쳐 과용량이 되는 위험 (예: 감기약 + 두통약의 아세트아미노펜)
3. 다제약물: 약이 늘수록 상호작용 쌍이 늘어납니다. 5가지 이상이면 약사 검토 권고
4. 노인·연령 주의: 65세 이상 주의 약물 (Beers Criteria 등 근거 표시)

판정은 `shared`의 규칙 데이터로 하며, 응답의 `mode` 기본값은 `LOCAL_RULES`.
찾지 못한 약이 있고 발견된 위험이 없으면 종합 위험도는 "판단 불가"로 나옵니다. 약이 2가지 미만일 때도 "판단 불가".

### 식약처 DUR 보강 (`use_dur` 옵션)

- `POST /drug-check`에 `use_dur: true`를 보내면 엔진이 `check(..., use_dur=True)`로 실행됩니다. 허가정보 API로 약을 품목기준코드로 바꾼 뒤 DUR 병용금기와 품목 단위 주의(노인주의·임부금기 등)를 조회해 응답의 `dur` 항목에 담습니다.
- 조회에 성공하면 `mode`가 `LOCAL_RULES+DUR`로 바뀌고, 리포트의 근거 줄이 "자체 구축 규칙 + 식약처 DUR 공식 데이터 실시간 조회"로 표시됩니다.
- DUR 병용금기는 절대 금기만 등재하므로 자체 규칙 판정(4축)을 대체하지 않고 덧붙이기만 합니다.
- 서버에 키(`DUR_SERVICE_KEY`)가 없거나 조회에 실패하면 `dur.available`이 `false`로만 표시되고 자체 규칙 결과는 그대로 반환됩니다. 이때 `mode`는 `LOCAL_RULES`.
- 서비스키는 서버에서만 쓰이고 응답에 포함되지 않습니다. `GET /dur-status`는 키가 있는지 여부(`dur_available`)와 조회 캐시 현황(`lookup_cache`: 보관 수·적중·누락·TTL·동시 조회 수)만 알려 줍니다.
- 웹 채팅 화면과 음성 비서는 실시간 조회 대신 아래 GraphRAG의 DUR 저장본을 씁니다.
- `POST /chat`(채팅 문장 입력, 음성 화면)은 `use_dur`를 쓰지 않아 항상 자체 규칙으로만 판정합니다.
- DUR 조회는 외부 API 호출이라 첫 조회가 수 초 걸립니다. 품목코드 단위 조회 결과는 프로세스 안 TTL 캐시(기본 24시간, `DUR_CACHE_TTL`)에 남고 주의 유형·약별 조회는 병렬로 보냅니다(동시 조회 수 `DUR_MAX_WORKERS`, 기본 4).
- 지연 실측(2026-12-02, 두 약 기준 3조합 합계): 첫 조회 49.2초 → 25.2초, 같은 입력 반복 43.5초 → 4.1초(반복 조회의 외부 호출 29회 → 0회) (기록).
- 등가성 확인(2026-12-02): 캐시·병렬화가 판정을 바꾸지 않는지 입력 1,153건으로 대조함 — 사전의 약 이름 47개로 만든 단일 47건·두 약 전조합 1,081건·3약 15건·5약 7건, 같은 약 중복 입력, 미지 약이 섞인 경우, 전부 미지인 경우. 네트워크 변동을 제외하려고 식약처 응답 212건과 허가정보 응답 48건을 먼저 녹음해 고정한 뒤, 같은 녹음을 수정 전 코드와 수정 후 코드에 각각 재생합니다. 비교 항목은 병용금기 목록·품목기준코드·품목명·금기 파트너 전체·주성분 코드·주의 건수와 로컬 판정(mode·위험도·규칙 ID·리포트 길이)입니다. **1,153건 전부 동일, 예외 0건, 녹음 누락 0건.** 같은 재생에서 외부 요청 수는 11,067회 → 212회로 줄었습니다 (기록).
- 재실행 일치(2026-12-03): 같은 녹음본으로 대표 조합 8건을 한 프로세스에서 5회 재생, 프로세스를 바꿔 3회 재생 — 결과 서명이 전부 같습니다(sha256 동일). 병렬 조회를 끈 상태(`DUR_MAX_WORKERS=1`), 캐시를 끈 상태(`DUR_CACHE_TTL=0`)의 결과도 켠 상태와 같습니다. 즉 캐시·병렬화는 판정에 관여하지 않습니다 (기록).
- 조회 경로를 고칠 때는 `python tests/dur_replay.py verify` 로 판정이 바뀌지 않았는지 먼저 확인합니다. 식약처 응답을 녹음해 두고 재생하는 방식이라 네트워크·서비스키 없이 돌아가고, 요청을 (엔드포인트, 파라미터) 키로 찾으므로 캐시·병렬화처럼 요청 순서가 달라지는 수정에도 쓸 수 있습니다. 녹음본 갱신은 `record`(키 필요).
- 캐시는 메모리에만 두고 디스크에 쓰지 않습니다. 배포 환경(Render)은 디스크가 휘발성이고 인스턴스가 내려가면 캐시도 사라지므로, 콜드스타트 직후 첫 조회는 다시 수 초가 걸립니다.

### GraphRAG 설명 (`/graph-ask`)

약 지식그래프에서 근거를 찾아 쉬운 말로 설명합니다. 웹 화면에는 아직 붙이지 않았고 API와 명령줄로 씁니다.

```bash
python -m graphrag "게보린이랑 스틸녹스 같이 먹어도 돼?" --age 70
```

| 단계 | 파일 | 하는 일 |
| --- | --- | --- |
| 그래프 | `graphrag/graph.py` | 제품 → 성분 → 약물군 ← 규칙 → 출처를 잇습니다. 데이터는 `shared/data`와 엔진의 규칙표 그대로 |
| 검색 | `graphrag/retriever.py` | 질문 속 약에서 출발해 두 약을 잇는 규칙과 출처를 찾습니다. 약이 하나면 그 약에 걸린 규칙을 모두 찾습니다 |
| 설명 | `graphrag/answerer.py` | Gemini가 찾은 근거만 보고 설명을 쓰고, 코드가 근거를 벗어났는지 검사합니다 |

온톨로지(`graphrag/ontology.ttl`, OWL 2 RL)는 그래프의 종류와 관계를 정의합니다. `graphrag/ontology.py`가 그래프를 RDF로 옮겨 구조가 맞는지 검사하고, "제품 → 해당 약물군 → 살펴볼 규칙"을 추론합니다. 챗봇 실행에는 필요 없습니다.

```bash
pip install -r requirements-ontology.txt
python -m graphrag.ontology pillcheck.ttl    # 검사하고 RDF 파일로 저장
```

- `GEMINI_API_KEY`가 있으면 LLM이 설명합니다(추가 설치 없음). 없거나 실패하면 규칙의 안내 문구를 그대로 씁니다. 응답의 `written_by`가 `llm`인지 `rules`인지로 구분합니다.
- `use_dur: true`(명령줄은 `--dur`)이면 식약처 DUR 병용금기를 조회해 근거에 더합니다. `DUR_SERVICE_KEY`가 필요하고, 없거나 실패하면 자체 규칙으로만 확인했다고 답변에 적습니다. DUR 금기가 있으면 위험도는 "높음"입니다. 노인주의·임부금기 같은 품목 단위 주의는 여기서 조회하지 않습니다.
- 웹 채팅 화면과 음성 비서(`/chat`)도 GraphRAG로 답합니다(`graphrag/chat.py`). 실시간 조회는 25초에서 2분 넘게 걸리고 자주 끊겨서, 앱이 알아듣는 약 이름 244개의 DUR 병용금기를 미리 받아 `graphrag/dur_snapshot.json`에 저장해 두고 씁니다. 화면에 받은 날짜를 적습니다. 32개(종합감기약, 카페인정, 약물군 이름 등)는 허가정보에서 찾지 못해 DUR로 확인하지 못하며, 이 경우 화면에 알립니다. 대표 조합 8건에서 저장본의 금기는 녹음한 실시간 조회와 같습니다 (코드, `python tests/test_graphrag.py` 실행).
- 저장본은 자동으로 갱신되지 않습니다. `python -m graphrag.dur_snapshot`으로 다시 받습니다(`DUR_SERVICE_KEY` 필요).
- 모델은 `gemini-3.5-flash-lite`(`GRAPHRAG_MODEL`로 변경). `gemini-3.6-flash`는 시험 때 응답이 없거나 18초가 걸려 쓰지 않았습니다 (기록).
- 실제 호출 시험(2026-12-26): 규칙 23건의 약물군 쌍과 제품 질문 7개, 모두 30개. 받은 설명 33번이 모두 근거 검사를 통과했고 응답은 대부분 1초 안팎이었습니다. 무료 키의 분당 한도(HTTP 429)에 걸린 질문은 규칙 문구로 답했고, 다시 물었을 때 LLM 설명이 나왔습니다 (기록).
- 질문 원문과 나이는 Gemini에 보내지 않습니다. 약 이름과 찾은 근거만 보냅니다.
- 검사는 근거 번호, 숫자, 사전에 있는 약 이름, 안심시키는 말을 봅니다. 사전에 없는 약이나 증상을 지어낸 경우까지 잡지는 못합니다.
- 사전에 없는 약 이름은 질문에서 알아보지 못합니다. 그래서 답변 첫머리에 확인한 약을 적습니다.

### 입력 방식

약 이름을 정확히 몰라도 입력할 수 있습니다.

- 제품 이름: "타이레놀이랑 게보린 같이 먹어도 돼?"
- 일상어(종류): "혈압약이랑 소염진통제 같이 먹어도 돼?"
- 약 고르기 버튼: 화면에서 카테고리별(상비약 / 혈압·심장 / 당뇨·콜레스테롤 / 정신건강·수면 / 위장·소화 / 감기·알레르기)로 눌러 담기

### 연계

- 음성 비서: `/voice`로 접속하면 말로 묻고 음성으로 듣는 화면 (`apps/voice-assistant`와 같은 화면)
- 약국 지도: 위험이 확인되면 `apps/11-pharmacy-map`으로 이어져 주변 약국·병원에서 상담

### API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| `GET` | `/` | 웹 채팅 화면 |
| `GET` | `/voice` | 음성 비서 화면 |
| `GET` | `/health` | 상태 + RAG 활성 여부 |
| `GET` | `/common-drugs` | '약 고르기' 버튼용 카테고리별 약 목록 |
| `GET` | `/dur-status` | 서버에 DUR 키가 있는지 여부(`dur_available`). 키 값은 반환하지 않습니다 |
| `POST` | `/chat` | `{ message, age? }`. 자동 라우팅(약물 상담 / 리뷰 RAG) |
| `POST` | `/graph-ask` | `{ message, age?, use_dur? }`. 그래프에서 근거를 찾아 설명. `answer`, `risk`, `evidence`(근거와 경로), `written_by` 반환 |
| `POST` | `/drug-check` | `{ drugs: [...], age?, use_dur? }`. 약 목록으로 직접 상호작용 검사. 약은 15개까지만 받습니다(`MAX_DRUGS`). `use_dur` 기본값은 `false` |

API 문서: http://localhost:8000/docs

## 실행 방법

### 기본: 약물 상담만 (키 불필요)

```bash
cd apps/10-review-chatbot
pip install -r requirements.txt
uvicorn app.main:app --reload
```

http://localhost:8000 (음성 화면은 http://localhost:8000/voice)

### 선택 1: 식약처 DUR 보강 켜기

1. [data.go.kr](https://www.data.go.kr)에서 DUR품목정보(`DURPrdlstInfoService03`, 15059486)와 의약품 제품 허가정보(`DrugPrdtPrmsnInfoService08`, 15095677)를 활용 신청 (무료, 개발계정 자동승인)
2. `.env.example`을 `.env`로 복사하고 `DUR_SERVICE_KEY`에 발급받은 키를 입력
3. `/drug-check`에 `use_dur: true`를 전송

DUR·허가정보 조회는 표준 라이브러리(`urllib`)로 하므로 추가 설치가 필요 없습니다. 키가 있으면 사전에 없는 제품명을 e약은요 API로 조회하는 경로(`shared/dur_client/edrug_api.py`)도 열리는데, 이 경로만 `requests`가 필요합니다(`pip install requests`). `requests`가 없으면 이 조회는 건너뜁니다.

`.env`는 `python-dotenv`가 설치돼 있을 때만 읽힙니다(`requirements-rag.txt`에 포함). 설치하지 않았다면 `DUR_SERVICE_KEY`를 환경변수로 넣거나 `shared/dur_client/.env`에 넣어야 합니다(`dur_api.py`가 직접 읽습니다).

### 선택 2: 쇼핑 리뷰 RAG 켜기

```bash
pip install -r requirements-rag.txt
```

`.env`에 두 키를 넣습니다.

```
GEMINI_API_KEY=        # https://aistudio.google.com/apikey (무료)
PINECONE_API_KEY=      # https://pinecone.io (무료 티어)
```

`/health`의 `rag_enabled`가 `true`면 켜진 것. 답변에는 어떤 리뷰를 근거로 했는지 함께 표시됩니다.

## 기술 스택

| 항목 | 내용 |
| --- | --- |
| 백엔드 | FastAPI + Uvicorn, Pydantic v2 |
| 언어 | Python (표준 라이브러리 우선) |
| 약물 판정 | 자체 4축 엔진. 옵션으로 식약처 DUR OpenAPI(`DURPrdlstInfoService03`) 보강 |
| RAG | LangChain + Pinecone(벡터DB) + Gemini(`gemini-embedding-001` 768차원, `gemini-3.6-flash`) |
| 프런트 | 정적 HTML/CSS/JS (`static/index.html`, `static/voice.html`) |
| 필요한 키 | 약물 상담은 불필요. DUR·RAG는 선택 |

### 파일 구성

```
app/main.py             FastAPI 앱, 라우팅, 정적 화면 서빙
app/drug_advisor.py     메시지에서 약 이름 추출, 약물 상담 답변 생성
graphrag/               약 지식그래프, 근거 검색, 설명 (GraphRAG)
rag/rag_engine.py       리뷰 RAG (키 없으면 자동 비활성)
shared/engine/          4축 상호작용 엔진 (packages/shared 공용 엔진의 사본)
shared/dur_client/      식약처 DUR·허가정보·e약은요 API 클라이언트, 제품명 해석
shared/data/            일상어 사전, 성분 매핑, 근거 출처 등 데이터셋
data/reviews.json       RAG용 데모 리뷰 (합성 데이터, 12건)
static/index.html       웹 채팅 화면
static/voice.html       음성 비서 화면 (/voice)
```

> `shared/`는 `packages/shared`의 엔진(`drug_interaction.py`)·DUR 클라이언트·데이터를 배포용으로 복사한 사본. 일상어 사전(`shared/data/colloquial_drugs.json`)은 이 앱에만 있다. 사본이 원본과 같은지는 `tests/test_engine.py`가 확인한다.
> 상호작용 검사가 필요하면 `drug_interaction.py`의 `check(drug_queries, age=None, use_dur=False)`를 쓰고, 새로 만들지 않는다.

## 주의사항

- 이 서비스는 의료기기가 아닙니다. 진단·처방을 하지 않으며, 출력은 모두 "주의 안내". 최종 판단은 의사·약사가 합니다.
- 기본 판정 근거는 직접 구축한 규칙 데이터(`LOCAL_RULES`)이며 식약처 DUR 공식 판정이 아닙니다. `use_dur`를 켜도 DUR 결과는 자체 규칙에 덧붙는 참고 정보. 실제 복약 판단에 사용하지 말 것.
- DB에 없다고 해서 안전한 것은 아닙니다. 등재되지 않은 위험이 있을 수 있습니다.
- 엔진은 스스로 의학적 판단을 만들지 않습니다. 규칙 데이터와 조회한 식약처 데이터를 정리해 전달합니다.
- `data/reviews.json`은 합성 데이터. 실제 구매 후기가 아니며 실제 개인정보를 넣지 말 것.
- `.env`는 git에 올리지 말 것(`.gitignore` 처리돼 있습니다).

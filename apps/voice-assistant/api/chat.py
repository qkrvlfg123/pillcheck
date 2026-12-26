"""
/chat — 음성 비서용 서버리스 함수 (Vercel Python Runtime)

10-review-chatbot의 FastAPI `@app.post("/chat")` 라우팅을 그대로 옮긴 것입니다.
약 이야기면 약물 상담, 아니면 리뷰 RAG 폴백 문구를 돌려줍니다.

[엔진 복사본(_bundle/)을 둔 이유]
--------------------------------------------------
이 저장소의 원칙은 약물 엔진을 새로 만들지 말고
`packages/shared/engine/drug_interaction.py`를 그대로 쓰는 것입니다. 이 원칙은 유효합니다.
다만 Vercel 서버리스 함수는 **자기 프로젝트 Root Directory 바깥의 파일을
번들에 포함하지 못합니다.** 이 프로젝트의 Root Directory는 `apps/voice-assistant`
이므로 `packages/shared/`나 `apps/10-review-chatbot/shared/`를 그대로 참조할 수
없습니다. 그래서 배포 번들 목적에 한해 사용자 승인을 받아 복사본을 두었습니다.

`_bundle/` 아래 파일은 **직접 수정하지 말 것.** 원본은
`apps/10-review-chatbot/`이며, 원본이 바뀌면 아래 명령으로 다시 복사합니다.

    cp apps/10-review-chatbot/app/drug_advisor.py \
       apps/voice-assistant/api/_bundle/app/
    cp apps/10-review-chatbot/shared/engine/drug_interaction.py \
       apps/voice-assistant/api/_bundle/shared/engine/
    cp apps/10-review-chatbot/shared/data/*.json \
       apps/voice-assistant/api/_bundle/shared/data/
    cp apps/10-review-chatbot/shared/dur_client/{dur_api,dur_check,drug_permit_resolver,product_resolver}.py \
       apps/voice-assistant/api/_bundle/shared/dur_client/

디렉터리 구조를 원본과 똑같이 맞춰 둔 이유도 이것입니다. 두 파일 모두 경로를
`__file__` 기준 상대경로로 잡기 때문에, 구조만 같으면 코드를 한 줄도 고치지
않은 채 복사본을 그대로 쓸 수 있고 `diff`로 원본과의 어긋남을 바로 확인할 수 있습니다.

    cp apps/10-review-chatbot/graphrag/{__init__,graph,retriever,answerer,chat,dur_snapshot}.py \
       apps/10-review-chatbot/graphrag/dur_snapshot.json \
       apps/voice-assistant/api/_bundle/graphrag/

식약처 DUR 병용금기는 실시간으로 조회하지 않고, 미리 받아 둔 저장본(`dur_snapshot.json`)으로
확인합니다. 설명은 환경변수 GEMINI_API_KEY가 있으면 Gemini가 쓰고, 없으면 규칙 문구가 나갑니다.
e약은요 클라이언트(`edrug_api.py`)는 번들하지 않았습니다.
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "_bundle", "app"))
sys.path.insert(0, os.path.join(HERE, "_bundle"))

import drug_advisor
from graphrag.chat import answer_question

# rag_engine.answer_review_question()이 키 없을 때 돌려주는 문구를 그대로 옮긴 것.
# 이 배포에는 리뷰 검색(Pinecone)이 없으므로 리뷰 질문은 항상 이 응답이 됩니다.
REVIEW_FALLBACK = {
    "type": "review",
    "answer": "쇼핑 리뷰 분석(RAG)은 Gemini·Pinecone 키를 넣으면 켜져요. "
              "지금은 약물 상담을 이용해 주세요. (.env 참고)",
    "sources": [],
}


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b"{}"

            try:
                payload = json.loads(raw or b"{}")
                if not isinstance(payload, dict):
                    raise ValueError("본문이 JSON 객체가 아님")
            except (UnicodeDecodeError, ValueError):
                # 본문이 UTF-8 JSON 객체가 아닌 경우. 서버 잘못이 아니므로 400입니다.
                # (JSONDecodeError는 ValueError의 하위 클래스라 함께 잡힙니다.)
                self._respond(400, {
                    "type": "error",
                    "answer": "말씀을 제대로 받지 못했어요. 다시 한 번 말씀해 주세요.",
                })
                return

            text = str(payload.get("message") or "").strip()
            age = payload.get("age")

            # 10-review-chatbot main.py의 chat()과 동일한 라우팅
            if drug_advisor.is_drug_question(text):
                body = answer_question(text, age=age)
            else:
                body = REVIEW_FALLBACK

            self._respond(200, body)
        except Exception:
            # 스택트레이스는 Vercel 런타임 로그로 보냅니다.
            traceback.print_exc()
            self._respond(500, {
                "type": "error",
                "answer": "잠시 문제가 생겼어요. 다시 말씀해 주세요.",
            })

    def _respond(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

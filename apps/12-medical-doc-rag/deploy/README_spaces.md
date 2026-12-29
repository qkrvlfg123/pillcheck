---
title: 의료·바이오 문서 검색 (RAG)
emoji: 🩺
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: 6.33.0
python_version: "3.10"
app_file: app.py
pinned: false
short_description: 로컬 임베딩과 Chroma 로 문서를 검색해 근거와 함께 답하는 데모
---

# 의료·바이오 문서 검색 (RAG)

질문을 입력하면 뜻이 가까운 문서 조각을 찾아 보여 주는 데모입니다.

- 임베딩은 `BAAI/bge-m3` 모델이 이 Space 안에서 직접 계산하고, 검색은 Chroma 로 합니다. 외부 API 를 부르지 않습니다.
- API 키를 등록하지 않은 상태에서는 답변 문장을 만들지 않고, 검색된 문서 조각과 유사도만 보여 줍니다.
- 검색 대상은 예시로 쓴 문서 8개(질환·의약품 6개, 공간·환경 보고서 요약 2개)입니다. 의학적 조언으로 쓸 수 없습니다.

Space 가 처음 뜰 때 임베딩 모델(약 2.3GB)을 내려받고 색인을 만들기 때문에 첫 화면이 나오기까지 몇 분이 걸립니다.

"""Gradio 웹 앱: 브라우저에서 질문하고 답변과 출처를 봅니다.

사용법:
    python app.py        # http://localhost:7860

CLI(ask.py)와 같은 retrieve → generate 함수를 그대로 부릅니다. 화면만 다릅니다.
Hugging Face Spaces 는 이 파일을 실행해 앱을 띄웁니다.
"""

import gradio as gr

import config
from build_index import build_index
from rag.generate import generate_answer
from rag.normalize import expand_query
from rag.retrieve import retrieve
from rag.store import get_collection

# 색인 폴더(chroma_db)는 저장소에 올리지 않습니다. 그래서 Spaces 처럼 새 환경에서
# 처음 뜰 때는 색인이 비어 있고, 이때 한 번 만들어 둡니다.
if get_collection().count() == 0:
    build_index()

MODE_NOTES = {
    "anthropic": f"답변은 Anthropic {config.ANTHROPIC_MODEL} 모델이 아래 근거를 읽고 작성했습니다.",
    "fallback": "API 키가 설정되지 않아 답변 문장은 만들지 않고, 검색된 문서 내용을 그대로 보여 줍니다.",
    "error": "LLM 호출에 실패해 검색된 문서 내용을 그대로 보여 줍니다.",
}

EXAMPLES = [
    "당뇨병은 어떤 기준으로 진단해?",
    "혈압약을 먹고 나서 마른기침이 나는데 왜 그래?",
    "아세트아미노펜은 하루에 얼마까지 먹을 수 있어?",
    "자몽주스랑 같이 먹으면 안 되는 약이 있어?",
    "탄소공간지도에서 배출량은 어떻게 계산해?",
    "폭염 취약성은 어떤 요소로 평가해?",
]


def answer(question: str, top_k: int):
    """질문을 받아 답변과 근거를 화면에 보여 줄 마크다운 두 덩어리로 돌려줍니다."""
    question = (question or "").strip()
    if not question:
        return "질문을 입력해 주세요.", ""

    chunks = retrieve(question, top_k=int(top_k))
    result = generate_answer(question, chunks)

    if result["mode"] == "anthropic":
        answer_md = f"{result['answer']}\n\n---\n*{MODE_NOTES[result['mode']]}*"
    else:
        # 검색 결과만 보여 주는 모드에서는 청크 원문이 근거 칸에 이미 나오므로
        # 답변 칸에는 안내문만 둡니다.
        answer_md = f"*{MODE_NOTES[result['mode']]}*"

    # 근거 칸: 답변 속 [1], [2] 번호와 같은 순서로 청크 원문을 보여 줍니다.
    blocks = []
    # 질문을 넓혔다면 그 사실을 맨 위에 적습니다. 검색이 왜 그 청크를 가져왔는지
    # 사람이 직접 따라갈 수 있게 하려는 것입니다.
    if config.USE_SYNONYM_EXPANSION:
        expansion = expand_query(question)
        if expansion["added"]:
            blocks.append(
                f"*제품명·약어를 문서의 표현으로 넓혀 검색했습니다: "
                f"`{expansion['query']}`*"
            )
    for number, chunk in enumerate(chunks, start=1):
        blocks.append(
            f"**[{number}] {chunk['title']}**  \n"
            f"`{chunk['source']}` · 청크 {chunk['chunk_index']} · 유사도 {chunk['score']:.3f}\n\n"
            f"{chunk['text']}"
        )
    return answer_md, "\n\n---\n\n".join(blocks)


with gr.Blocks(title="의료·바이오 문서 검색") as demo:
    gr.Markdown(
        "# 의료·바이오 문서 검색 (RAG)\n"
        "질문과 뜻이 가까운 문서 조각을 찾고, 그 내용을 근거로 답합니다. "
        "샘플 문서는 질환·의약품 6개와 공간·환경 보고서 요약 2개입니다.\n\n"
        "예시로 넣은 문서를 검색하는 데모이며 의학적 조언이 아닙니다."
    )
    with gr.Row():
        question_box = gr.Textbox(label="질문", placeholder="예: 저혈당이 오면 어떻게 해야 해?", scale=4)
        top_k_slider = gr.Slider(1, 8, value=config.TOP_K, step=1, label="가져올 청크 수 (top-k)", scale=1)
    ask_button = gr.Button("검색", variant="primary")
    gr.Examples(EXAMPLES, inputs=question_box)

    gr.Markdown("### 답변")
    answer_box = gr.Markdown()
    gr.Markdown("### 근거 (검색된 청크)")
    sources_box = gr.Markdown()

    ask_button.click(answer, inputs=[question_box, top_k_slider], outputs=[answer_box, sources_box])
    question_box.submit(answer, inputs=[question_box, top_k_slider], outputs=[answer_box, sources_box])


if __name__ == "__main__":
    demo.launch()

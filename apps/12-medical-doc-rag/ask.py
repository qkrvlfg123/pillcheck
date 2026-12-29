"""질문하기(CLI): retrieve → generate 를 실행해 답변과 출처를 보여 줍니다.

사용법:
    python ask.py "당뇨병 진단 기준이 뭐야?"     # 질문 하나에 답하고 끝
    python ask.py                               # 질문을 계속 받는 대화 모드
    python ask.py -k 6 "질문"                    # 가져올 청크 수 바꾸기
    python ask.py --show-chunks "질문"           # 검색된 청크 원문도 함께 출력
"""

import argparse
import sys

import config
from rag.generate import format_sources, generate_answer
from rag.normalize import expand_query
from rag.retrieve import retrieve

MODE_LABELS = {
    "anthropic": f"Anthropic ({config.ANTHROPIC_MODEL})",
    "fallback": "검색 결과만 표시 (API 키 없음)",
    "error": "검색 결과만 표시 (LLM 호출 실패)",
}


def answer_question(question: str, top_k: int, show_chunks: bool) -> None:
    """질문 하나를 처리해 화면에 출력합니다."""
    chunks = retrieve(question, top_k=top_k)
    result = generate_answer(question, chunks)

    print(f"\n질문: {question}")
    # 제품명·약어를 문서의 표현으로 넓혔다면 무엇을 넓혔는지 보여 줍니다.
    # 검색이 왜 그 청크를 가져왔는지 사람이 직접 따라갈 수 있게 하려는 것입니다.
    if config.USE_SYNONYM_EXPANSION:
        expansion = expand_query(question)
        if expansion["added"]:
            print(f"검색에 쓴 질문: {expansion['query']}")
    print(f"답변 방식: {MODE_LABELS[result['mode']]}\n")
    print(result["answer"])
    print("\n출처")
    print(format_sources(chunks))

    # 검색 결과만 보여 주는 모드에서는 답변 자체가 청크 원문이라 다시 찍지 않습니다.
    if show_chunks and result["mode"] == "anthropic":
        print("\n검색된 청크")
        for number, chunk in enumerate(chunks, start=1):
            print(f"\n[{number}] {chunk['title']}\n{chunk['text']}")


def main() -> None:
    # Windows 콘솔에서도 한글이 깨지지 않게 출력 인코딩을 맞춥니다.
    sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="문서를 검색해 질문에 답합니다.")
    parser.add_argument("question", nargs="?", help="질문. 생략하면 대화 모드로 들어갑니다.")
    parser.add_argument("-k", "--top-k", type=int, default=config.TOP_K, help="가져올 청크 수")
    parser.add_argument("--show-chunks", action="store_true", help="검색된 청크 원문도 출력")
    args = parser.parse_args()

    if args.question:
        answer_question(args.question, args.top_k, args.show_chunks)
        return

    print("질문을 입력하세요. 빈 줄을 입력하면 끝납니다.")
    while True:
        try:
            question = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        answer_question(question, args.top_k, args.show_chunks)


if __name__ == "__main__":
    main()

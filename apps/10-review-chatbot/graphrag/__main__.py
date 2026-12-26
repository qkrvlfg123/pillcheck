"""python -m graphrag "와파린이랑 부루펜 같이 먹어도 돼?" [--age 70] [--dur]"""

import argparse

from .answerer import answer

parser = argparse.ArgumentParser(prog="python -m graphrag")
parser.add_argument("question")
parser.add_argument("--age", type=int)
parser.add_argument("--dur", action="store_true", help="식약처 DUR 병용금기도 조회 (DUR_SERVICE_KEY 필요)")
args = parser.parse_args()

result = answer(args.question, age=args.age, use_dur=args.dur)
print(result["answer"])
print("\n[그래프에서 찾은 길]")
for e in result["evidence"]:
    print(f"  {e['id']}  " + " → ".join(e["path"]))
who = {"llm": "LLM", "rules": "규칙 문구"}[result["written_by"]]
print(f"\n[설명 작성] {who}" + (f" (이유: {'; '.join(result['fallback_reasons'])})"
                             if result["fallback_reasons"] else ""))

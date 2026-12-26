"""python -m graphrag "와파린이랑 부루펜 같이 먹어도 돼?" [--age 70]"""

import argparse

from .answerer import answer

parser = argparse.ArgumentParser(prog="python -m graphrag")
parser.add_argument("question")
parser.add_argument("--age", type=int)
args = parser.parse_args()

result = answer(args.question, age=args.age)
print(result["answer"])
print("\n[그래프에서 찾은 길]")
for e in result["evidence"]:
    print(f"  {e['id']}  " + " → ".join(e["path"]))
who = {"llm": "LLM", "rules": "규칙 문구"}[result["written_by"]]
print(f"\n[설명 작성] {who}" + (f" (이유: {'; '.join(result['fallback_reasons'])})"
                             if result["fallback_reasons"] else ""))

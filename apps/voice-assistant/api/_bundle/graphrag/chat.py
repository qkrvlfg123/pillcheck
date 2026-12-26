"""
웹 화면(챗봇, 음성 비서)용 답변
==============================

기존 약물 상담 응답(drug_advisor.answer_drug_question)의 모양을 그대로 두고, 약이 둘 이상이면
GraphRAG 설명과 식약처 DUR 저장본 확인 결과를 "graph"에 더합니다. GraphRAG에서 오류가 나면
기존 응답을 그대로 돌려줍니다.
"""

import re
import traceback

from .answerer import SEVERITY, answer_names
from .graph import advisor


def _graph_view(r):
    """화면에 필요한 것만 추립니다."""
    texts = {p["evidence_id"]: p["text"] for p in r["explanation"]["points"]} if r["explanation"] else {}
    return {
        "summary": r["explanation"]["summary"] if r["explanation"] else "",
        "points": [{"severity": SEVERITY[e["severity"]], "title": e["title"], "text": texts[e["id"]],
                    "path": [n for n in e["path"] if not re.fullmatch(r"[a-z_]+", n)],     # 내부 성분 태그는 뺌
                    "sources": [{"name": s["name"], "url": s["url"]} for s in e["sources"]]}
                   for e in r["evidence"]],
        "unresolved": r["unresolved"],
        "dur": r["dur"],
        "written_by": r["written_by"],
    }


def _with_graph(base, names, age):
    try:
        r = answer_names(names, age=age, use_dur="saved")
        if not r["risk"]:
            return base
        note = base["report"].partition("\n\n[참고]")
        return {**base, "report": r["answer"] + note[1] + note[2], "risk": r["risk"]["level"],
                "risk_reasons": r["risk"]["reasons"], "graph": _graph_view(r)}
    except Exception:
        traceback.print_exc()
        return base


def answer_question(text, age=None):
    """문장으로 물었을 때. 약이 하나 이하면 기존 안내(다른 약도 알려 달라)를 그대로 씁니다."""
    base = advisor.answer_drug_question(text, age=age)
    return _with_graph(base, base["drugs"], age) if base["risk"] else base


def answer_picked(picked, age=None):
    """'약 고르기'에서 담은 약들. 못 알아듣는 이름도 빼지 않고 넘겨 "확인하지 못한 약"으로 알립니다."""
    names, words = [], []
    for p in picked:
        found = advisor.extract_drugs_detailed(p)
        names += advisor.extract_drug_names(p) or [p]
        words += [w for w, _ in found["colloquial"]]
    base = advisor.answer_names(names, words, age=age)
    return _with_graph(base, names, age)

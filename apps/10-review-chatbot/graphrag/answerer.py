"""
근거로만 설명하기
=================

역할을 나눕니다.
  - 위험도, 근거 목록, 출처, 주의 문구 : 코드가 씁니다(규칙 엔진과 그래프의 값 그대로).
  - 쉬운 말 설명                      : LLM(Gemini)이 찾은 근거만 보고 씁니다.

LLM이 쓴 설명은 check_grounding()을 통과해야 화면에 나갑니다. 키가 없거나, 호출이 실패하거나,
두 번 다 통과하지 못하면 규칙 데이터의 안내 문구를 그대로 보여 줍니다.

질문 원문과 나이는 LLM에 보내지 않습니다. 약 이름과 근거만 보내므로 건강 정보가 덜 나가고,
질문에 섞인 지시문이 설명을 바꿀 수도 없습니다.
"""

import json
import os
import re
import urllib.error
import urllib.request

from .graph import advisor, engine
from .retriever import retrieve, retrieve_drugs

MODEL = os.getenv("GRAPHRAG_MODEL") or "gemini-3.5-flash-lite"
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
TIMEOUT_SEC = 10          # 보통 1초 안팎. 늦으면 규칙 문구로 답합니다

DISCLAIMER = "이 안내는 참고용이에요. 약을 바꾸거나 끊기 전에 의사·약사와 상의하세요."
SEVERITY = {**engine.SEVERITY_LABEL, None: "주의"}

SYSTEM = """너는 복용약 안내문을 쉬운 한국어로 풀어 쓰는 도우미다. 독자는 의학 지식이 없는 어르신이다.

- 아래 JSON의 evidence에 있는 내용만 쓴다. 네가 아는 의학 지식을 더하지 않는다.
- evidence에 없는 약 이름, 숫자, 용량, 증상, 대처법을 쓰지 않는다.
- 위험도는 이미 정해져 있다. 위험도를 새로 매기거나 바꿔 말하지 않는다.
- "안전하다", "괜찮다", "먹어도 된다"처럼 안심시키는 말을 쓰지 않는다. 약을 끊거나 바꾸라고 지시하지 않는다.
- evidence 하나마다 points 항목을 하나씩, 빠짐없이 쓴다. text는 한두 문장, 해요체.
- conditional이 true인 근거는 "65세 이상이라면"처럼 조건을 붙인다.
- verified가 false인 근거는 위험을 "~할 수 있다고 알려져 있어요"처럼 단정하지 않게 쓴다. 권고 문장은 그대로 권고로 쓴다.
- 식약처 병용금기 근거는 식약처가 함께 쓰지 않도록 정한 조합이라는 점을 꼭 쓴다.
- message에 나온 검사 이름(예: INR)은 빼지 않는다.
- summary는 전체를 한 문장으로 요약한다."""


class LLMError(Exception):
    """LLM 설명을 쓸 수 없는 이유. 메시지는 화면에 나갈 수 있으므로 키를 담지 않습니다."""


def llm_available():
    return bool(os.getenv("GEMINI_API_KEY"))


def _prompt(found):
    evidence = [{
        "id": e["id"], "kind": e["kind"], "drugs": e["drugs"], "title": e["title"],
        "message": e["message"], "mechanism": e["mechanism"], "usage_note": e["usage_note"],
        "verified": e["verified"],
        "conditional": e["kind"] == "노인주의" and found["age"] is None,
    } for e in found["evidence"]]
    return json.dumps({"drugs": found["drugs"],
                       "risk": found["risk"]["level"] if found["risk"] else None,
                       "evidence": evidence}, ensure_ascii=False)


def call_gemini(prompt, evidence_ids):
    """Gemini에 설명을 요청해 {"summary", "points": [{"evidence_id", "text"}]}를 받습니다."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "summary": {"type": "STRING"},
            "points": {"type": "ARRAY", "items": {
                "type": "OBJECT",
                "properties": {"evidence_id": {"type": "STRING", "enum": evidence_ids},
                               "text": {"type": "STRING"}},
                "required": ["evidence_id", "text"]}},
        },
        "required": ["summary", "points"],
    }
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
    }
    req = urllib.request.Request(
        API_URL.format(MODEL), data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SEC) as resp:
            data = json.load(resp)
        parts = data["candidates"][0]["content"]["parts"]
        return json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))
    except urllib.error.HTTPError as e:
        raise LLMError(f"Gemini 응답 오류(HTTP {e.code})") from None
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMError(f"Gemini 호출 실패({type(e).__name__})") from None


# ── 설명 검사 ────────────────────────────────────────────────────────

_REASSURING = re.compile(
    r"안전(?!성|하지|하다고|한지|을|에)|괜찮|문제\s*없|걱정\s*(없|마|하지)|안심|"
    r"(먹어도|드셔도|복용해도|써도)\s*(돼요|됩니다|좋)")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _known_drug_names():
    names = set(advisor._CANDIDATE_NAMES)
    names.update(w for w in advisor._COLLOQUIAL if w.endswith(advisor._DRUG_WORD_ENDINGS))
    return sorted(names, key=len, reverse=True)


_DRUG_NAMES = _known_drug_names()


def check_grounding(answer, found):
    """LLM 설명이 근거를 벗어난 곳을 모두 찾습니다. 빈 목록이면 통과입니다.

    잡아내는 것: 근거 번호 누락·중복·없는 번호, 근거에 없는 숫자와 (사전에 있는) 약 이름, 안심시키는 말.
    잡지 못하는 것: 사전에 없는 약 이름이나 증상을 지어낸 경우. 뜻까지 비교하지는 않습니다.
    """
    try:
        summary = answer["summary"]
        points = [(p["evidence_id"], p["text"]) for p in answer["points"]]
        if not all(isinstance(t, str) and t.strip() for t in [summary] + [t for _, t in points]):
            return ["빈 설명이 있음"]
    except (KeyError, TypeError):
        return ["정해진 형식이 아님"]

    problems = []
    expected, got = [e["id"] for e in found["evidence"]], [i for i, _ in points]
    if sorted(expected) != sorted(got):
        problems.append(f"근거 번호가 맞지 않음(필요 {expected}, 받음 {got})")

    def source_text(items):
        fields = ("title", "message", "mechanism", "usage_note")
        return " ".join([*found["drugs"], *(e[f] for e in items for f in fields)])

    everything = source_text(found["evidence"])
    by_id = {e["id"]: source_text([e]) for e in found["evidence"]}
    for label, text, allowed in [("요약", summary, everything)] + [
            (i, t, by_id.get(i, "")) for i, t in points]:
        # 65세는 노인주의의 기준 나이라서 허용합니다.
        numbers = set(_NUMBER.findall(text)) - set(_NUMBER.findall(allowed)) - {"65"}
        if numbers:
            problems.append(f"{label}: 근거에 없는 숫자 {sorted(numbers)}")
        rest = text
        for name in _DRUG_NAMES:
            if name in rest:
                rest = rest.replace(name, " ")
                if name not in allowed:
                    problems.append(f"{label}: 근거에 없는 약 '{name}'")
        if _REASSURING.search(text):
            problems.append(f"{label}: 안심시키는 말 '{_REASSURING.search(text).group()}'")
    return problems


# ── 답변 만들기 ──────────────────────────────────────────────────────

def _from_rules(found):
    """LLM 없이 규칙 데이터의 안내 문구를 그대로 씁니다."""
    texts = {}
    for e in found["evidence"]:
        prefix = "65세 이상이라면, " if e["kind"] == "노인주의" and found["age"] is None else ""
        texts[e["id"]] = prefix + e["message"]
    return {"summary": "", "points": [{"evidence_id": i, "text": t} for i, t in texts.items()]}


_passed = {}       # 검사를 통과한 설명. 같은 질문에 LLM을 다시 부르지 않습니다(무료 키의 분당 한도 때문)


def explain(found, llm=None):
    """근거를 설명으로 바꿉니다. (설명, "llm" 또는 "rules", LLM을 쓰지 않은 이유들)"""
    if llm is None:
        if not llm_available():
            return _from_rules(found), "rules", ["GEMINI_API_KEY 없음"]
        llm = call_gemini
    ids, reasons, prompt = [e["id"] for e in found["evidence"]], [], _prompt(found)
    cached = _passed.get(prompt) if llm is call_gemini else None
    if cached:
        return cached, "llm", []
    for _ in range(2):
        try:
            answer = llm(prompt, ids)
        except LLMError as e:
            reasons.append(str(e))
            continue
        problems = check_grounding(answer, found)
        if not problems:
            if llm is call_gemini and len(_passed) < 500:
                _passed[prompt] = answer
            return answer, "llm", reasons
        reasons += problems
    return _from_rules(found), "rules", reasons


def _render(found, explanation):
    lines = [f"확인한 약: {', '.join(found['drugs'])}"]
    if found["unresolved"]:
        lines.append(f"확인하지 못한 약: {', '.join(found['unresolved'])}")
    lines.append("여기에 없는 약은 검사하지 못했어요.")
    if found["dur"]:
        if not found["dur"]["available"]:
            lines.append("식약처 DUR은 조회하지 못해 자체 규칙으로만 확인했어요.")
        elif found["dur"]["as_of"]:
            lines.append(f"식약처 DUR 병용금기도 확인했어요({found['dur']['as_of']}에 받은 자료).")
        if found["dur"]["not_found"]:
            lines.append(f"식약처 DUR에서 찾지 못한 약: {', '.join(found['dur']['not_found'])}")
    if found["risk"]:
        lines.append(f"\n[위험도] {found['risk']['level']}")
        lines += [f"· {r}" for r in found["risk"]["reasons"]]
    elif found["evidence"]:
        lines.append(f"\n{found['drugs'][0]}을(를) 드실 때 조심할 점이에요.")

    if not found["evidence"]:
        lines.append("\n등록된 규칙에서 관련 내용을 찾지 못했어요. 안전하다는 뜻은 아니에요.")
        return "\n".join(lines + ["", DISCLAIMER])

    if explanation["summary"]:
        lines.append("\n" + explanation["summary"])
    lines.append("")
    texts = {p["evidence_id"]: p["text"] for p in explanation["points"]}
    for n, e in enumerate(found["evidence"], 1):
        lines.append(f"{n}. [{SEVERITY[e['severity']]}] {e['title']}")
        lines.append(f"   {texts[e['id']]}")
        mark = {True: " · 원문 확인", False: " · 원문 미대조", None: ""}[e["verified"]]
        sources = ", ".join(f"{s['name']} ({s['url']})" for s in e["sources"])
        lines.append(f"   근거 {e['evidence_level']}{mark} · {sources}")
    return "\n".join(lines + ["", DISCLAIMER])


def answer(question, age=None, use_dur=False, llm=None):
    """질문 하나에 대한 GraphRAG 답변."""
    return _answer(retrieve(question, age=age, use_dur=use_dur), llm)


def answer_names(names, age=None, use_dur=False, llm=None):
    """약 이름 목록에 대한 GraphRAG 답변."""
    return _answer(retrieve_drugs(names, age=age, use_dur=use_dur), llm)


def _answer(found, llm):
    out = {"type": "graph", "drugs": found["drugs"], "risk": found["risk"], "evidence": found["evidence"],
           "unresolved": found["unresolved"], "dur": found["dur"]}
    if not found["drugs"]:
        return {**out, "written_by": "rules", "fallback_reasons": [], "explanation": None,
                "answer": "어떤 약인지 찾지 못했어요. 약 봉지에 적힌 이름으로 다시 알려 주세요."}
    explanation, written_by, reasons = None, "rules", []
    if found["evidence"]:
        explanation, written_by, reasons = explain(found, llm)
    return {**out, "written_by": written_by, "fallback_reasons": reasons, "explanation": explanation,
            "answer": _render(found, explanation)}

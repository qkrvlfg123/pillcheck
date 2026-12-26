"""
그래프 검색
===========

질문 → 약 노드 → 관계를 따라 규칙과 출처까지. 벡터 유사도는 쓰지 않습니다. 비슷한 약의 규칙을
가져오는 것이 약 안전 안내에서는 오답이기 때문입니다.

  약이 2개 이상 : 두 약을 양쪽에서 잇는 규칙만 찾습니다. 위험도는 규칙 엔진의 판정을 그대로 씁니다.
  약이 1개      : 그 약의 약물군에 걸린 규칙을 모두 찾습니다("와파린 먹을 때 뭘 조심해?").
                  조합이 정해지지 않았으므로 종합 위험도는 없습니다.
"""

from itertools import combinations

from .graph import add_product, advisor, build_graph, drug_node_id, engine

_TO_CLASS = ("함유", "소속", "분류")
GRAPH = build_graph()


def _sources(g, rule):
    out = []
    for _, sid, _ in g.out(rule, "출처"):
        n = g.nodes[sid]
        out.append({"id": sid.split(":", 1)[1], "name": n["name"], "url": n["url"], "year": n["year"]})
    return out


def _names(g, path, *drugs):
    """경로의 노드 이름. 약물군으로 바로 해석된 약(와파린 → 항응고제)은 물어본 이름을 끝에 붙입니다."""
    names = [g.nodes[n]["name"] for n in path]
    for d in drugs:
        if g.nodes[d["node"]]["kind"] == "약물군" and d["name"] != g.nodes[d["node"]]["name"]:
            names = [d["name"]] + names if path[0] == d["node"] else names + [d["name"]]
    return names


def _rule_evidence(g, rule, drugs, path):
    r = g.nodes[rule]["data"]
    return {
        "kind": "상호작용", "rule_id": r["interaction_id"], "title": r["combo"], "drugs": drugs,
        "severity": r["severity"], "message": r["service_message"], "mechanism": r["mechanism"],
        "usage_note": r.get("usage_note", ""), "evidence_level": r["evidence_level_ko"],
        "verified": r["verification"] == "VERIFIED_SOURCE", "sources": _sources(g, rule), "path": path,
    }


def _pair_rules(g, x, y):
    """두 약의 약물군을 양쪽 끝으로 갖는 규칙과, 거기까지 이어진 경로."""
    px, py = g.paths_from(x["node"], _TO_CLASS), g.paths_from(y["node"], _TO_CLASS)
    for cls in px:
        for _, rule, attrs in g.into(cls, "대상"):
            if g.nodes[rule]["kind"] != "상호작용 규칙":
                continue
            other = "b" if attrs["role"] == "a" else "a"
            for _, end, a in g.out(rule, "대상"):
                if a["role"] == other and end in py:
                    path = _names(g, px[cls] + [rule] + py[end][::-1], x, y)
                    yield rule, path


def _node_evidence(g, node, kind, drugs, path):
    n = g.nodes[node]
    return {
        "kind": kind, "rule_id": node, "title": n["name"], "drugs": drugs,
        "severity": n.get("severity"), "message": n["message"], "mechanism": "", "usage_note": "",
        # 중복·노인주의 규칙에는 원문확인 표시가 데이터에 없습니다.
        "evidence_level": n["evidence_level"], "verified": None,
        "sources": _sources(g, node), "path": path,
    }


def _duplicates(g, drugs):
    by_rule = {}
    for d in drugs:
        for _, tag, _ in g.out(d["node"], "태그"):
            for _, rule, _ in g.into(tag, "대상"):
                by_rule.setdefault(rule, (tag, []))[1].append(d)
    for rule, (tag, owners) in by_rule.items():
        if len(owners) >= 2:
            names = [d["name"] for d in owners]
            yield _node_evidence(g, rule, "성분 중복", names, [" + ".join(names), g.nodes[tag]["name"],
                                                          g.nodes[rule]["name"]])


def _elderly(g, drugs):
    by_rule = {}
    for d in drugs:
        for _, rule, _ in g.out(d["node"], "주의"):
            by_rule.setdefault(rule, []).append(d["name"])
    for rule, names in by_rule.items():
        yield _node_evidence(g, rule, "노인주의", names, [", ".join(names), g.nodes[rule]["name"]])


def retrieve(question, age=None):
    """질문에서 약을 찾아 근거를 모읍니다."""
    return retrieve_drugs(advisor.extract_drug_names(question), age=age)


def retrieve_drugs(names, age=None, graph=None):
    g = graph or GRAPH
    result = engine.check(names, age=age)
    drugs = []
    for query, d in result["resolved"]:
        node = drug_node_id(d)
        if node not in g.nodes:          # 식약처 API로 찾은, 사전에 없는 제품
            add_product(g, d)
        drugs.append({"name": query, "node": node})

    # 약 하나만 물은 경우에만 그 약의 규칙을 모두 폅니다. 이름 둘을 물었는데 하나만 확인됐거나
    # 둘이 같은 약이면, 엔진 판정("판단 불가")을 그대로 전합니다.
    single = len(drugs) == 1 and sum(1 for n in names if str(n or "").strip()) == 1
    evidence, seen = [], set()
    if not single:
        for x, y in combinations(drugs, 2):
            for rule, path in _pair_rules(g, x, y):
                if rule not in seen:
                    seen.add(rule)
                    evidence.append(_rule_evidence(g, rule, [x["name"], y["name"]], path))
        evidence += _duplicates(g, drugs)
    else:
        d = drugs[0]
        for cls, path in g.paths_from(d["node"], _TO_CLASS).items():
            for _, rule, _ in g.into(cls, "대상"):
                if g.nodes[rule]["kind"] == "상호작용 규칙" and rule not in seen:
                    seen.add(rule)
                    evidence.append(_rule_evidence(g, rule, [d["name"]], _names(g, path + [rule], d)))
    if age is None or age >= 65:
        evidence += _elderly(g, drugs)

    evidence.sort(key=lambda e: engine.SEVERITY_ORDER.get(e["severity"], 0), reverse=True)
    for i, e in enumerate(evidence, 1):
        e["id"] = f"E{i}"
    return {
        "drugs": [d["name"] for d in drugs],
        "unresolved": result["unresolved"],
        "age": age,
        "risk": None if single or not drugs else result["overall_risk"],
        "evidence": evidence,
    }

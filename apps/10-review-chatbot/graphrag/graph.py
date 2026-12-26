"""
약 지식그래프
=============

shared/data 의 JSON 과 규칙 엔진의 규칙표를 노드와 관계로 잇습니다. 새 의학 지식을 더하지 않습니다.

  (제품)-[함유]->(성분)-[소속]->(약물군)<-[대상]-(상호작용 규칙)-[출처]->(출처)
  (제품)-[분류]->(약물군)
  (제품·약물군)-[태그]->(성분 태그)<-[대상]-(중복 규칙)-[출처]->(출처)
  (제품·약물군)-[주의]->(노인주의)-[출처]->(출처)

그래프 DB 없이 메모리에만 둡니다(노드 수백 개). 이름 해석과 연결 기준은 엔진의 것을 그대로 가져와서,
그래프로 찾은 규칙이 엔진 판정과 어긋나지 않게 합니다(tests/test_graphrag.py 가 확인).
"""

import os
import sys
from collections import Counter, deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "app"))

import drug_advisor as advisor  # noqa: E402  (엔진 경로를 추가하고 엔진을 불러옵니다)

engine = advisor.engine


class Graph:
    """방향이 있는 속성 그래프. 노드는 {id: 속성}, 관계는 (시작, 종류, 끝, 속성)."""

    def __init__(self):
        self.nodes = {}
        self._out = {}
        self._in = {}

    def add_node(self, node_id, kind, name, **attrs):
        self.nodes.setdefault(node_id, {"kind": kind, "name": name, **attrs})
        return node_id

    def add_edge(self, src, rel, dst, **attrs):
        if src not in self.nodes or dst not in self.nodes:
            raise KeyError(f"없는 노드를 이을 수 없습니다: {src} -{rel}-> {dst}")
        if any(r == rel and d == dst and a == attrs for r, d, a in self._out.get(src, [])):
            return
        self._out.setdefault(src, []).append((rel, dst, attrs))
        self._in.setdefault(dst, []).append((rel, src, attrs))

    def out(self, node_id, *rels):
        return [(r, d, a) for r, d, a in self._out.get(node_id, []) if not rels or r in rels]

    def into(self, node_id, *rels):
        return [(r, s, a) for r, s, a in self._in.get(node_id, []) if not rels or r in rels]

    def paths_from(self, start, rels):
        """rels 관계만 따라가 닿는 모든 노드까지의 최단 경로. {노드: [시작, ..., 노드]}"""
        paths, queue = {start: [start]}, deque([start])
        while queue:
            cur = queue.popleft()
            for _, nxt, _ in self.out(cur, *rels):
                if nxt not in paths:
                    paths[nxt] = paths[cur] + [nxt]
                    queue.append(nxt)
        return paths

    def stats(self):
        return {
            "nodes": dict(Counter(n["kind"] for n in self.nodes.values())),
            "edges": dict(Counter(r for es in self._out.values() for r, _, _ in es)),
        }


def class_id(rx):
    return "약물군:" + rx


def drug_node_id(drug):
    """엔진이 해석한 약(dict)에 해당하는 노드 ID."""
    if drug.get("_from_product"):
        return "제품:" + drug["drug_id"][len("PROD:"):]
    return class_id(drug["drug_id"])


def _add_ingredient(g, name):
    """성분 노드를 만들고, 엔진의 성분-약물군 표에 따라 약물군에 잇습니다."""
    norm = engine._norm(name)
    node = g.add_node("성분:" + norm, "성분", name)
    for known, rx in engine._INGREDIENT_TO_RX.items():
        if known in norm:
            g.add_edge(node, "소속", class_id(rx))
    return node


def _add_tags_and_elderly(g, node, drug):
    for tag in drug.get("ingredient_tags", []):
        g.add_edge(node, "태그", g.add_node("태그:" + tag, "태그", tag))
    # 노인주의 기준은 엔진 함수 안에만 있으므로, 같은 약을 엔진에 넣어 나온 결과를 그대로 옮깁니다.
    for f in engine._axis_elderly([drug]):
        cls = drug["therapeutic_class"]
        rule = g.add_node("노인주의:" + cls, "노인주의", "고령자 주의", message=f["message"],
                          evidence_level=f["evidence_level_ko"], evidence_note=f["evidence_note"])
        _cite(g, rule, f["source_ids"])
        g.add_edge(node, "주의", rule)


def _cite(g, rule, source_ids):
    for sid in source_ids:
        g.add_edge(rule, "출처", "출처:" + sid)


def add_product(g, drug):
    """엔진이 해석한 제품(dict)을 그래프에 넣습니다."""
    node = g.add_node(drug_node_id(drug), "제품", drug["국내 제품명·별칭 예시"])
    for ing in drug["대표 성분(영문)"].split("/"):
        if ing:
            g.add_edge(node, "함유", _add_ingredient(g, ing))
    rx = engine._CLASS_TO_RX.get(drug.get("therapeutic_class", ""))
    if rx:
        g.add_edge(node, "분류", class_id(rx))
    _add_tags_and_elderly(g, node, drug)
    return node


def build_graph():
    g = Graph()
    for sid, s in engine.EVIDENCE_SOURCES.items():
        g.add_node("출처:" + sid, "출처", s["name"], url=s["url"], year=s.get("year"))

    for d in engine.DRUG_DICT:
        g.add_node(class_id(d["drug_id"]), "약물군", d["약물군"])
    for d in engine.DRUG_DICT:
        for name in engine._ingredient_names(d):
            _add_ingredient(g, name)
        _add_tags_and_elderly(g, class_id(d["drug_id"]), d)

    for p in engine.product_resolver._PRODUCT_MAP:
        add_product(g, engine._from_product(p))

    for r in engine.DEMO_INTERACTIONS:
        rule = g.add_node("규칙:" + r["interaction_id"], "상호작용 규칙", r["combo"], data=r)
        g.add_edge(rule, "대상", class_id(r["drug_a"]), role="a")
        g.add_edge(rule, "대상", class_id(r["drug_b"]), role="b")
        _cite(g, rule, r["source_ids"])

    for tag, (title, msg, sev, level, srcs, note) in engine.DUPLICATE_TAG_RULES.items():
        rule = g.add_node("중복:" + tag, "중복 규칙", title, message=msg, severity=sev,
                          evidence_level=level, evidence_note=note)
        g.add_edge(rule, "대상", g.add_node("태그:" + tag, "태그", tag))
        _cite(g, rule, srcs)
    return g

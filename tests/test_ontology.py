"""
온톨로지 테스트

준비:  pip install -r apps/10-review-chatbot/requirements-ontology.txt
실행:  python tests/test_ontology.py      (네트워크·키 없이 실행)

지식그래프가 온톨로지에 맞는지, 온톨로지로 추론한 결과가 규칙 엔진과 같은지 검사합니다.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "apps", "10-review-chatbot"))
os.environ.pop("DUR_SERVICE_KEY", None)

from graphrag.graph import build_graph, class_id, engine      # noqa: E402
from graphrag.ontology import PC, infer, iri, to_rdf, violations    # noqa: E402

GRAPH = build_graph()
RDF_GRAPH = to_rdf(GRAPH)
INFERRED = infer(RDF_GRAPH)
PRODUCTS = [engine._from_product(p) for p in engine.product_resolver._PRODUCT_MAP]


def node(drug):
    return iri("제품:" + drug["국내 제품명·별칭 예시"])


def test_graph_conforms_to_ontology():
    assert violations(INFERRED) == []


def test_wrong_relation_is_detected():
    """성분 자리에 출처를 잇는 식의 잘못된 관계를 잡아내는지."""
    broken = to_rdf(GRAPH)
    broken.add((iri("제품:타이레놀"), PC.contains, iri("출처:PHARMINFO")))
    assert [v[1] for v in violations(infer(broken))] == [["Ingredient", "Source"]]


def test_inferred_classes_match_engine():
    """추론한 '해당 약물군' = 엔진이 규칙을 찾을 때 쓰는 약물군, 제품 40종 전부."""
    assert len(PRODUCTS) == 40
    for d in PRODUCTS:
        assert set(INFERRED.objects(node(d), PC.inDrugClass)) == {
            iri(class_id(rx)) for rx in d["rule_ids"]}, d["drug_id"]


def test_inferred_rules_match_engine():
    """추론한 '살펴볼 규칙' = 그 약물군이 들어간 규칙, 제품 40종 전부."""
    for d in PRODUCTS:
        expected = {iri("규칙:" + r["interaction_id"]) for r in engine.DEMO_INTERACTIONS
                    if {r["drug_a"], r["drug_b"]} & set(d["rule_ids"])}
        assert set(INFERRED.objects(node(d), PC.relatedRule)) == expected, d["drug_id"]


def test_inferred_relations_are_not_written_in_data():
    """추론 결과가 데이터에 미리 적혀 있으면 위 두 검사는 의미가 없습니다."""
    for prop in (PC.inDrugClass, PC.relatedRule, PC.hasRule):
        assert not list(RDF_GRAPH.triples((None, prop, None)))


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print("PASS ", name)
        except AssertionError as e:
            failed += 1
            print("FAIL ", name, "-", e)
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)

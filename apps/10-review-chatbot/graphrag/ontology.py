"""
온톨로지로 지식그래프 검사·추론하기
===================================

ontology.ttl(OWL 2 RL)이 정한 종류와 관계에 맞춰 그래프를 RDF 로 옮기고, 추론기(owlrl)를 돌립니다.

  - 검사: 관계의 양 끝이 정해진 종류인지, 한 노드가 두 종류에 걸치지 않는지
  - 추론: 제품이 어느 약물군에 해당하고 어떤 규칙을 살펴봐야 하는지

질문에 답할 때는 쓰지 않습니다. 그래프 구조가 맞는지 확인하는 용도이고, 추론 결과가 규칙 엔진과
같은지는 tests/test_ontology.py 가 확인합니다. 실행에는 requirements-ontology.txt 가 필요합니다.

  python -m graphrag.ontology pillcheck.ttl      지식그래프를 RDF(Turtle) 파일로 저장
"""

import os
import sys
from urllib.parse import quote

import owlrl
from rdflib import RDF, RDFS, Graph, Literal, Namespace

HERE = os.path.dirname(os.path.abspath(__file__))
PC = Namespace("https://github.com/qkrvlfg123/pillcheck/ontology#")
DATA = Namespace("https://github.com/qkrvlfg123/pillcheck/data#")

CLASSES = {"제품": PC.Product, "약물군": PC.DrugClass, "성분": PC.Ingredient, "태그": PC.Tag,
           "상호작용 규칙": PC.InteractionRule, "중복 규칙": PC.DuplicateRule,
           "노인주의": PC.ElderlyCaution, "출처": PC.Source}
RELATIONS = {"함유": PC.contains, "소속": PC.belongsTo, "분류": PC.classifiedAs, "태그": PC.hasTag,
             "주의": PC.hasCaution, "출처": PC.cites}


def iri(node_id):
    return DATA[quote(node_id, safe="")]


def to_rdf(g):
    """지식그래프를 RDF 로 옮깁니다. 온톨로지에 없는 종류나 관계가 있으면 KeyError."""
    rdf = Graph()
    rdf.bind("pc", PC)
    rdf.bind("data", DATA)
    for node_id, n in g.nodes.items():
        rdf.add((iri(node_id), RDF.type, CLASSES[n["kind"]]))
        rdf.add((iri(node_id), RDFS.label, Literal(n["name"], lang="ko")))
        for rel, dst, _ in g.out(node_id):
            if rel == "대상":
                prop = PC.appliesTo if n["kind"] == "상호작용 규칙" else PC.countsTag
            else:
                prop = RELATIONS[rel]
            rdf.add((iri(node_id), prop, iri(dst)))
    return rdf


def infer(rdf):
    """온톨로지를 더해 추론한 새 그래프를 돌려줍니다."""
    out = Graph()
    out.parse(os.path.join(HERE, "ontology.ttl"), format="turtle")
    out += rdf
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(out)
    return out


def violations(inferred):
    """관계의 정의역·치역 때문에 서로 다른 종류에 동시에 걸린 노드."""
    kinds = set(CLASSES.values())
    found = []
    for node in set(inferred.subjects(RDF.type)):
        types = kinds & set(inferred.objects(node, RDF.type))
        if len(types) > 1:
            found.append((str(node), sorted(str(t).split("#")[1] for t in types)))
    return sorted(found)


if __name__ == "__main__":
    from .graph import build_graph

    rdf = to_rdf(build_graph())
    problems = violations(infer(rdf))
    if problems:
        sys.exit(f"온톨로지에 맞지 않는 노드: {problems}")
    if len(sys.argv) > 1:
        rdf.serialize(sys.argv[1], format="turtle", encoding="utf-8")
    print(f"온톨로지 검사 통과 (관계와 속성 {len(rdf)}개)")

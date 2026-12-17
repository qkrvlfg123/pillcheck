#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""README 데이터 표의 건수가 shared/data 의 파일과 맞는지 대조.

실행:  python tests/check_doc_numbers.py
       python tests/check_doc_numbers.py --selftest   반대 방향 시험

왜 따로 있는가에 해당하는 설명
------------------------------
test_engine.py 는 엔진의 판정을, selftest_mutations.py 는 그 테스트가 무엇을 막는지,
repro_check.py 는 재실행 일치를 봅니다. README 에 적어 둔 건수는 어느 쪽도 보지 않아,
2026-12-07 에 표의 숫자를 틀리게 바꿔 보니 셋 모두 놓쳤습니다. 표의 모든 줄에 (코드) 와
파일명이 적혀 있으므로 그 파일에서 다시 세어 맞춥니다.
"""
import collections
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "apps", "10-review-chatbot", "shared", "data")
fails = []
checks = 0


def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        fails.append(msg)


def jload(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


def pick(text, before, after, label):
    """before 와 after 사이의 정수를 꺼냅니다. 없거나 여러 번이면 실패로 남깁니다."""
    n = text.count(before)
    if n != 1:
        fails.append(f"{label}: 표식 '{before}' 가 {n}번 나옵니다(1번이어야 합니다)")
        return None
    tail = text.split(before, 1)[1]
    if after not in tail:
        fails.append(f"{label}: '{before}' 뒤에서 '{after}' 를 찾지 못했습니다")
        return None
    raw = tail.split(after, 1)[0].strip()
    try:
        return int(raw)
    except ValueError:
        fails.append(f"{label}: '{raw}' 를 정수로 읽지 못했습니다")
        return None


def count_cell(doc, filename, name):
    """'| `<파일명>` |' 로 시작하는 표 줄의 건수 칸을 집어냅니다."""
    head = "| `" + filename + "` |"
    hits = []
    for ln in doc.splitlines():
        if not ln.startswith(head):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 3:
            hits.append(cells[2])
    if len(hits) != 1:
        fails.append(f"{name}: '{filename}' 표 줄이 {len(hits)}줄 있습니다(1줄이어야 합니다)")
        return ""
    return hits[0]


def main():
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        doc = fh.read()

    ddi = jload("drug_drug_interactions_demo.json")
    nutr = jload("nutrition_profiles.json")
    symp = jload("symptom_pregnancy_guide.json")

    # 한 칸에 숫자가 하나인 줄.
    single = [
        ("drug_dictionary.json", len(jload("drug_dictionary.json")), "종 (코드)",
         "약물사전"),
        ("product_ingredient_map.json", len(jload("product_ingredient_map.json")["products"]),
         "종 (코드)", "제품-성분 매핑"),
        ("drug_drug_interactions_demo.json", len(ddi), "건 (코드)", "상호작용 규칙"),
        ("evidence_sources.json", len(jload("evidence_sources.json")["sources"]),
         "건 (코드)", "근거 출처"),
        ("ingredient_tag_basis.json",
         len(jload("ingredient_tag_basis.json")["tag_definitions"]), "건 (코드)",
         "성분 태그 정의"),
    ]
    for fname, want, after, name in single:
        cell = count_cell(doc, fname, name)
        if not cell:
            ok(False, f"{name}: 건수 칸을 집어내지 못했습니다")
            continue
        got = pick("@@" + cell, "@@", after, name)
        ok(got == want, f"{name}: README {got} != 데이터 파일 {want}")

    # 한 칸에 숫자가 여럿인 줄. 칸 안의 정수를 순서대로 읽어 자리마다 맞춥니다.
    multi = [
        ("nutrition_profiles.json",
         [len(nutr["nutrients"]), len(nutr["by_work_pattern"]), len(nutr["by_age"])],
         ("영양소 안내", "근무 형태별", "연령대별")),
        ("symptom_pregnancy_guide.json",
         [len(symp["symptom_guide"]), len(symp["pregnancy_caution"])],
         ("증상별 안내", "임부 주의")),
    ]
    for fname, wants, names in multi:
        cell = count_cell(doc, fname, fname)
        if not cell:
            ok(False, f"{fname}: 건수 칸을 집어내지 못했습니다")
            continue
        got = [int(x) for x in re.findall(r"[0-9]+", cell)]
        ok(len(got) == len(wants),
           f"{fname}: 건수 칸의 숫자가 {len(got)}개인데 {len(wants)}개를 기대했다 ({cell})")
        for i, (want, name) in enumerate(zip(wants, names)):
            have = got[i] if i < len(got) else None
            ok(have == want, f"{name}: README {have} != 데이터 파일 {want}")

    # 구성 내역 줄. 심각도·조치·근거수준·검증 상태의 분포를 다시 셉니다.
    comp = [ln for ln in doc.splitlines()
            if ln.startswith("- 상호작용 규칙") and "구성 (코드)" in ln]
    if len(comp) != 1:
        fails.append(f"구성 내역 줄이 {len(comp)}줄 있습니다(1줄이어야 합니다)")
    else:
        cl = comp[0]
        got = pick(cl, "- 상호작용 규칙 ", "건의 구성", "구성 줄 전체 건수")
        ok(got == len(ddi), f"구성 줄 전체 건수: README {got} != 데이터 {len(ddi)}")
        sev = collections.Counter(x["severity"] for x in ddi)
        act = collections.Counter(x["action"] for x in ddi)
        lvl = collections.Counter(x["evidence_level_ko"] for x in ddi)
        ver = collections.Counter(x["verification"] for x in ddi)
        spec = [
            ("심각도 HIGH ", ",", sev["HIGH"], "심각도 HIGH"),
            ("HIGH 8, MEDIUM ", ",", sev["MEDIUM"], "심각도 MEDIUM"),
            ("MEDIUM 13, LOW ", ".", sev["LOW"], "심각도 LOW"),
            ("조치 AVOID ", ",", act["AVOID"], "조치 AVOID"),
            ("AVOID 6, CAUTION ", ",", act["CAUTION"], "조치 CAUTION"),
            ("SEPARATE_TIMING ", ".", act["SEPARATE_TIMING"], "조치 SEPARATE_TIMING"),
            ("근거수준 강 ", ",", lvl["강"], "근거수준 강"),
            ("강 2, 중 ", ",", lvl["중"], "근거수준 중"),
            ("중 15, 약 ", ".", lvl["약"], "근거수준 약"),
            ("검증 상태 원문확인 ", ",", ver["VERIFIED_SOURCE"], "검증 원문확인"),
            ("기전추론 ", ".", ver["MECHANISM_INFERRED"], "검증 기전추론"),
        ]
        for before, after, want, name in spec:
            got = pick(cl, before, after, name)
            ok(got == want, f"{name}: README {got} != 데이터 {want}")
        # 분포 합이 전체와 맞는지. 한 칸이 빠져도 합으로 걸립니다.
        for label, counter in (("심각도", sev), ("조치", act),
                               ("근거수준", lvl), ("검증 상태", ver)):
            ok(sum(counter.values()) == len(ddi),
               f"{label} 분포 합 {sum(counter.values())} != 규칙 수 {len(ddi)}")

    if fails:
        print(f"README 건수 대조 실패 {len(fails)}건 / 검사 {checks}개")
        for f in fails:
            print("  -", f)
        return 1
    print(f"README 데이터 표 {checks}개 전부 shared/data 의 파일과 일치")
    return 0


def selftest():
    """README 숫자를 하나씩 틀리게 바꿔 이 검사가 실패로 끝나는지 봅니다."""
    import shutil
    import subprocess
    import tempfile
    cases = [
        ("| 약물사전(약물군) | 27종", "| 약물사전(약물군) | 99종", "약물사전"),
        ("| 제품명-성분 매핑 | 40종", "| 제품명-성분 매핑 | 99종", "제품-성분 매핑"),
        ("| 상호작용 규칙 | 23건", "| 상호작용 규칙 | 99건", "상호작용 규칙"),
        ("| 근거 출처 목록 | 13건", "| 근거 출처 목록 | 99건", "근거 출처"),
        ("| 성분 태그 정의 | 26건", "| 성분 태그 정의 | 99건", "성분 태그 정의"),
        ("| 16종, 7종, 4종 (코드) |", "| 99종, 7종, 4종 (코드) |", "영양소 안내"),
        ("| 16종, 7종, 4종 (코드) |", "| 16종, 99종, 4종 (코드) |", "근무 형태별"),
        ("| 16종, 7종, 4종 (코드) |", "| 16종, 7종, 99종 (코드) |", "연령대별"),
        ("| 7건, 5건 (코드) |", "| 99건, 5건 (코드) |", "증상별 안내"),
        ("| 7건, 5건 (코드) |", "| 7건, 99건 (코드) |", "임부 주의"),
        ("- 상호작용 규칙 23건의 구성", "- 상호작용 규칙 99건의 구성", "구성 줄 전체"),
        ("심각도 HIGH 8, MEDIUM 13, LOW 2",
         "심각도 HIGH 9, MEDIUM 13, LOW 2", "심각도 HIGH"),
        ("심각도 HIGH 8, MEDIUM 13, LOW 2",
         "심각도 HIGH 8, MEDIUM 19, LOW 2", "심각도 MEDIUM"),
        ("심각도 HIGH 8, MEDIUM 13, LOW 2",
         "심각도 HIGH 8, MEDIUM 13, LOW 9", "심각도 LOW"),
        ("조치 AVOID 6, CAUTION 15, SEPARATE_TIMING 2",
         "조치 AVOID 9, CAUTION 15, SEPARATE_TIMING 2", "조치 AVOID"),
        ("조치 AVOID 6, CAUTION 15, SEPARATE_TIMING 2",
         "조치 AVOID 6, CAUTION 19, SEPARATE_TIMING 2", "조치 CAUTION"),
        ("조치 AVOID 6, CAUTION 15, SEPARATE_TIMING 2",
         "조치 AVOID 6, CAUTION 15, SEPARATE_TIMING 9", "조치 SEPARATE_TIMING"),
        ("근거수준 강 2, 중 15, 약 6", "근거수준 강 9, 중 15, 약 6", "근거수준 강"),
        ("근거수준 강 2, 중 15, 약 6", "근거수준 강 2, 중 19, 약 6", "근거수준 중"),
        ("근거수준 강 2, 중 15, 약 6", "근거수준 강 2, 중 15, 약 9", "근거수준 약"),
        ("검증 상태 원문확인 12, 기전추론 11",
         "검증 상태 원문확인 19, 기전추론 11", "검증 원문확인"),
        ("검증 상태 원문확인 12, 기전추론 11",
         "검증 상태 원문확인 12, 기전추론 19", "검증 기전추론"),
    ]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    me = os.path.abspath(__file__)
    base = subprocess.run([sys.executable, me], capture_output=True, env=env, cwd=ROOT)
    if base.returncode != 0:
        print("기준 상태에서 이미 실패합니다. 시험이 뜻을 갖지 못합니다")
        print(base.stdout.decode("utf-8", "replace"))
        return 1
    src = os.path.join(ROOT, "README.md")
    caught = skipped = 0
    with tempfile.TemporaryDirectory() as td:
        bak = os.path.join(td, "README.md")
        shutil.copy2(src, bak)
        try:
            with open(src, encoding="utf-8") as fh:
                orig = fh.read()
            for a, b, label in cases:
                if orig.count(a) != 1:
                    print(f"  건너뜀  {label} ('{a[:30]}' 가 {orig.count(a)}번)")
                    skipped += 1
                    continue
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(orig.replace(a, b, 1))
                r = subprocess.run([sys.executable, me], capture_output=True,
                                   env=env, cwd=ROOT)
                hit = r.returncode != 0
                caught += hit
                print(f"  {'잡음  ' if hit else '못 잡음'}  {label}")
        finally:
            shutil.copy2(bak, src)
    want = len(cases) - skipped
    print(f"반대 방향 시험 {caught} / {want}")
    return 0 if caught == want and skipped == 0 else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(main())

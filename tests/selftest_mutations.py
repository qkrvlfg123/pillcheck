"""회귀 테스트의 역방향 시험.

    python tests/selftest_mutations.py      # 표준 라이브러리만 씁니다. 네트워크 미사용

테스트가 25개 다 통과한다는 사실만으로는 그 테스트가 무엇을 실제로 막고 있는지 알 수 없습니다.
이 스크립트는 추적 중인 파일 전부를 임시 폴더로 복사해 한 곳씩 일부러 어긋나게 바꾸고,
`tests/test_engine.py` 를 그대로 돌려 **어긋남이 FAIL 로 보고되는지** 확인합니다.
DUR 판정은 녹음본 재생(tests/dur_replay.py)으로 대조되므로 DUR 경로의 변경도 함께 시험합니다.

엔진 파일은 저장소에 사본이 3개(원본·배포 번들 2개)이고 `test_deploy_bundles_match_source`
가 사본 간 동일성을 검사합니다. 사본 하나만 바꾸면 그 테스트만 FAIL 하므로, 코드 변경은
**사본 전부에** 같이 적용합니다. 그래야 실제 코드 변경과 같은 상태가 됩니다.
사본 동기화 검사 자체는 M09 로 따로 시험합니다.

원본 파일은 바꾸지 않습니다. 각 사례는 임시 폴더에서만 적용됩니다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ENGINE = "shared/engine/drug_interaction.py"
DUR_CHECK = "shared/dur_client/dur_check.py"
DDI_DATA = "shared/data/drug_drug_interactions_demo.json"


# --------------------------------------------------------------------- 바꾸는 방법

def copies(tmp, suffix):
    """임시 폴더에서 이 상대경로로 끝나는 파일 전부(원본 + 배포 번들)."""
    found = []
    for base, _dirs, files in os.walk(tmp):
        for f in files:
            p = os.path.join(base, f)
            if p.replace("\\", "/").endswith(suffix):
                found.append(p)
    assert found, f"{suffix} 사본을 찾지 못했습니다"
    return found


def patch_all(tmp, suffix, old, new, only_first=False):
    """해당 파일의 모든 사본에서 old 를 new 로 바꿉니다. only_first 면 사본 하나만 바꿉니다."""
    targets = sorted(copies(tmp, suffix))
    if only_first:
        targets = targets[:1]
    for path in targets:
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        assert src.count(old) == 1, f"{path}: 바꿀 대상이 1개가 아닙니다 ({src.count(old)}개)"
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))


def edit_json_all(tmp, suffix, fn):
    for path in sorted(copies(tmp, suffix)):
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        fn(data)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------- DUR 경로

def m_dur_cautions_off(tmp):
    """품목 주의(노인주의·임부금기·특정연령대금기) 조회를 끕니다."""
    patch_all(tmp, DUR_CHECK,
              'types=["노인주의", "임부금기", "특정연령대금기"]',
              "types=[]")


def m_dur_max_try(tmp):
    """성분당 후보 제품 시도 수를 3에서 1로 줄입니다."""
    patch_all(tmp, DUR_CHECK, "MAX_TRY = 3", "MAX_TRY = 1")


def m_dur_one_direction_only(tmp):
    """병용금기를 한 방향(a→b)만 검사하게 합니다. 반대 방향 등재 건을 놓칩니다."""
    patch_all(tmp, DUR_CHECK,
              '            else:\n'
              '                shared = a["own_codes"] & set(b["taboo_partners"].keys())\n'
              '                if shared:\n'
              '                    reason = b["taboo_partners"][next(iter(shared))]',
              '            else:\n'
              '                pass')


def m_dur_expected_fixture(tmp):
    """기대 서명(dur_expected.json) 쪽을 한 곳 바꿉니다. 비교의 반대편을 흔드는 시험."""
    path = os.path.join(tmp, "tests", "fixtures", "dur_expected.json")
    with open(path, encoding="utf-8") as fh:
        want = json.load(fh)
    cid = next(k for k in sorted(want) if want[k].get("taboo"))
    want[cid]["taboo"] = []
    with open(path, "w", encoding="utf-8", newline="") as fh:
        json.dump(want, fh, ensure_ascii=False, sort_keys=True, indent=1)


# --------------------------------------------------------------------- 로컬 엔진

def m_substring_match(tmp):
    """이름 해석을 정확 일치에서 부분 문자열 일치로 되돌린다(과거 버그 재현)."""
    patch_all(tmp, ENGINE,
              "    return _DICT_INDEX.get(_norm(q))",
              "    n = _norm(q)\n"
              "    for _k, _v in _DICT_INDEX.items():\n"
              "        if n and n in _k:\n"
              "            return _v\n"
              "    return None")


def m_short_query_guard_off(tmp):
    """두 글자 미만 입력을 걸러내는 가드를 없앤다(동작 중립으로 예상)."""
    patch_all(tmp, ENGINE,
              "    if len(_norm(q)) < 2:\n        return None",
              "    if False:\n        return None")


def m_polypharmacy_threshold(tmp):
    """다제약물 기준을 5가지에서 4가지로 내립니다."""
    patch_all(tmp, ENGINE, "    if n >= 5:", "    if n >= 4:")


def m_duplicate_threshold(tmp):
    """효능군 중복 탐지 기준을 2개에서 3개로 올립니다."""
    patch_all(tmp, ENGINE,
              "        if len(names) >= 2 and tag in DUPLICATE_TAG_RULES:",
              "        if len(names) >= 3 and tag in DUPLICATE_TAG_RULES:")


def m_statin_rule_widened(tmp):
    """스타틴 규칙(DDI004)의 상대 약을 퀴놀론으로 바꿔 잘못 연결한다(과거 버그 재현)."""
    def fix(data):
        rule = next(r for r in data if r["interaction_id"] == "DDI004")
        rule["drug_b"] = "RX014"
    edit_json_all(tmp, DDI_DATA, fix)


def m_bundle_out_of_sync(tmp):
    """엔진 사본 하나만 바꿔 원본과 배포 번들이 어긋나게 합니다."""
    patch_all(tmp, ENGINE,
              'SEVERITY_LABEL = {"HIGH": "위험"',
              'SEVERITY_LABEL = {"HIGH": "고위험"', only_first=True)


# (ID, 바꾼 내용, 적용 함수, 기대)
CASES = [
    ("M01", "DUR 품목 주의 조회를 끔", m_dur_cautions_off, "잡힘"),
    ("M02", "DUR 후보 제품 시도 수 3 → 1", m_dur_max_try, "덮이지 않음"),
    ("M03", "DUR 병용금기를 한 방향만 검사", m_dur_one_direction_only, "잡힘"),
    ("M04", "기대 서명 파일을 한 곳 바꿈", m_dur_expected_fixture, "잡힘"),
    ("M05", "이름 해석을 부분 문자열 일치로", m_substring_match, "잡힘"),
    ("M06", "다제약물 기준 5 → 4", m_polypharmacy_threshold, "잡힘"),
    ("M07", "효능군 중복 기준 2 → 3", m_duplicate_threshold, "잡힘"),
    ("M08", "스타틴 규칙을 퀴놀론에 연결", m_statin_rule_widened, "잡힘"),
    ("M09", "배포 번들 사본 하나만 바꿈", m_bundle_out_of_sync, "잡힘"),
    ("M10", "두 글자 미만 입력 가드 제거", m_short_query_guard_off, "덮이지 않음"),
]

# 기대가 "덮이지 않음"인 두 사례의 근거.
#
# M02 (DUR 후보 제품 시도 수) - 테스트가 덮지 못하는 범위.
#   녹음본의 대표 조합은 첫 후보 제품에 병용금기가 등재돼 있어 시도 수를 줄여도 판정이 같습니다.
#   덮으려면 2번째 이후 후보에서만 병용금기가 나오는 성분을 찾아 녹음본에 넣어야 합니다
#   (식약처 실제 호출이 필요해 보류).
#
# M10 (두 글자 미만 입력 가드) - 동작이 바뀌지 않는 변경.
#   해석은 전부 정확 일치이고 사전 색인에 한 글자 키가 0개입니다. 사전 표제어의 첫 글자 전부를
#   가드 없이 넣어 봐도 해석되는 입력이 없습니다(확인 결과 0건). 가드는 이중 방어선이라
#   없애도 결과가 같습니다. 테스트 빈틈이 아니라 중립 변경으로 기록합니다.


# --------------------------------------------------------------------- 실행

def tracked_files():
    r = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode == 0 and r.stdout.strip():
        return [f for f in r.stdout.splitlines() if f.strip()]
    skip = {".git", "__pycache__", "node_modules", ".venv", ".next"}
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            out.append(os.path.relpath(os.path.join(base, f), ROOT).replace("\\", "/"))
    return out


def make_copy(files):
    tmp = tempfile.mkdtemp(prefix="pillcheck_selftest_")
    for rel in files:
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(tmp, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(src, dst)
    return tmp


def run_tests(tmp):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("DUR_SERVICE_KEY", None)          # 네트워크를 쓰지 않도록 키를 빼고 돌립니다
    r = subprocess.run([sys.executable, os.path.join(tmp, "tests", "test_engine.py")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=tmp, env=env, timeout=600)
    failed = re.findall(r"^FAIL  (\S+)", r.stdout, re.M)
    return failed, r.returncode, r.stdout + r.stderr


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    files = tracked_files()
    base = make_copy(files)
    try:
        failed, rc, out = run_tests(base)
        if failed or rc != 0:
            print("바꾸지 않은 상태에서 이미 실패합니다:", failed or f"종료코드 {rc}")
            print(out[-2000:])
            return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)

    rows = []
    for cid, desc, mutate, expect in CASES:
        tmp = make_copy(files)
        try:
            mutate(tmp)
            failed, rc, out = run_tests(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        got = "잡힘" if (failed or rc != 0) else "덮이지 않음"
        note = ", ".join(n.replace("test_", "") for n in failed[:2]) or ("예외로 중단" if rc else "-")
        if len(failed) > 2:
            note += f" 외 {len(failed) - 2}개"
        rows.append((cid, desc, expect, got, note))

    width = max(len(d) for _, d, *_ in rows)
    print("회귀 테스트 역방향 시험: 일부러 어긋나게 바꿨을 때의 결과\n")
    print(f"{'ID':4s} {'바꾼 내용':{width}s} {'기대':10s} {'관측':10s} 잡아낸 테스트")
    for cid, desc, expect, got, note in rows:
        print(f"{cid:4s} {desc:{width}s} {expect:10s} {got:10s} {note}")

    wrong = [r for r in rows if r[2] != r[3]]
    caught = sum(1 for r in rows if r[3] == "잡힘")
    print(f"\n{len(rows)}개 중 {caught}개를 테스트가 잡아냈습니다. 기대와 다른 사례 {len(wrong)}개.")
    for cid, desc, expect, got, _ in wrong:
        print(f"  - {cid} {desc}: 기대 {expect}, 관측 {got}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

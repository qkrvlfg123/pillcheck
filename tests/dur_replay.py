"""
DUR 조회 녹음·재생 — 판정이 바뀌지 않았는지 네트워크 없이 확인하는 도구
=====================================================================

왜 필요한가에 대한 설명이 아니라, 무엇을 보장하는지에 대한 설명입니다.

DUR 경로는 외부 API(식약처 DUR 품목정보·의약품 허가정보)에 의존합니다. 그래서
"코드를 바꿨는데 판정이 그대로인가"를 라이브 호출로 확인하면 식약처 응답 변동·
일시 500 이 섞여 코드 탓인지 네트워크 탓인지 구분되지 않습니다.

이 도구는 외부 응답을 한 번 녹음해 고정한 뒤(`record`), 같은 녹음을 코드에
재생해(`verify`) 판정 서명을 기대값과 대조합니다. 네트워크·서비스키 없이 돌아가며,
요청을 (엔드포인트, 파라미터) 키로 찾으므로 캐시나 병렬 조회처럼 **요청 순서가
달라지는 변경에도 그대로 쓸 수 있습니다**.

쓰는 법:
    python tests/dur_replay.py verify     # 녹음본으로 재생해 기대값과 대조(네트워크 불필요)
    python tests/dur_replay.py record     # 식약처를 실제 호출해 녹음본·기대값을 다시 만듦
                                          #   (DUR_SERVICE_KEY 필요. 응답이 갱신되면 기대값도 바뀜)
    python tests/dur_replay.py show       # 현재 녹음본으로 뽑은 서명을 보기

덮는 범위와 덮지 못하는 것:
- 일부러 동작을 바꿔보고 차이가 보고되는지 확인합니다. 이 시험은 손으로 하지 않고
  `tests/selftest_mutations.py` 가 매번 같은 방식으로 돌립니다(2026-12-04 자동화).
  주의 유형 수집을 막으면 차이를 잡아냅니다(M01).
- 반면 `dur_check.MAX_TRY`(첫 후보 제품에 병용금기 등재가 없을 때 다음 후보를 시도하는
  횟수)를 3에서 1로 줄여도 차이가 없습니다(M02). 녹음에 담긴 약 48개 중 "첫 후보는 등재가 없고
  뒤 후보에는 있는" 약이 없어서, 이 조합들에서는 재시도 분기가 판정을 바꾸지 않습니다.
  **MAX_TRY 관련 회귀는 이 녹음본으로 잡히지 않습니다.** 잡으려면 그 분기를 실제로 타는
  약을 찾아 CASES 와 녹음본에 추가해야 합니다.
- 병용금기를 한 방향만 검사하도록 바꿔도 녹음본으로는 차이가 없었습니다(대표 조합이 양쪽 모두
  등재돼 있습니다). 이쪽은 가짜 프로필을 쓰는 단위 테스트로 덮었다
  (`test_dur_taboo_is_detected_in_both_directions`).

대조 항목(서명):
    DUR  — 병용금기 목록(약 쌍·사유), 품목기준코드, 품목명, 금기 파트너 전체,
           주성분 코드, 주의 유형별 건수, 미해석 약, available
    로컬 — mode, 위험도 등급, 발동한 규칙 ID 전체, 리포트 길이
"""
import copy
import gzip
import json
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(HERE, "fixtures")
TAPE_PATH = os.path.join(FIXTURES, "dur_tape.json.gz")   # 응답 본문이 커서 압축해 둡니다
EXPECTED_PATH = os.path.join(FIXTURES, "dur_expected.json")

# 대표 조합 — DUR 경로의 분기를 모두 지나도록 고릅니다.
CASES = [
    ["심바스타틴", "클래리스로마이신"],   # 병용금기 검출(근병증·횡문근융해)
    ["돔페리돈", "에스시탈로프람"],       # 병용금기 검출(QTc 연장)
    ["스틸녹스"],                        # 품목 주의만 있음(노인·임부·연령대)
    ["와파린", "이부프로펜"],              # 로컬 규칙은 발동, DUR 병용금기는 미등재
    ["타이레놀", "겔포스"],               # DUR 내용이 거의 없는 조합
    ["심바스타틴", "심바스타틴"],          # 같은 약 중복 입력
    ["심바스타틴", "없는약이름XYZ"],       # 미해석 약이 섞인 경우
    ["와파린", "이부프로펜", "심바스타틴", "클래리스로마이신", "타이레놀"],  # 다약제
]


def _read_json(path):
    opener = gzip.open if path.endswith(".gz") else io.open
    with opener(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path, obj, indent=0):
    opener = gzip.open if path.endswith(".gz") else io.open
    with opener(path, "wt", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, sort_keys=True, indent=indent)


def tape_key(endpoint, params):
    """녹음 키 — 요청 순서와 무관하게 찾도록 (엔드포인트, 정렬된 파라미터)로 만듭니다."""
    return json.dumps([endpoint, sorted((str(k), str(v)) for k, v in params.items())],
                      ensure_ascii=False, sort_keys=True)


def case_id(case):
    return " + ".join(case)


def signature(engine, drugs):
    """한 조합의 판정 결과를 비교 가능한 형태로 납작하게 만듭니다."""
    r = engine.check(list(drugs), use_dur=True)
    d = r.get("dur") or {}
    return {
        "available": d.get("available"),
        "taboo": sorted([h["a"], h["b"], h["reason"]] for h in d.get("combination_taboo") or []),
        # JSON 왕복 후에도 같은 모양이어야 하므로 전부 리스트로 둡니다(튜플은 리스트로 바뀝니다)
        "profiles": sorted([p["label"], p["item_seq"], p["item_name"],
                            sorted([k, v] for k, v in p["taboo_partners"].items()),
                            sorted(p["own_codes"]),
                            sorted([k, len(v)] for k, v in (p["cautions"] or {}).items())]
                           for p in d.get("profiles") or []),
        "unresolved": sorted(d.get("unresolved") or []),
        "mode": r.get("mode"),
        "level": (r.get("overall_risk") or {}).get("level"),
        "rules": sorted(x["interaction_id"] for x in r.get("axis1_interactions") or []),
        "report_len": len(engine.format_report(r)),
    }


def _load_engine():
    """배포 번들과 같은 방식으로 엔진을 올립니다(테스트가 쓰는 경로와 일치)."""
    sys.path.insert(0, os.path.join(ROOT, "apps", "10-review-chatbot", "app"))
    import drug_advisor  # noqa: F401  경로를 sys.path 에 넣습니다
    import drug_interaction as engine
    return engine, engine.dur_api, sys.modules["drug_permit_resolver"]


def install_replay(engine, api, resolver, tape):
    """외부 호출을 녹음 재생으로 바꿉니다. 녹음에 없는 요청은 즉시 드러나게 예외로 만듭니다."""
    missing = []

    def play_dur(endpoint, params, _retries=2):
        k = tape_key(endpoint, params)
        if k not in tape["dur"]:
            missing.append(k)
            raise api.DURError(f"녹음에 없는 요청: {k}")
        return copy.deepcopy(tape["dur"][k])

    def play_res(params, retries=2):
        k = tape_key(None, params)
        if k not in tape["resolve"]:
            missing.append(k)
            raise resolver.ResolveError(f"녹음에 없는 요청: {k}")
        return copy.deepcopy(tape["resolve"][k])

    api._get, resolver._get = play_dur, play_res
    resolver._CACHE = {}
    resolver._save_cache = lambda c: None
    api.SERVICE_KEY = api.SERVICE_KEY or "FIXTURE"   # 키 가드 통과용(네트워크는 쓰지 않음)
    api.clear_cache()
    return missing


def fixture_exists():
    return os.path.exists(TAPE_PATH) and os.path.exists(EXPECTED_PATH)


def signatures_from_tape():
    """녹음본으로 재생해 대표 조합의 서명을 만듭니다. (서명, 녹음 누락 목록)

    끝나면 교체했던 함수를 되돌린다 — 같은 프로세스에서 이어 도는 다른 테스트가
    재생 상태를 물려받지 않게 하기 위함입니다.
    """
    engine, api, resolver = _load_engine()
    tape = _read_json(TAPE_PATH)
    saved = (api._get, resolver._get, api.SERVICE_KEY, resolver._CACHE, resolver._save_cache)
    try:
        missing = install_replay(engine, api, resolver, tape)
        sigs = {case_id(c): signature(engine, c) for c in CASES}
    finally:
        (api._get, resolver._get, api.SERVICE_KEY,
         resolver._CACHE, resolver._save_cache) = saved
        api.clear_cache()
    return sigs, missing


def verify():
    """기대값과 다른 항목을 돌려줍니다. 빈 리스트면 일치."""
    got, missing = signatures_from_tape()
    want = _read_json(EXPECTED_PATH)
    diffs = []
    if missing:
        diffs.append(f"녹음에 없는 요청 {len(missing)}건: {missing[:2]}")
    for cid in sorted(set(want) | set(got)):
        if cid not in got:
            diffs.append(f"{cid}: 서명 생성 안 됨")
        elif cid not in want:
            diffs.append(f"{cid}: 기대값에 없는 조합")
        elif want[cid] != got[cid]:
            for field in sorted(set(want[cid]) | set(got[cid])):
                if want[cid].get(field) != got[cid].get(field):
                    diffs.append(f"{cid} / {field}: 기대 {str(want[cid].get(field))[:120]} "
                                 f"!= 실제 {str(got[cid].get(field))[:120]}")
    return diffs


def record():
    """식약처를 실제 호출해 녹음본과 기대값을 다시 만듭니다. DUR_SERVICE_KEY 필요."""
    engine, api, resolver = _load_engine()
    if not api.SERVICE_KEY:
        raise SystemExit("DUR_SERVICE_KEY 가 없습니다. 환경변수나 dur_client/.env 에 넣고 다시 실행합니다.")
    tape = {"dur": {}, "resolve": {}}
    od, orr = api._get, resolver._get

    def rec_dur(endpoint, params, _retries=2):
        body = od(endpoint, params, _retries)
        tape["dur"][tape_key(endpoint, params)] = body
        return body

    def rec_res(params, retries=2):
        items = orr(params, retries)
        tape["resolve"][tape_key(None, params)] = items
        return items

    api._get, resolver._get = rec_dur, rec_res
    resolver._CACHE = {}
    resolver._save_cache = lambda c: None
    api.clear_cache()
    golden = {}
    for case in CASES:
        golden[case_id(case)] = signature(engine, case)
        print(f"  녹음: {case_id(case)}", flush=True)
    os.makedirs(FIXTURES, exist_ok=True)
    _write_json(TAPE_PATH, tape)
    _write_json(EXPECTED_PATH, golden, indent=1)
    print(f"녹음본 {os.path.getsize(TAPE_PATH)/1024:.0f}KB "
          f"(DUR {len(tape['dur'])}건·해석 {len(tape['resolve'])}건), 기대값 {len(golden)}건 저장")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "verify"
    if cmd == "record":
        record()
    elif cmd == "show":
        sigs, missing = signatures_from_tape()
        print(json.dumps(sigs, ensure_ascii=False, indent=1)[:4000])
        print("녹음 누락:", len(missing))
    else:
        d = verify()
        if d:
            print(f"차이 {len(d)}건")
            for x in d[:20]:
                print("  -", x)
            sys.exit(1)
        print(f"대표 조합 {len(CASES)}건 전부 기대값과 일치(네트워크 미사용)")

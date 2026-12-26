"""
식약처 DUR 병용금기 저장본
==========================

식약처 DUR을 실시간으로 조회하면 25초에서 2분 넘게 걸리고 자주 끊깁니다. 웹 화면에서는 기다릴 수 없으므로,
이 앱이 알아듣는 약 이름 전부를 미리 조회해 dur_snapshot.json에 저장해 두고 씁니다.
금기 판정은 실시간 조회와 같은 코드(dur_check.check_interactions)가 합니다.

저장본은 만든 날짜의 자료입니다. 그 뒤에 바뀐 금기는 다시 만들어야 반영됩니다.

    python -m graphrag.dur_snapshot        # 다시 만들기 (DUR_SERVICE_KEY 필요, 중간에 끊겨도 이어서 받음)
"""

import json
import os
import sys

from .graph import advisor, engine

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dur_snapshot.json")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        return None


SNAPSHOT = load()


def known_names():
    """이 앱이 문장에서 찾아내는 약 이름과, 일상어를 바꿔 넣는 약물군 이름."""
    return sorted(set(advisor._CANDIDATE_NAMES) | {d["약물군"] for d in engine.DRUG_DICT})


def check(drugs):
    """저장본으로 병용금기를 확인합니다. engine.augment_with_dur()의 result["dur"]와 같은 모양입니다.

    drugs: [(입력한 이름, 약 dict)]. 저장본에 없는 이름은 unresolved에 넣습니다.
    """
    if not SNAPSHOT:
        return {"available": False, "reason": "DUR 저장본이 없습니다."}
    saved = SNAPSHOT["profiles"]

    def profile(label, product_name=None, eng_ingredient=None, with_cautions=True):
        p = saved.get(product_name)
        return {"label": label, "item_seq": p and p["item_seq"], "item_name": p and p["item_name"],
                "resolved": bool(p), "own_codes": set(p["own_codes"]) if p else set(),
                "taboo_partners": {c: SNAPSHOT["reasons"][i] for c, i in p["taboo_partners"].items()} if p else {},
                "cautions": {}}

    items = [{"label": d["약물군"], "product_name": name} for name, d in drugs]
    out = engine.dur_check.check_interactions(items, with_cautions=False, profile=profile)
    return {"available": True, "as_of": SNAPSHOT["as_of"], **out}


def build(work_path):
    """식약처에서 다시 받아 저장합니다. work_path에 받은 만큼 적어 두고 이어서 받습니다."""
    import datetime
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    api, resolver = engine.dur_api, sys.modules["drug_permit_resolver"]
    if not api.SERVICE_KEY:
        sys.exit("DUR_SERVICE_KEY가 필요합니다.")
    resolver._save_cache = lambda cache: None       # 조회 캐시 파일은 남기지 않습니다

    def iter_items(endpoint, params, max_pages=40, size=500):
        """dur_api._iter_items와 같고, 한 번에 받는 건수만 500건으로 늘렸습니다."""
        for page in range(1, max_pages + 1):
            body = api._get(endpoint, {**params, "pageNo": page, "numOfRows": size})
            items = body.get("items") or []
            if isinstance(items, dict):
                items = items.get("item", [])
            yield from items
            if not items or page * size >= (body.get("totalCount") or 0):
                return

    api._iter_items = iter_items
    done = {}
    if os.path.exists(work_path):
        with open(work_path, encoding="utf-8") as f:
            done = json.load(f)
    lock = threading.Lock()

    def fetch(name):
        eng = engine._english_ingredient(engine.resolve_drug(name, online=False))
        for attempt in range(6):
            try:
                return name, engine.dur_check.dur_profile(name, name, eng, with_cautions=False)
            except Exception as e:                  # 끊김이 잦아 여러 번 다시 시도합니다
                error = type(e).__name__
                time.sleep(1 + attempt)
        return name, error

    todo = [n for n in known_names() if n not in done]
    failed = []
    with ThreadPoolExecutor(max_workers=api.MAX_WORKERS) as pool:
        for future in as_completed([pool.submit(fetch, n) for n in todo]):
            name, p = future.result()
            if isinstance(p, str):
                failed.append(name)
                print(f"실패 {name}: {p}", flush=True)
                continue
            with lock:
                done[name] = {"item_seq": p["item_seq"], "item_name": p["item_name"], "resolved": p["resolved"],
                              "own_codes": sorted(p["own_codes"]), "taboo_partners": p["taboo_partners"]}
                with open(work_path, "w", encoding="utf-8") as f:
                    json.dump(done, f, ensure_ascii=False)
            print(f"{len(done)}/{len(known_names())} {name}: 금기 상대 {len(p['taboo_partners'])}", flush=True)
    if failed:
        sys.exit(f"{len(failed)}개를 받지 못했습니다. 다시 실행하면 이어서 받습니다.")

    # 이 앱의 약끼리만 비교하므로, 상대 성분도 이 앱의 약에 든 것만 남깁니다.
    ours = {c for p in done.values() for c in p["own_codes"]}
    reasons, profiles = [], {}
    for name in sorted(done):
        p = done[name]
        if not p["resolved"]:
            continue
        partners = {}
        for code, reason in sorted(p["taboo_partners"].items()):
            if code in ours:
                if reason not in reasons:
                    reasons.append(reason)
                partners[code] = reasons.index(reason)
        profiles[name] = {"item_seq": p["item_seq"], "item_name": p["item_name"],
                          "own_codes": p["own_codes"], "taboo_partners": partners}
    snapshot = {"source": "식품의약품안전처 의약품안전사용서비스(DUR) 품목정보 OpenAPI",
                "as_of": datetime.date.today().isoformat(),
                "names_checked": len(done), "not_found": sorted(n for n in done if not done[n]["resolved"]),
                "reasons": reasons, "profiles": profiles}
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"저장: 약 이름 {len(profiles)}개, 허가정보에서 못 찾은 이름 {len(snapshot['not_found'])}개")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else PATH + ".part")

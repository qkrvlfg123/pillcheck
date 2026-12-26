"""
제품명 → 성분 해석기
====================

사용자가 '게보린', '이지엔6에이스' 같은 제품명을 입력하면 주성분으로 바꿉니다.
같은 브랜드도 종류별로 성분이 다를 수 있으므로(예: 이지엔6 시리즈) 제품 단위로
매핑합니다.

해석 순서:
  1순위 - 로컬 검증 매핑(product_ingredient_map.json) — 흔한 제품, 오프라인 동작
  2순위 - 식약처 e약은요/의약품허가정보 API — 매핑에 없는 제품 실시간 조회

* 제품 성분은 리뉴얼로 바뀔 수 있습니다. 최종 확인은 식약처 API/약사가 합니다.
"""

import json
import os
import re
import sys

HERE = os.path.dirname(__file__)
DATA_DIR = os.path.join(HERE, "..", "data")
DUR_DIR = os.path.join(HERE)  # e약은요 클라이언트도 dur_client에 둡니다


def _load(name):
    with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
        return json.load(f)


_PRODUCT_MAP = _load("product_ingredient_map.json")["products"]

# e약은요 API는 선택적 (서비스키 없으면 로컬만)
try:
    from edrug_api import lookup_product_ingredients  # noqa
    _EDRUG_AVAILABLE = True
except Exception:
    _EDRUG_AVAILABLE = False


def _norm(text):
    """비교용 정규화: 공백 제거 + 대소문자 무시."""
    return re.sub(r"\s+", "", str(text)).casefold()


def resolve_product(query, online=True):
    """
    제품명 → {"product", "ingredients", "ingredient_tags", "source", ...} 또는 None.
    로컬 매핑 우선, 없으면 식약처 API(가능 시). online=False면 네트워크를 쓰지 않습니다.
    """
    q = _norm(query)
    if len(q) < 2:
        return None

    # 1순위: 로컬 검증 매핑 (제품명·별칭 정확 일치)
    # 이전에는 부분 일치(q in name or name in q)였는데, 같은 브랜드의 다른 제품으로 잘못 해석됐습니다.
    # 예: '이지엔6'(시리즈 5종 중 불명) → 아세트아미노펜 제품, '타이레놀콜드' → 일반 타이레놀
    for p in _PRODUCT_MAP:
        names = [p["product"]] + p.get("aliases", [])
        if any(q == _norm(name) for name in names):
            return {**p, "resolved_by": "local_map"}

    # 2순위: 식약처 e약은요 API
    if online and _EDRUG_AVAILABLE and os.environ.get("DUR_SERVICE_KEY"):
        try:
            api_result = lookup_product_ingredients(q)
            if api_result:
                return {**api_result, "resolved_by": "mfds_api"}
        except Exception:
            pass

    return None


def resolve_many(queries):
    """여러 제품명을 한 번에 해석. (해석된 것, 못 찾은 것) 반환."""
    resolved, unresolved = [], []
    for q in queries:
        r = resolve_product(q)
        if r:
            resolved.append((q, r))
        else:
            unresolved.append(q)
    return resolved, unresolved


if __name__ == "__main__":
    tests = ["게보린", "타이레놀", "이지엔6에이스", "이지엔6프로", "판피린큐", "은교산", "듣보약"]
    for t in tests:
        r = resolve_product(t)
        if r:
            print(f"{t:12} → 성분 {r['ingredients']} / 태그 {r['ingredient_tags']} ({r['resolved_by']})")
        else:
            print(f"{t:12} → 못 찾음 (식약처 API 연동 시 조회 가능)")

"""재실행 일치 확인 - 같은 입력으로 두 번 돌려 같은 판정이 나오는지 본다.

실행
    python tests/repro_check.py                 # 저장소 루트에서
    python tests/repro_check.py --write-report  # results 기록까지 갱신

네트워크와 서비스키가 필요하지 않다. 받은 사람이 그대로 돌릴 수 있다.

왜 두 번 돌리는지
    seed 를 박는 것이 목적이 아니라 "같은 입력에 같은 결과"가 목적이다. 이 저장소의
    엔진은 난수를 쓰지 않지만, 사전 순회 순서나 파일 경로가 출력에 섞이면 재실행에서
    판정이 흔들린다. 그래서 두 번째 실행은 조건을 하나 바꾼다 - PYTHONHASHSEED 를
    다른 값으로 두고 작업 폴더 경로도 다르게 한다.

비교 범위
    1. 엔진 데모 3개(약물 상호작용·영양 안내·증상 안내)의 출력이 두 실행에서 같은지,
       그리고 커밋된 데모 출력 파일과 같은지
    2. 근거 검증(verify_evidence.py)이 만드는 근거 장부가 커밋된 EVIDENCE_LEDGER.md 와 같은지
    3. DUR 녹음본 대조(dur_replay.py verify)의 판정이 두 실행에서 같은지
    4. 회귀 테스트(test_engine.py)의 통과 수가 두 실행에서 같은지

덮지 못하는 범위
    식약처 DUR 라이브 조회는 키가 있어야 하고 응답이 바뀔 수 있어 비교 대상이 아니다.
    대신 녹음본(tests/fixtures/dur_tape.json.gz)으로 판정 불변만 확인한다.
    구조 기반 예측 실험(ml/ddi-structure-model)은 44MB 다운로드와 약 10분 학습이 필요해
    이 비교에 넣지 않는다. 그 결과는 시드 3개의 값이 metrics_by_seed.csv 에 남아 있다.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "packages" / "shared" / "engine"

# (스크립트, 커밋된 출력 파일) - 출력 파일이 없으면 두 실행 사이만 비교
DEMOS = [
    (ENGINE / "drug_interaction.py", ENGINE / "demo_output.txt"),
    (ENGINE / "nutrition_guide.py", ENGINE / "nutrition_demo.txt"),
    (ENGINE / "symptom_guide.py", ENGINE / "symptom_demo.txt"),
]


def run(args, cwd, hashseed):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = str(hashseed)
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.run([sys.executable, *[str(a) for a in args]], cwd=str(cwd), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def norm(text):
    """줄 끝 공백과 개행 방식 차이를 지운다. 판정 내용만 비교한다."""
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-report", action="store_true")
    args = ap.parse_args()
    bad, report = [], []

    print("=== 재실행 일치 확인 ===")
    print(f"환경: python {sys.version.split()[0]} (표준 라이브러리만 사용)")

    # 1. 엔진 데모
    print("\n[엔진 데모 3개를 두 조건으로]")
    for script, committed in DEMOS:
        outs = []
        for hashseed in ("0", "12345"):
            d = Path(tempfile.mkdtemp(prefix="repro_"))
            try:
                rc, so, se = run([script], d, hashseed)
                if rc != 0:
                    bad.append(f"{script.name} 실패(코드 {rc})\n{se[-600:]}")
                    outs.append(None)
                    continue
                outs.append(norm(so))
            finally:
                shutil.rmtree(d, ignore_errors=True)
        if None in outs:
            continue
        if outs[0] != outs[1]:
            bad.append(f"{script.name}: 두 실행의 출력이 다름")
        else:
            lines = len(outs[0].split("\n"))
            if committed.is_file():
                want = norm(committed.read_text(encoding="utf-8"))
                if want != outs[0]:
                    bad.append(f"{script.name}: 커밋된 {committed.name} 과 출력이 다름")
                else:
                    report.append(f"{script.name} - 두 실행 일치, 커밋된 {committed.name}"
                                  f"({lines}줄)과도 일치")
            else:
                report.append(f"{script.name} - 두 실행 일치({lines}줄)")
        print(f"  {script.name} 완료")

    # 2. 근거 검증과 근거 장부
    print("\n[근거 검증]")
    ledger = ROOT / "packages" / "shared" / "EVIDENCE_LEDGER.md"
    before = ledger.read_text(encoding="utf-8") if ledger.is_file() else None
    outs = []
    for hashseed in ("0", "12345"):
        rc, so, se = run([ENGINE / "verify_evidence.py"], ENGINE, hashseed)
        if rc != 0:
            bad.append(f"verify_evidence.py 실패(코드 {rc})\n{se[-600:]}")
        outs.append((rc, norm(so)))
    if len(outs) == 2 and outs[0] != outs[1]:
        bad.append("verify_evidence.py 의 출력이 조건에 따라 달라짐")
    elif outs:
        report.append(f"verify_evidence.py - 두 실행 일치(종료 코드 {outs[0][0]})")
    if before is not None:
        after = ledger.read_text(encoding="utf-8")
        if norm(before) != norm(after):
            bad.append("EVIDENCE_LEDGER.md 를 다시 만들었더니 커밋된 내용과 다름")
            ledger.write_text(before, encoding="utf-8")   # 작업 폴더를 원래대로
        else:
            report.append("EVIDENCE_LEDGER.md - 다시 만든 결과가 커밋된 내용과 같음")

    # 3. DUR 녹음본 대조
    print("\n[DUR 녹음본 대조]")
    outs = []
    for hashseed in ("0", "12345"):
        rc, so, se = run([ROOT / "tests" / "dur_replay.py", "verify"], ROOT, hashseed)
        outs.append((rc, norm(so)))
    if outs[0] != outs[1]:
        bad.append("dur_replay.py verify 의 판정이 조건에 따라 달라짐")
    elif outs[0][0] != 0:
        bad.append(f"dur_replay.py verify 가 실패(코드 {outs[0][0]})")
    else:
        report.append("dur_replay.py verify - 두 실행의 판정 일치(네트워크 없이 녹음본으로 대조)")

    # 4. 회귀 테스트
    print("\n[회귀 테스트]")
    outs = []
    for hashseed in ("0", "12345"):
        rc, so, se = run([ROOT / "tests" / "test_engine.py"], ROOT, hashseed)
        outs.append((rc, norm(so)))
    if outs[0] != outs[1]:
        bad.append("test_engine.py 의 결과가 조건에 따라 달라짐")
    elif outs[0][0] != 0:
        bad.append(f"test_engine.py 가 실패(코드 {outs[0][0]})")
    else:
        report.append("test_engine.py - 두 실행의 통과 결과 일치")

    print("\n=== 결과 ===")
    for line in report:
        print("  " + line)
    if bad:
        print("\n=== 어긋난 항목 ===")
        for line in bad:
            print("  " + line)
        print(f"\n재실행 일치 실패 - {len(bad)}건")
    else:
        print("\n재실행 일치 확인됨")

    if args.write_report:
        from datetime import date
        out = ROOT / "tests" / "repro_report.md"
        lines = [
            "# 재실행 일치 확인 결과", "",
            f"확인 날짜 {date.today().isoformat()}. 생성 도구 `tests/repro_check.py`.",
            f"환경 Python {sys.version.split()[0]}, 표준 라이브러리만 사용. 네트워크·서비스키 불필요.", "",
            "같은 입력으로 두 번 실행해 판정을 비교한 기록. 두 번째 실행은 조건을 하나 바꿈 - "
            "`PYTHONHASHSEED` 를 다른 값으로 두고 작업 폴더 경로도 다르게 둠.", "",
            "## 비교 결과", "", *[f"- {line}" for line in report], "",
        ]
        if bad:
            lines += ["## 어긋난 항목", "", *[f"- {line}" for line in bad], ""]
        lines += [
            "## 덮지 못한 범위", "",
            "- 식약처 DUR 라이브 조회는 서비스키가 있어야 하고 응답이 바뀔 수 있어 비교 대상이 아님. "
            "녹음본(`tests/fixtures/dur_tape.json.gz`)으로 판정 불변만 확인.",
            "- 구조 기반 예측 실험(`ml/ddi-structure-model`)은 44MB 다운로드와 약 10분 학습이 "
            "필요해 넣지 않음. 시드 3개의 값은 `results/metrics_by_seed.csv` 에 남아 있음.",
            "", ]
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n기록: {out}")

    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())

# 재실행 일치 확인 결과

확인 날짜 2026-12-05. 생성 도구 `tests/repro_check.py`.
환경 Python 3.14.5, 표준 라이브러리만 사용. 네트워크·서비스키 불필요.

같은 입력으로 두 번 실행해 판정을 비교한 기록. 두 번째 실행은 조건을 하나 바꿈 - `PYTHONHASHSEED` 를 다른 값으로 두고 작업 폴더 경로도 다르게 둡니다.

## 비교 결과

- drug_interaction.py - 두 실행 일치, 커밋된 demo_output.txt(161줄)과도 일치
- nutrition_guide.py - 두 실행 일치, 커밋된 nutrition_demo.txt(38줄)과도 일치
- symptom_guide.py - 두 실행 일치, 커밋된 symptom_demo.txt(82줄)과도 일치
- verify_evidence.py - 두 실행 일치(종료 코드 0)
- EVIDENCE_LEDGER.md - 다시 만든 결과가 커밋된 내용과 같음
- dur_replay.py verify - 두 실행의 판정 일치(네트워크 없이 녹음본으로 대조)
- test_engine.py - 두 실행의 통과 결과 일치

## 덮지 못한 범위

- 식약처 DUR 라이브 조회는 서비스키가 있어야 하고 응답이 바뀔 수 있어 비교 대상이 아닙니다. 녹음본(`tests/fixtures/dur_tape.json.gz`)으로 판정 불변만 확인.
- 구조 기반 예측 실험(`ml/ddi-structure-model`)은 44MB 다운로드와 약 10분 학습이 필요해 넣지 않습니다. 시드 3개의 값은 `results/metrics_by_seed.csv` 에 남아 있습니다.

# 샘플 문서

파이프라인이 바로 돌아가도록 넣어 둔 예시 문서 8개입니다.

| 파일 | 분야 | 내용 |
|---|---|---|
| 01_diabetes_type2.txt | 의료 | 제2형 당뇨병 개요 |
| 02_hypertension.txt | 의료 | 고혈압 개요 |
| 03_dyslipidemia.txt | 의료 | 이상지질혈증 개요 |
| 04_painkiller_precautions.txt | 의약품 | 해열진통제 복용 시 주의 사항 |
| 05_antibiotics_use.txt | 의약품 | 항생제의 올바른 사용 |
| 06_drug_food_interactions.txt | 의약품 | 약과 음식의 상호작용 |
| 07_carbon_spatial_map.txt | 공간·환경 | 탄소공간지도 구축 보고서 요약 |
| 08_urban_heat_vulnerability.txt | 공간·환경 | 도시 폭염 취약성 공간 분석 보고서 요약 |

모두 널리 알려진 내용을 바탕으로 이 저장소에서 직접 쓴 글입니다. 특정 기관의 공식 문서를 옮긴 것이 아니며, 진료나 복약 결정의 근거로 쓸 수 없습니다. 공간·환경 문서 두 개도 실제 보고서가 아니라 그런 보고서가 흔히 다루는 내용을 요약한 형태로 쓴 예시입니다.

실제 문서로 바꾸려면 이 폴더의 `.txt`, `.md` 파일을 교체하거나, `.env` 의 `DATA_DIR` 를 다른 폴더로 지정한 뒤 `python build_index.py` 를 다시 실행합니다. 이 `README.md` 는 색인 대상에서 빠집니다.

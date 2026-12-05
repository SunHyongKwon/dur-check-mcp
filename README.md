# dur-check MCP

복용 중인 약 목록을 식품의약품안전처 DUR(의약품안전사용서비스) 공공데이터와 대조하는 MCP 서버입니다. 2026 비 마이 에이전트 공모전 출품작 "약 같이 먹어도 돼?"의 도구 서버입니다.

- 전송: MCP Streamable HTTP, `POST /mcp`, 포트 8000
- 도구
  - `check_medications(drug_names, age?, pregnant?)`: 병용금기, 같은 성분 중복, 효능군 중복, 노인주의, 임부금기, 특정연령대금기, 용량·투여기간 기준을 고정 형식 보고서로 돌려줍니다.
  - `find_drug(name)`: 약 이름 하나가 어떤 허가 제품과 성분으로 확인되는지 알려 줍니다.
- 판정은 `data/snapshot.sqlite`(날짜가 박힌 공공데이터 스냅샷)만으로 합니다. 실행 중 외부 호출이 없어 같은 입력에 같은 결과가 나옵니다.

## 데이터 출처와 이용 조건

공공데이터포털(data.go.kr)에서 받은 식품의약품안전처 데이터입니다.
- 식품의약품안전처_의약품안전사용서비스(DUR)성분정보 (DURIrdntInfoService03)
- 식품의약품안전처_의약품 제품 허가정보 (DrugPrdtPrmsnInfoService08)

스냅샷 갱신: `DATA_GO_KR_KEY=... python3 scripts/build_snapshot.py`

## 실행

```
pip install -r requirements.txt
python server.py
pytest -q tests/test_core.py
```

이 서버의 결과는 진단이나 처방이 아닙니다. 약을 바꾸기 전에 약사나 의사와 상담하세요.

## 데이터 흐름과 외부 전송

- 두 도구 모두 MCP 도구 주석 `readOnlyHint=true`, `openWorldHint=false`, `destructiveHint=false`를 선언합니다.
- 서버는 컨테이너에 내장된 `data/snapshot.sqlite`만 읽기 전용으로 엽니다. 실행 중 외부 네트워크 호출 코드가 없습니다(`durcheck/`, `server.py`에 HTTP 클라이언트 사용 없음). 외부 API 호출은 스냅샷을 만드는 오프라인 스크립트(`scripts/build_snapshot.py`)에만 있고, 이 스크립트는 이미지에 들어가지 않습니다.
- 요청 내용(약 이름, 나이)은 저장하거나 기록하지 않습니다.

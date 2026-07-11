# Excel2Dashboard — Basic v1.0

엑셀/CSV를 업로드하면 자동으로 열 타입을 판별하고, 기술통계·차트·그룹집계·피벗까지 보여주는
**세션 1회성** 데이터 대시보드입니다. 저장은 하지 않습니다 — 새로고침하면 업로드한 데이터는 사라집니다.

3부작(Basic → Pro → Team) 중 1부. 자세한 배경은 [`PRD_Excel2Dashboard_Basic_v0.1.md`](./PRD_Excel2Dashboard_Basic_v0.1.md) 참고.

## 실행 방법

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload
```

브라우저에서 `http://127.0.0.1:8000` 접속. `sample_data/`에 테스트용 엑셀/CSV 샘플이 있습니다.

## 기능

- **업로드·파싱**: xlsx/xls/csv, 헤더 1행 전제, CSV 인코딩(UTF-8/EUC-KR) 자동 감지, 파일 10MB/5만 행 상한.
- **열 타입 판별**: 수치/범주/날짜/불리언 자동 분류 + 결측률 표시 + 드롭다운 수동 교정(교정 시 결측률 재계산).
- **기술통계**: 수치열(개수·결측·평균·중앙값·최소/최대·표준편차·Q1/Q3), 범주열(고유값 수·최빈값·상위 빈도).
- **시각화(5종)**: 히스토그램·막대·꺾은선·산점도·상관 히트맵. 열 타입 기반 자동 추천 + 축/열을 고르는 수동 생성. 부적합 조합은 UI에서 걸러지고 서버에서도 재검증.
- **그룹 집계**: 범주열 1~2개 기준 group-by + 집계함수(합/평균/개수/최소/최대) → 표 + 막대 차트.
- **피벗**: 행×열(범주) × 값(수치, 집계함수) 피벗 표 + 히트맵 스타일 차트. 칸 수(행 카테고리×열 카테고리)가 너무 크면 거부.
- **PNG 다운로드**: 모든 차트(추천/수동/집계/피벗)를 화면에 표시된 것과 동일한 PNG로 다운로드. 파일명에 차트 종류·열 이름 반영.

## 스택 · 아키텍처

- **백엔드**: Python + FastAPI + pandas. 파싱·타입판별·통계·집계·차트 생성을 담당.
- **차트**: 서버에서 matplotlib으로 PNG 생성. 화면 표시와 다운로드가 **같은 PNG 바이트**를 재사용(추가 요청 없음, 형식 불일치 없음).
- **프론트**: 바닐라 HTML/JS (프레임워크·빌드도구 없음).
- **저장**: 없음. 업로드된 데이터는 프로세스 메모리(`session_store.py`)에만 있고, 서버 재시작이나 새로고침 시 사라짐. DB·localStorage 모두 미사용.

## 폴더 구조

```
app/
  main.py            # FastAPI 라우터 — core 모듈 호출만, 로직 없음
  models.py          # JSON 데이터 계약 (Dataset, ChartSpec, AggregateSpec, PivotSpec 등)
  session_store.py   # uuid -> (DataFrame, 열 메타) 세션 메모리 저장소
  core/
    parse.py         # 파일 바이트 -> DataFrame (순수 함수)
    infer_types.py   # DataFrame -> 열 타입 판별 + 강제 형변환 (순수 함수)
    stats.py         # DataFrame + 타입 -> 기술통계 (순수 함수)
    charts.py        # (DataFrame, 열 메타, ChartSpec) -> PNG 바이트 (순수 함수)
    aggregate.py      # group-by 집계 · 피벗 (순수 함수)
    errors.py         # AppError — 4xx 변환용 공통 예외
templates/index.html
static/app.js, static/style.css
sample_data/          # 테스트용 샘플 엑셀·CSV
requirements.txt
```

## 이음새 3원칙 (Pro/Team 확장의 출발점)

PRD가 요구한 3가지 원칙이 어디에 구현됐는지:

1. **로직 ↔ UI/라우팅 분리** — `app/core/*.py`는 FastAPI를 import하지 않는 순수 함수 모듈. `app/main.py`는 이 모듈들을 호출만 한다.
2. **직렬화 가능한 JSON 데이터 계약** — `app/models.py`의 `Dataset`, `ChartSpec`, `AggregateSpec`, `PivotSpec`이 전부 pydantic 모델(JSON 직렬화 보장). Basic에서는 요청 즉시 쓰이고 버려지지만, 이 스키마 그대로 Pro에서 DB 레코드가 되고 Team에서 공유 단위가 된다.
3. **id 부여** — 업로드 시 데이터셋마다 `uuid`(`session_store`의 key)를 부여해 전역 상태 하나에 다 담는 구조를 피했다.

## Basic 범위 밖 (의도적 제외)

- **저장·프로젝트·엑셀 재호출·분석결과 저장** → Pro의 역할. Basic은 세션 1회성이 전제.
- **로그인·다중사용자·공유·권한** → Team의 역할.
- 다중 시트, SVG 내보내기, 실시간 협업, 예측/머신러닝, 인터랙티브(줌·툴팁) 차트는 Basic/Pro/Team 어디에서도 계획에 없음.

## API 요약

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/upload` | 파일 업로드 → 파싱·타입판별 → `Dataset` 반환 |
| PUT | `/api/datasets/{id}/column-type` | 열 타입 수동 교정 |
| GET | `/api/datasets/{id}/stats` | 기술통계 |
| GET | `/api/datasets/{id}/chart-recommendations` | 자동 추천 차트 목록 |
| POST | `/api/datasets/{id}/chart` | 차트 PNG 생성 |
| POST | `/api/datasets/{id}/aggregate` | 그룹 집계 표 |
| POST | `/api/datasets/{id}/aggregate/chart` | 그룹 집계 막대 PNG |
| POST | `/api/datasets/{id}/pivot` | 피벗 표 |
| POST | `/api/datasets/{id}/pivot/chart` | 피벗 히트맵 PNG |

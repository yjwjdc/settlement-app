# Settlement Backend

FastAPI + SQLAlchemy 2.x + Alembic + SQLite 기반 정산 API 서버.

- Python 3.12 이상 (CI는 3.12 기준)
- 모든 명령은 `backend/` 디렉터리에서 실행한다.

## 설치

```bash
python -m venv .venv
# Windows (Git Bash): source .venv/Scripts/activate
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## 설정 (환경 변수)

| 변수 | 기본값 | 설명 |
|---|---|---|
| `DATABASE_URL` | `backend/settlement.db` 절대 경로의 SQLite URL | 개발 DB (gitignore 대상). 실행 위치(cwd)와 무관 |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | 허용 origin, 쉼표로 구분. 개발용 프론트 origin만 둔다 |

테스트는 테스트마다 임시 디렉터리의 별도 SQLite 파일을 사용하며 개발 DB를 건드리지 않는다.

## DB migration

```bash
alembic upgrade head                              # 최신 스키마로 적용
alembic revision --autogenerate -m "<message>"    # 새 migration 생성 (기존 migration은 수정하지 않는다)
```

## 데이터 모델 (스펙 7장)

모델은 `app/models.py`, 스키마는 migration `0001`이 만든다.

- 비율은 만분율 정수(bp, 12.5% → `1250`), 금액은 원 정수, 월은 `YYYY-MM` 문자열(형식 CHECK).
- `prescriptions`에는 `prescription_date` / `submitted_date`만 저장한다. 처방월·제출월은
  `Prescription.prescription_month` / `submitted_month` 프로퍼티(`app.models.month_of`)로 파생한다.
- SQLite 외래키는 `app.db.create_db_engine`이 만드는 엔진에서 연결마다 `PRAGMA foreign_keys=ON`으로
  강제된다. Alembic migration 엔진은 SQLite batch 재생성을 위해 pragma를 켜지 않는다.
- "이벤트 상품은 해당 제약사 소속": `events(product_id, pharma_id)` → `products(id, pharma_id)` 복합 FK로
  DB가 강제한다(`product_id`가 NULL인 제약사 전체 이벤트는 검사 대상 아님).
- 확정 스냅샷(`settlement_dealer_results`, `settlement_line_results`)은 표시 이름(딜러·등급·제약사·상품·병원)과
  처방일·제출일·수량·단가를 함께 복사해 확정 후 마스터·처방이 바뀌어도 요약과 상세 모달을 그대로 재현한다.
  CHECK로 `PAID`가 아닌 라인의 지급액 0, 처방 금액 = 수량×단가, 실지급액 = 세전 − 세금, 근로소득자 세금 0을 강제한다.

## Seeder

```bash
python -m app.seed
```

- `DATABASE_URL`(미설정 시 개발 DB)에 대해 먼저 `alembic upgrade head`를 적용한 뒤(이미 head면 변경 없음),
  모든 도메인 테이블 행을 지우고 예시 데이터를 한 트랜잭션으로 넣는다. 스키마는 Seeder가 보장한다.
- 모든 id가 고정이라 몇 번을 실행해도 같은 데이터가 된다. 확정된 정산은 넣지 않는다(기존 확정분도 삭제).
- 테스트는 `app.seed.reset_and_seed(engine)` / `upgrade_to_head(url)`을 임시 DB에 호출한다.

### 시드 데이터

| 구분 | 데이터 |
|---|---|
| 정산담당자 | 1 정산담당자 |
| 등급 | 1 골드, 2 실버 |
| 딜러 | 1 김근로(EMPLOYEE, 골드), 2 이근로(EMPLOYEE, 실버), 3 박사업(BUSINESS, 골드), 4 최사업(BUSINESS, 실버), 5 정신입(EMPLOYEE, 실버, 처방 없음) |
| 제약사(수수료율 / 소액 기준) | 1 한빛제약 40% / 100,000원, 2 누리제약 35% / 없음, 3 다온제약 30% / 50,000원 |
| 상품(기본율) | 1 한빛정 12%, 2 한빛캡슐 10%, 3 한빛시럽 없음, 4 누리정 15%, 5 누리연고 없음, 6 누리주사 8%, 7 다온정 11%, 8 다온패치 9% |
| 특별 수수료 | (한빛제약, 골드) 18%, (다온제약, 실버) 13% |
| 이벤트 | 1 누리제약 전 상품 +2%p(2026-10~11), 2 누리정 +5%p(2026-11~12), 3 한빛정 +3%p(2026-12), 4 다온제약 전 상품 +1%p(2026-09) |
| 처방 | 32건, 처방일 2026-09-03 ~ 2026-12-09 |

### 시나리오별 재현 데이터 (처방 id)

| 시나리오 (스펙 7.1) | 처방 id | 내용 |
|---|---|---|
| `NOT_APPROVED` (대기) | 5, 18, 31 | `PENDING` |
| `NOT_APPROVED` (반려) | 11, 22 | `REJECTED` |
| `OTHER_MONTH` (늦은 제출) | 12, 24 | 12: 처방 2026-10 / 제출 2026-11 → 2026-11 조회 시 표시, 2026-10에 계산. 24: 처방 2026-11 / 제출 2026-12 |
| `NO_RATE` / 기본율 없는 상품 | 7, 17, 30 | 누리연고(기본율·특별 수수료 없음), 실버 등급의 한빛시럽 |
| 기본율 없는 상품이 특별 수수료로 지급 | 9, 14 | 골드 등급의 한빛시럽 → 특별 18% |
| `BELOW_MINIMUM` (기준 미만) | 4, 19, 29 | 딜러·제약사 합계 30,000 < 50,000 / 45,000 < 50,000 / 25,000 < 100,000 |
| 소액 기준과 정확히 동일 → 지급 | 1, 16(+17), 28 | 합계 100,000 / 100,000(NO_RATE 라인 17 포함) / 50,000 |
| `NO_RATE`가 소액 미만 묶음 안에 있을 때 | 30 | `NO_RATE`가 `BELOW_MINIMUM`보다 우선 |
| `PAID` | 1, 2, 3, 6, 8, 9, 10, 13 ~ 16, 20, 21, 23, 25 ~ 28, 32 등 | |
| 특별 수수료 우선 (기본율 있는 상품) | 1, 13, 20, 21, 25, 26 | 한빛정·한빛캡슐 골드 18%(기본 12%/10%), 다온정 실버 13%(기본 11%) |
| 이벤트 적용 | 2, 6, 10, 23, 25, 27, 32 | 제약사 이벤트·상품 이벤트 각각 |
| 이벤트 미적용 (기간 밖) | 1, 3, 13, 28 | 한빛정 이벤트는 12월만, 누리 이벤트는 10월부터, 다온 이벤트는 9월만 |
| 상품 이벤트와 제약사 이벤트 중복 | 15 | 2026-11 누리정: +2%p와 +5%p 중 큰 +5%p 1개만 |
| 늦은 제출이 소액 기준 판정에 포함 | 8, 9, 12 | 2026-10 박사업×한빛제약: 늦은 제출 12 포함 115,000 ≥ 100,000 |
| 근로소득자 / 개인사업자 | 딜러 1·2 / 3·4 | 둘 다 `PAID` 라인 보유 |
| 라인별 1원 미만 버림 | 23 | 9,331원 × 10% = 933.1 → 933 |
| 처방 없는 딜러(0원 행) | 딜러 5 | |

## 실행

```bash
uvicorn app.main:create_app --factory --reload
# 확인: GET http://127.0.0.1:8000/api/health -> {"status":"ok"}
```

## API (Issue #5, #6, #18 범위)

| 메서드 | 경로 | 행위자 헤더 | 설명 |
|---|---|---|---|
| GET | `/api/actors` | 불필요 | `[{type, id, name}]` 정산담당자 → 딜러, 각 id순 |
| GET | `/api/settlements?month=YYYY-MM` | 필수 | 월 정산 요약. 딜러별로 확정 딜러는 스냅샷, 미확정 딜러는 예상. `dealer_count`·`confirmed_count`, `totals`(전체)·`confirmed_totals`(확정 행만). 딜러는 본인 1행, `company_revenue`·행 `can_confirm` 필드 없음 |
| GET | `/api/settlements/lines?month=&dealer_id=&status=&page=&size=` | 필수 | 처방 라인 상세(처방월 = M 또는 제출월 = M·처방월 ≠ M), `size` 기본 50·최대 100. 확정 딜러의 라인은 스냅샷, 항목·최상위 `is_final` |
| POST | `/api/settlements/{month}/dealers/{dealer_id}/confirm` | 필수(정산담당자) | 딜러별 정산 확정 → 201 + 갱신된 월 요약(정산담당자 형식, 해당 행 `is_final=true`) |
| GET | `/api/rates?month=&pharma_id=&dealer_id=&page=&size=` | 필수 | (딜러, 상품)별 기본율·특별 수수료·이벤트 추가율·적용률. 정산담당자만 `company_rate` |
| GET | `/api/pharma-companies` | 필수 | `[{id, name}]` 이름순 (필터 선택지) |

- 행위자: `X-Actor-Type: MANAGER|DEALER`, `X-Actor-Id: <양의 정수>`. 누락·형식 오류·없는 행위자는 401 `UNAUTHENTICATED`.
  **헤더는 위조 가능하므로 보안 경계가 아니다(스펙 4.1).** 식별은 `app/actors.py`의 `get_current_actor` 한 곳에 모여 있어 인증 도입 시 교체한다.
- 금액은 모두 `app.domain.settlement_engine.calculate_settlement` 결과다(`app/services/settlement_query.py`가 고정 횟수 쿼리로 데이터를 로드해 호출).
- 딜러가 타인 `dealer_id`로 lines·rates를 요청하면 존재 여부와 무관하게 403 `FORBIDDEN`, 정산담당자가 없는 `dealer_id`를 지정하면 404 `NOT_FOUND`(rates는 없는 `pharma_id`도 404).

### 정산 확정 (스펙 6.7, 변경 3: 딜러별)

- 현재 시각은 `app/clock.py`의 `get_clock` 의존성(Asia/Seoul, 실제 시각)으로 얻는다. 테스트는
  `app.dependency_overrides[get_clock]`로 `FixedClock`을 주입한다(`tests/conftest.py`의 `clock` fixture).
- 확정 단위는 (월, 딜러). 검사 순서: 딜러 행위자 403 `FORBIDDEN` → 없는 딜러 404 `NOT_FOUND` →
  이미 확정된 (월, 딜러) 409 `ALREADY_CONFIRMED`(동시 요청이 `(month, dealer_id)` unique에 걸린 경우도 같은 오류) →
  확정 가능 시각(M 다음 달 15일 00:00 KST) 전 409 `CONFIRM_TOO_EARLY`. 처방이 없는 0원 딜러도 확정할 수 있다.
- 그 딜러의 계산과 스냅샷 저장(`settlements` 1행, `settlement_dealer_results` 1행, 그 딜러의 `settlement_line_results`)은
  한 트랜잭션이며 실패 시 전부 롤백된다. 다른 딜러에는 영향이 없다.
- `confirmed_at`은 UTC로 저장하고 응답에서는 KST(`+09:00`)로 표시한다.
- 행 `can_confirm`(정산담당자 응답에만) = 그 딜러 미확정 && 현재 시각 ≥ `confirmable_at`.
- lines 최상위 `is_final`: `dealer_id` 지정(딜러 행위자는 본인) 시 그 딜러 확정 여부, 미지정 시 딜러가 1명 이상이고 전원 확정일 때만 true.
- migration `0002`는 기존 월 단위 확정을 스냅샷이 있는 딜러별 확정으로 나누고(스냅샷 값 불변), 딜러 스냅샷이 없는 월 확정은 삭제한다.
  downgrade는 같은 월의 딜러별 확정을 가장 작은 id 행으로 합친다.

### 수수료율 조회 (스펙 6.8)

- 적용률은 엔진의 `resolve_rate`, 이벤트 추가율은 `max_event_bonus`를 그대로 사용한다(정산 계산과 같은 규칙).
- 비율은 퍼센트 문자열(소수 둘째 자리) 또는 `null`. `event_bonus_rate`는 M에 적용 가능한 이벤트가 없으면 `null`.
- 정렬: 딜러 id → 제약사 id → 상품 id. 요청 페이지의 행만 계산한다.

## 검사

```bash
ruff check .
ruff format --check .
mypy .
pytest
```

저장소 루트에서 커밋 전 빠른 검사(ruff check / ruff format --check)는 `pre-commit`으로 실행한다.

```bash
pre-commit install          # 최초 1회, git hook 설치
pre-commit run --all-files  # 수동 실행
```

## 오류 응답 형식

모든 오류는 `{"error": {"code": "...", "message": "..."}}` 형식이다.

| 상황 | 상태 | code |
|---|---|---|
| 요청 검증 오류 | 422 | `VALIDATION_ERROR` |
| 없는 경로 | 404 | `NOT_FOUND` |
| 허용되지 않은 메서드 | 405 | `METHOD_NOT_ALLOWED` |
| 처리되지 않은 예외 | 500 | `INTERNAL_ERROR` (상세는 서버 로그에만 기록) |
| 도메인 오류 | 클래스별 | `app.errors.DomainError` 하위 클래스의 `code` (`FORBIDDEN` 403, `NOT_FOUND` 404, `CONFIRM_TOO_EARLY`·`ALREADY_CONFIRMED` 409 등) |

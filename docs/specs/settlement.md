# 딜러 월별 정산 시스템 기능 스펙

- 상태: APPROVED
- 작성일: 2026-12-12
- 승인일: 2026-12-12
- 관련 Issue: 이슈 생성 후 GitHub Issue 목록 참조 (각 Issue 본문에 이 문서와 섹션을 연결)

## 1. 목적 및 배경

A회사는 제약사를 대신해 병원·약국 의약품 영업을 수행하며, 영업 인력을 딜러라 한다(소속 근로소득자 / 개인사업자).
딜러가 제출한 처방 중 승인된 건을 처방월 기준으로 계산해 딜러별 월 지급액을 산출하고, 정산 확정일(처방월 다음 달 15일) 이후 최종 정산액으로 확정하는 시스템을 만든다.

## 2. 목표

1. 처방월 단위로 딜러별 예상 정산액을 계산·조회한다.
2. 처방 라인마다 정산 상태(승인 아님 / 다른 처방월 / 수수료율 없음 / 소액 기준 / 지급)를 표시한다.
3. 수수료율 규칙(상품 기본율, 특별 수수료, 이벤트 추가율), 제약사별 소액 기준, 원천징수 3.3%를 적용한다.
4. 정산담당자가 확정일 이후 **딜러별로** 정산을 확정하면 해당 딜러의 결과를 스냅샷으로 고정한다.
5. 정산담당자는 전체, 딜러는 본인 데이터만 조회한다(서버에서 강제).
6. 수수료율 조회 화면을 제공한다.
7. PC·모바일 반응형 UI, 상단 월 선택, 테이블 새로고침을 제공한다.

## 3. 비목표

- 로그인/회원가입/비밀번호 등 실제 인증
- 처방 제출, 처방 승인·반려, 수수료율·이벤트·소액 기준 관리(CRUD) 화면 → 데이터는 Seeder로만 입력
- 정산 확정 취소·재확정, 자동 스케줄러 확정, 여러 딜러 일괄 확정
- 실제 송금, 세무 신고, 근로소득세 계산(근로소득자는 세전 금액만 표시)
- 수수료율 변경 이력(기간별 수수료율)
- 엑셀 내보내기, 알림

## 4. 사용자 및 권한

| 행위자 | 정산 요약 | 처방 상세 | 수수료율 조회 | A회사 수입 | 정산 확정 |
|---|---|---|---|---|---|
| 정산담당자(MANAGER) | 전체 딜러 | 전체 딜러 | 전체 | 조회 가능 | 가능 |
| 딜러(DEALER) | 본인 1행 | 본인 처방만 | 본인 등급 기준 적용률만 | 불가(응답에서 제외) | 불가 |

### 4.1 행위자 식별 (로그인 없음)

- 화면 상단 사용자 선택 드롭다운에서 행위자를 선택한다(정산담당자 1명 + 딜러 목록, Seeder 데이터).
- 모든 API 요청에 헤더를 보낸다: `X-Actor-Type: MANAGER | DEALER`, `X-Actor-Id: <정수 id>`.
- 서버는 헤더의 행위자가 실제 존재하는지 검증하고, 권한 규칙을 서버에서 강제한다.
- **한계 명시**: 이 헤더는 누구나 위조할 수 있으므로 실제 보안 경계가 아니다. 운영 배포 시 인증 도입이 선행되어야 한다. 단 인가 로직은 "현재 행위자" 의존성 한 곳에 모아 인증 도입 시 교체 가능하게 한다.

## 5. 사용자 시나리오

1. 정산담당자가 월(예: 2026-11)을 선택한다 → 딜러별 처방 금액, 지급액, 원천징수, 실지급액, A회사 수입, 딜러별 상태(예상/최종)와 확정 진행 현황을 본다.
2. 정산담당자가 요약 테이블에서 특정 딜러 행을 클릭 → 별도 페이지 이동 없이 **처방 상세 모달**이 열리고, 그 딜러의 처방 건별 처방 금액, 적용 수수료율, 지급액, 정산 상태를 본다.
3. 2026-12-15 00:00(KST) 이후 정산담당자가 2026-11 요약에서 딜러 행의 [확정] 버튼을 누르고 확인 모달에서 금액을 확인한 뒤 확정한다 → 그 딜러 행은 이후 "최종"으로 표시되고 값이 고정된다. 다른 딜러는 각각 따로 확정한다.
4. 딜러가 본인을 선택해 같은 화면에 접근 → 본인 데이터만 보인다. 다른 딜러 id로 요청하면 403.
5. 누구나 새로고침 버튼으로 현재 월 데이터를 다시 조회한다.

## 6. 기능 요구사항

### 6.0 용어와 월 기준

- **처방 건(라인)**: 처방 데이터 1행. 딜러, 상품, 수량, 단가, 처방일, 제출일, 승인 상태를 가진다.
- **처방일 / 처방월**: 병원에서 처방이 발생한 날짜와 그 월. **정산 계산과 월별 조회의 기준은 처방월이다.**
- **제출일 / 제출월**: 딜러가 처방을 시스템에 제출한 날짜와 그 월. 계산에는 쓰지 않고 "다른 처방월" 표시에만 쓴다.
- **정산 확정일(15일)**: 날짜로 데이터를 자르는 기준이 아니라, 처방월 `M`의 정산을 확정할 수 있게 되는 시점(`M` 다음 달 15일)이다. 그 전까지 `M` 처방이 늦게 제출되면 `M` 예상 정산액에 반영된다.

### 6.1 정산 대상 라인과 상태

선택 월을 `M`(YYYY-MM)이라 한다. 조회 대상 처방 라인은 다음 합집합이다.
- `처방월 = M` 인 라인 (→ 계산 대상 후보)
- `제출월 = M` 이면서 `처방월 ≠ M` 인 라인 (→ "다른 처방월" 표시용, 계산 제외. 해당 처방월 정산에서 계산된다)

라인 상태는 아래 순서로 **처음 해당하는 하나**로 결정한다.

| 우선순위 | 상태 코드 | 표시명 | 조건 | 지급액 |
|---|---|---|---|---|
| 1 | `NOT_APPROVED` | 승인 아님 | 승인 상태가 `APPROVED`가 아님(대기/반려) | 0 |
| 2 | `OTHER_MONTH` | 다른 처방월 | `prescription_month ≠ M` | 0 |
| 3 | `NO_RATE` | 수수료율 없음 | 특별 수수료와 상품 기본율이 모두 없음 | 0 |
| 4 | `BELOW_MINIMUM` | 소액 기준 | 해당 딜러·제약사 묶음 합계가 소액 기준 미만 | 0 |
| 5 | `PAID` | 지급 | 위 모두 해당 없음 | 계산값 |

### 6.2 금액 계산

- 처방 금액 = 수량 × 단가 (원, 정수)
- 적용 수수료율 = (특별 수수료 있으면 특별 수수료, 없으면 상품 기본율) + 이벤트 추가율
  - 특별 수수료: (제약사, 딜러 등급) 조합에 정의된 비율. 있으면 상품 기본율은 무시한다.
  - 딜러 등급은 특별 수수료를 찾는 기준으로만 쓰인다.
  - 기본율과 특별 수수료가 모두 없으면 `NO_RATE`이며 이벤트 추가율도 적용하지 않는다.
- 라인 지급액 = floor(처방 금액 × 적용 수수료율) — **라인마다 1원 미만 버림 후 합산**
- 이벤트 추가율(6.3)은 %p로 더한다.

### 6.3 이벤트

- 이벤트는 `제약사`를 필수로, `상품`을 선택으로 지정한다.
  - 상품 미지정 → 해당 제약사 전 상품 대상
  - 상품 지정 → 해당 상품만 대상
- 기간은 시작 월~종료 월(양 끝 포함). `M`이 기간 안에 있을 때만 적용한다.
- 한 라인에 적용 가능한 이벤트가 여러 개면 **추가율이 가장 큰 1개만** 적용한다(중복 합산 없음).

### 6.4 소액 기준

- 제약사별 소액 기준(원)을 둔다. 미설정은 0원(기준 없음)으로 본다.
- `M`의 승인 라인(`APPROVED` 이고 `prescription_month = M`)을 딜러·제약사별로 **처방 금액** 합산한다. `NO_RATE` 라인도 합계에 포함한다.
- 합계 < 소액 기준 이면 그 묶음의 (NO_RATE가 아닌) 라인은 모두 `BELOW_MINIMUM`, 지급액 0원. 합계 = 기준이면 지급한다.

### 6.5 딜러별 합계와 원천징수

- 세전 지급액 = 딜러의 `PAID` 라인 지급액 합
- 개인사업자(`BUSINESS`):
  - 소득세 = floor(세전 지급액 × 3%)
  - 지방소득세 = floor(소득세 × 10%)
  - 실지급액 = 세전 지급액 − 소득세 − 지방소득세
- 근로소득자(`EMPLOYEE`): 소득세 0, 지방소득세 0, 실지급액 = 세전 지급액
- `M`에 대상 라인이 하나도 없는 딜러도 정산담당자 요약에는 0원 행으로 표시한다.

### 6.6 A회사 수입 (정산담당자 전용)

- 라인별 A회사 수입 = floor(처방 금액 × 제약사 수수료율), 대상은 `APPROVED` 이고 `prescription_month = M` 인 라인(딜러 소액 기준·수수료율 유무와 무관).
- 딜러 행위자 응답에는 필드 자체를 포함하지 않는다.

### 6.7 정산 확정 (딜러별)

- 확정 단위는 **(처방월 `M`, 딜러)** 이다. 한 번에 한 딜러만 확정한다(일괄 확정 없음).
- 확정 가능 시각 = `M` 다음 달 15일 00:00 KST (예: 2026-12 → 2027-01-15 00:00 KST). 모든 딜러에 동일하다.
- 정산담당자만 확정할 수 있다. 확정 가능 시각 전이면 거부한다.
- 확정 시 해당 시점의 **그 딜러** 계산 결과(그 딜러의 라인별 상태·수수료율·금액, 딜러 합계, A회사 수입)를 스냅샷으로 저장한다. 다른 딜러에는 영향이 없다.
- 조회 시 확정된 딜러의 행·라인은 스냅샷을 반환하며 `is_final = true` ("최종"). 미확정 딜러의 행·라인은 실시간 계산이며 `is_final = false` ("예상").
- 이미 확정된 (월, 딜러)는 다시 확정할 수 없다(취소 없음).
- 딜러 확정 후 추가·변경된 그 딜러의 처방이나 수수료율은 그 딜러의 확정 결과에 반영되지 않는다. 미확정 딜러에는 반영된다.
- 소액 기준(6.4)은 딜러·제약사 단위, A회사 수입(6.6)은 라인 단위로 계산되므로 딜러별 확정과 독립적이다.
- 현재 시각은 주입 가능한 Clock으로 얻는다(테스트에서 고정).

### 6.8 수수료율 조회

- `M` 기준으로 (딜러, 상품)별 기본율, 특별 수수료, 이벤트 추가율, 최종 적용률을 보여 준다.
- 정산담당자: 전체 딜러 × 전체 상품, 제약사 수수료율 포함. 딜러: 본인 행만, 제약사 수수료율 제외.
- 제약사·딜러로 필터할 수 있다. 제약사 필터 선택지는 `GET /api/pharma-companies`, 딜러 필터 선택지(정산담당자만)는 `GET /api/actors`로 얻는다.

### 6.9 화면

공통 헤더: 사용자 선택 드롭다운, 월 선택(기본값: 현재 KST 기준 전월), 새로고침 버튼, 화면 탭(정산 요약 / 수수료율).

1. **정산 요약**: 딜러별 행.
   - 상단에 확정 진행 배지 "확정 N / 전체 M명"(서버 `confirmed_count` / `dealer_count`)과 확정 가능 시각을 표시한다.
   - 행마다 "예상" / "최종(확정일시)" 배지(서버 행 `is_final`, `confirmed_at`).
   - 합계 행은 2줄: "확정 합계"(서버 `confirmed_totals`)와 "전체 합계(예상 포함)"(서버 `totals`).
   - 정산담당자 화면은 행마다 [확정] 버튼을 두고, 서버가 그 행에 `can_confirm = true`를 준 경우만 활성한다. 딜러 행위자 화면에는 [확정] 버튼을 표시하지 않는다. 표시 여부는 응답 행에 `can_confirm` 필드가 있는지로 정한다(딜러 행위자 응답에는 이 필드가 없다, 8.1).
   - **확정 확인 모달**: [확정] 클릭 시 열린다. 제목 "<딜러명> <M> 정산 확정", 내용은 그 행의 딜러명·유형·등급·처방 금액·세전 지급액·소득세·지방소득세·실지급액·A회사 수입(서버 값 그대로)과 "확정 후에는 취소할 수 없습니다." 안내. 버튼 [취소] / [확정]. [확정]은 요청 중 비활성(중복 제출 방지), 성공 시 요약 재조회 후 모달 닫기, 409/403/404는 사용자용 메시지. 포커스 이동·ESC 닫기·닫은 뒤 [확정] 버튼으로 포커스 복귀.
   - [확정] 버튼 클릭·키 입력은 행 클릭(처방 상세 모달 열기)으로 전파되지 않는다.
   - **처방 상세 모달**: 딜러 행 클릭(또는 Enter/Space) 시 열린다. 해당 딜러의 처방 건 테이블(처방일, 제출일, 제약사, 상품, 병원, 수량, 단가, 처방 금액, 적용률, 지급액, 상태)과 상태 필터, 페이지네이션을 제공한다. 딜러 행위자는 본인 행만 있으므로 본인 상세만 열 수 있다.
   - 모달은 포커스 이동·ESC 닫기·닫은 뒤 원래 행으로 포커스 복귀를 지원한다. 모바일에서는 전체 화면으로 표시한다.
2. **수수료율 조회**: 6.8 테이블.

- PC: 테이블. 모바일(< 768px): 카드 목록(모달 내부 포함).
- 새로고침은 열려 있는 모달의 데이터도 다시 조회한다.
- 각 화면에 로딩 / 빈 상태 / 오류(재시도) / 권한 없음 상태를 구현한다.
- 금액은 천 단위 구분 기호와 "원", 비율은 소수 둘째 자리 "%"로 표시한다. 금액·상태·권한 판단은 모두 서버 응답을 따른다.
- 월·사용자 변경 시 이전 요청 응답이 늦게 도착해도 최신 선택의 데이터만 표시한다(race condition 방지).

## 7. 데이터 모델 및 제약

비율은 **만분율 정수(basis point, 0.01% 단위)** 로 저장한다(예: 12.5% → 1250). 금액은 원 단위 정수. 월은 `YYYY-MM` 문자열.

| 테이블 | 주요 컬럼 | 제약 |
|---|---|---|
| `managers` | id, name | |
| `dealer_grades` | id, name | name unique |
| `dealers` | id, name, dealer_type(`EMPLOYEE`/`BUSINESS`), grade_id | FK grade |
| `pharma_companies` | id, name, company_rate_bp, min_payout_amount | rate_bp ≥ 0, min ≥ 0 |
| `products` | id, pharma_id, name, base_rate_bp(nullable) | FK pharma, (pharma_id, name) unique |
| `special_rates` | id, pharma_id, grade_id, rate_bp | (pharma_id, grade_id) unique |
| `events` | id, name, pharma_id, product_id(nullable), start_month, end_month, bonus_rate_bp | start ≤ end, product는 해당 pharma 소속 |
| `prescriptions` | id, dealer_id, product_id, hospital_name, prescription_date, submitted_date, quantity, unit_price, approval_status(`PENDING`/`APPROVED`/`REJECTED`) | quantity > 0, unit_price ≥ 0, submitted_date ≥ prescription_date; index(prescription_date), index(submitted_date), index(dealer_id). 처방월·제출월은 날짜에서 파생 |
| `settlements` | id, month, dealer_id, confirmed_at, confirmed_by_manager_id | FK dealer, **(month, dealer_id) unique** (동시 확정 방지). 딜러 1명의 확정 1건 |
| `settlement_dealer_results` | settlement_id, dealer_id, dealer_type, prescription_total, gross_payout, income_tax, local_tax, net_payout, company_revenue | (settlement_id, dealer_id) unique |
| `settlement_line_results` | settlement_id, prescription_id, dealer_id, pharma_id, product_id, prescription_amount, status, applied_rate_bp(nullable), payout, company_revenue | (settlement_id, prescription_id) unique |

- 스키마는 Alembic migration으로 관리한다. 딜러별 확정 전환(변경 3)은 기존 migration을 수정하지 않고 새 migration으로 추가한다.
- 스냅샷 테이블에는 표시 이름(딜러명, 제약사명, 상품명)도 함께 저장해 마스터 데이터가 바뀌어도 확정 화면이 유지되게 한다.
- DB: SQLite 파일(`backend/` 하위, gitignore). 테스트 DB는 별도(임시 파일 또는 in-memory).

### 7.1 Seeder

- 초기화 스크립트로 DB를 비우고 예시 데이터를 넣는다(재실행 가능).
- 모든 상태(5종), 특별 수수료 우선, 이벤트 적용·미적용, 상품 이벤트와 제약사 이벤트 중복, 소액 기준 미만/동일, 근로소득자·개인사업자, 다른 처방월, 기본율 없는 상품을 재현하는 데이터를 포함한다.
- 처방월 범위: 2026-09 ~ 2026-12. 확정된 정산은 넣지 않는다.

## 8. API 계약

모든 경로는 `/api` 접두사. 요청 헤더 `X-Actor-Type`, `X-Actor-Id` 필수(`GET /api/actors`, `GET /api/health` 제외).

| 메서드 | 경로 | 권한 | 설명 |
|---|---|---|---|
| GET | `/api/health` | 없음 | **서버 동작 확인용**(`{"status":"ok"}`). 처방 상태와 무관. 처방 건 상태는 `/api/settlements/lines` 응답의 `status`에 포함 |
| GET | `/api/actors` | 없음 | 선택 가능한 행위자 목록 `[{type, id, name}]` |
| GET | `/api/settlements?month=YYYY-MM` | M/D | 월 정산 요약 |
| GET | `/api/settlements/lines?month=&dealer_id=&status=&page=&size=` | M/D | 처방 라인 상세 |
| POST | `/api/settlements/{month}/dealers/{dealer_id}/confirm` | M | 딜러별 정산 확정 (기존 `POST /api/settlements/{month}/confirm`은 제거) |
| GET | `/api/rates?month=&pharma_id=&dealer_id=&page=&size=` | M/D | 수수료율 조회 |
| GET | `/api/pharma-companies` | M/D | 제약사 목록 `[{id, name}]` (필터 선택지용, 이름순). 수수료율·소액 기준 등 다른 필드는 포함하지 않음 |

### 8.1 응답 요지

`GET /api/settlements`
```json
{
  "month": "2026-11",
  "confirmable_at": "2026-12-15T00:00:00+09:00",
  "dealer_count": 10,
  "confirmed_count": 3,
  "rows": [
    {
      "dealer_id": 1, "dealer_name": "...", "dealer_type": "BUSINESS", "grade_name": "...",
      "prescription_total": 1000000, "gross_payout": 120000,
      "income_tax": 3600, "local_tax": 360, "net_payout": 116040,
      "company_revenue": 400000,
      "is_final": true, "confirmed_at": "2026-12-15T09:30:00+09:00", "can_confirm": false
    }
  ],
  "totals": { "prescription_total": 0, "gross_payout": 0, "income_tax": 0, "local_tax": 0, "net_payout": 0, "company_revenue": 0 },
  "confirmed_totals": { "prescription_total": 0, "gross_payout": 0, "income_tax": 0, "local_tax": 0, "net_payout": 0, "company_revenue": 0 }
}
```
- 행 `is_final`: 그 딜러가 `M`에 확정됐으면 true(행 값은 스냅샷), 아니면 false(실시간 계산). `confirmed_at`은 확정 시각(KST 오프셋 ISO) 또는 null.
- 행 `can_confirm`(정산담당자 응답에만 존재): 현재 시각 ≥ `confirmable_at` 이고 그 딜러가 미확정이면 true.
- `dealer_count`: `rows` 수. `confirmed_count`: `is_final = true`인 행 수.
- `totals`: 전체 행 합계(확정 + 예상). `confirmed_totals`: `is_final = true`인 행만의 합계(없으면 모두 0). 둘 다 서버가 계산한다.
- 기존 최상위 `is_final`, `confirmed_at`, `can_confirm`은 제거한다.
- 딜러 행위자: `rows`는 본인 1행, `company_revenue` 필드 없음(행·`totals`·`confirmed_totals` 모두), 행 `can_confirm` 필드 없음.
- `prescription_total`은 `APPROVED` 이고 `prescription_month = M` 인 라인의 처방 금액 합.

`GET /api/settlements/lines`
```json
{
  "month": "2026-11", "is_final": false, "page": 1, "size": 50, "total": 123,
  "items": [
    {
      "prescription_id": 10, "dealer_id": 1, "dealer_name": "...",
      "pharma_id": 2, "pharma_name": "...", "product_id": 5, "product_name": "...",
      "hospital_name": "...", "prescription_date": "2026-11-03", "submitted_date": "2026-12-02",
      "prescription_month": "2026-11", "submitted_month": "2026-12",
      "quantity": 10, "unit_price": 1000, "prescription_amount": 10000,
      "applied_rate": "12.50", "payout": 1250, "status": "PAID", "is_final": false
    }
  ]
}
```
- `applied_rate`: 퍼센트 문자열(소수 둘째 자리) 또는 `null`(NO_RATE, NOT_APPROVED, OTHER_MONTH).
- 최상위 `is_final`: `dealer_id`를 지정(딜러 행위자는 본인으로 간주)하면 그 딜러의 `M` 확정 여부, 미지정이면 조회 대상 딜러가 **모두** 확정됐을 때만 true.
- 항목 `is_final`: 그 라인 딜러의 `M` 확정 여부. 확정된 딜러의 라인은 스냅샷 값, 미확정 딜러의 라인은 실시간 계산 값이다.
- 딜러 행위자: `dealer_id` 미지정 시 본인으로 간주, 다른 딜러 id면 403.
- `size` 기본 50, 최대 100. 정렬: 처방월, 딜러, id 오름차순.

`POST /api/settlements/{month}/dealers/{dealer_id}/confirm` → 201 + 갱신된 `M` 월 요약(위 `GET /api/settlements` 정산담당자 응답과 동일 형식, 해당 딜러 행 `is_final: true`).

`GET /api/rates` 항목: `dealer_id, dealer_name, grade_name, pharma_id, pharma_name, product_id, product_name, base_rate, special_rate, event_bonus_rate, applied_rate, company_rate(정산담당자만)`. 비율은 퍼센트 문자열 또는 null. 페이지네이션 동일.

### 8.2 오류 형식과 상태 코드

```json
{ "error": { "code": "FORBIDDEN", "message": "사용자에게 표시 가능한 안전한 문구" } }
```

| 상황 | 상태 | code |
|---|---|---|
| 행위자 헤더 누락·형식 오류·존재하지 않는 행위자 | 401 | `UNAUTHENTICATED` |
| 딜러가 타인 데이터·확정 요청 | 403 | `FORBIDDEN` |
| 확정 요청의 존재하지 않는 dealer_id | 404 | `NOT_FOUND` |
| month 형식 오류, page/size 범위 오류 | 422 | `VALIDATION_ERROR` |
| 확정 가능 시각 이전 | 409 | `CONFIRM_TOO_EARLY` |
| 해당 (월, 딜러)가 이미 확정됨 (동시 요청 포함) | 409 | `ALREADY_CONFIRMED` |
| 존재하지 않는 dealer_id/pharma_id 필터 | 404 | `NOT_FOUND` |
| 기타 서버 오류 | 500 | `INTERNAL_ERROR` (내부 상세 노출 금지) |

## 9. 상태 전이 및 도메인 불변식

- (월, 딜러) 정산 상태: `ESTIMATED` → (확정) → `CONFIRMED`. 역전이 없음. 월 전체 상태는 따로 두지 않는다(진행 현황은 `confirmed_count` / `dealer_count`).
- 불변식:
  1. `PAID`가 아닌 라인의 지급액은 항상 0.
  2. 라인 지급액 = floor(처방 금액 × applied_rate_bp / 10000), 정수 연산으로 계산(부동소수 금지).
  3. 딜러 세전 지급액 = 해당 딜러 `PAID` 라인 지급액 합.
  4. 실지급액 = 세전 − 소득세 − 지방소득세, 근로소득자는 세금 0.
  5. 확정된 (월, 딜러)의 행·라인 조회 결과는 이후 마스터·처방 데이터 변경과 무관하게 동일하다.
  6. 한 (월, 딜러)는 최대 한 번 확정된다(DB unique).
  9. `confirmed_totals`는 `is_final = true`인 행의 합, `totals`는 전체 행의 합이다.
  7. 확정은 확정 가능 시각 이후에만 성공한다.
  8. 딜러 행위자 응답에는 타인 데이터와 `company_revenue`, `company_rate`가 포함되지 않는다.

## 10. 오류·예외·경계 조건

- 처방 금액 0원(단가 0) 라인: 정상 처리, 지급액 0.
- 소액 기준 = 합계: 지급. 합계 = 기준 − 1: 소액 기준.
- 이벤트 시작 월 = M, 종료 월 = M: 적용. M이 범위 밖 1개월: 미적용.
- 특별 수수료 0%: 수수료율 있음으로 보고 `PAID`, 지급액 0.
- 기본율 없음 + 특별 수수료 없음 + 이벤트 있음: `NO_RATE`.
- 미래 월 조회: 허용(예상 정산액). 대상 데이터 없으면 빈 결과(정산담당자 요약은 딜러별 0원 행).
- 12월 처방월 확정 가능 시각은 다음 해 1월 15일.
- 확정 트랜잭션: 한 딜러의 계산과 스냅샷 저장을 하나의 트랜잭션으로 처리, 실패 시 전부 롤백.
- 처방이 하나도 없는 딜러(0원 행)도 확정할 수 있다.
- 일부 딜러만 확정된 월: 확정 딜러는 스냅샷, 나머지는 실시간 계산으로 함께 조회된다.

## 11. 보안 및 개인정보

- 행위자 헤더 방식은 위조 가능(4.1 한계). 인가 검사는 모두 서버에서 수행.
- 오류 응답에 스택트레이스·SQL·내부 경로 노출 금지.
- 로그에 금액 외 개인정보(딜러명 등)는 최소화.
- CORS: 개발용 프론트 origin만 허용(설정값).
- SQL은 ORM 파라미터 바인딩만 사용.
- 프론트에서 `dangerouslySetInnerHTML` 금지. 행위자 선택값은 sessionStorage에 저장(비밀값 아님).

## 12. 비기능 요구사항

- Backend: Python 3.12+ (CI 3.12 기준, 로컬 3.14 호환 확인), FastAPI, Pydantic 2, SQLAlchemy 2.x, Alembic, SQLite. 품질: Ruff(lint+format), mypy, Pytest.
- Frontend: React + TypeScript(strict) + Vite + Tailwind CSS. 품질: ESLint, Prettier, Vitest + React Testing Library.
- CI: GitHub Actions(`.github/workflows/ci.yml`, 현재 저장소에 없음 → 신규)로 `main` 대상 PR과 `main` push마다 Backend(ruff check, ruff format --check, mypy, pytest)와 Frontend(lint, format:check, typecheck, test, build) 실행. PR Merge 전 CI 통과 확인은 Main이 수행
- 로컬 커밋 검사: `pre-commit` 프레임워크(`.pre-commit-config.yaml`)로 커밋 시 **빠른 검사만** 실행 — Backend: ruff check, ruff format --check / Frontend: eslint, prettier --check (변경 파일 대상). 테스트·타입체크·빌드는 CI에서 실행. 훅 설치(`pre-commit install`)는 사용자가 1회 실행.
- 시간대: 모든 확정일 판단은 Asia/Seoul.
- 데이터 규모 가정: 딜러 수십 명, 월 처방 수천 건. 계산은 요청 시 1회 쿼리로 라인을 로드해 메모리에서 계산(N+1 금지).

## 13. 테스트 전략

- **도메인 단위 테스트(최우선)**: 계산 엔진을 DB와 분리된 순수 함수로 두고 6장 규칙·10장 경계를 표 기반 테스트로 고정.
- **API 통합 테스트**: 테스트 DB + 고정 Clock. 권한(401/403), 필터, 페이지네이션, 딜러별 확정 성공·조기·중복·없는 딜러, 딜러 A 확정 후 데이터 변경 시 A 불변·미확정 B 반영, `confirmed_totals`/`totals`.
- **Frontend 테스트**: API mock으로 로딩·빈·오류·권한 없음 상태, 월/사용자 변경, 새로고침, 행별 확정 버튼 활성 조건(서버 행 `can_confirm`)·확인 모달·중복 클릭 방지, 행 클릭 전파 차단, 합계 2줄, 모바일 카드 렌더링.
- E2E(Playwright)는 이번 범위에서 제외.

## 14. 작업 분해

순차 진행. 각 행이 GitHub Issue 1개. (변경 2: 6+7, 9+10 통합 — 7·10번 Issue는 6·9번에 흡수되어 종료. 변경 3: 18·19 추가, 진행 순서 9 → 18 → 19)

| 순서 | 작업 | 담당 Agent | 선행 작업 |
|---|---|---|---|
| 1 | Backend 프로젝트 골격: FastAPI 앱, 설정, SQLAlchemy·Alembic 설정, `/api/health`, 오류 응답 형식, Ruff·mypy·Pytest 설정, CI(Backend job), pre-commit(Backend 훅) | Backend | 없음 |
| 2 | Frontend 프로젝트 골격: Vite·React·TS strict, Tailwind, ESLint·Prettier, Vitest·RTL, API 클라이언트 기반, CI(Frontend job), pre-commit(Frontend 훅 추가) | Frontend | 1 |
| 3 | 데이터 모델·migration·Seeder (7장) | Backend | 2 |
| 4 | 정산 계산 엔진(순수 도메인 로직: 6.1~6.6) + 단위 테스트 | Backend | 3 |
| 5 | 행위자 식별·인가 의존성, `GET /api/actors`, `GET /api/settlements`, `GET /api/settlements/lines` | Backend | 4 |
| 6 | 정산 확정 API + 스냅샷 + 확정 후 조회 전환, Clock 주입 (6.7) + 수수료율 조회 API `GET /api/rates` + 제약사 목록 API `GET /api/pharma-companies` (6.8) | Backend | 5 |
| 8 | 공통 레이아웃(사용자 선택·월 선택·새로고침·탭) + 정산 요약 화면 + 확정 버튼 | Frontend | 6 |
| 9 | 딜러별 처방 상세 모달 (요약 테이블 행 클릭) + 수수료율 조회 화면 | Frontend | 8 |
| 18 | 딜러별 정산 확정 API·스냅샷: 새 migration `(month, dealer_id)` unique, `POST /api/settlements/{month}/dealers/{dealer_id}/confirm`, 요약·lines 응답 변경 (6.7, 7, 8) | Backend | 9 (진행 순서) |
| 19 | 딜러별 확정 UI: 행별 [확정] 버튼·확인 모달, 행별 배지, 진행 배지, 합계 2줄 (6.9) | Frontend | 18, 9 |

## 15. Acceptance Criteria

- [ ] AC1. 선택 월 M에 대해 6.1의 상태가 우선순위대로 정확히 하나 부여된다.
- [ ] AC2. 특별 수수료가 있으면 상품 기본율 대신 적용되고, 둘 다 없으면 `NO_RATE`·0원이다.
- [ ] AC3. 이벤트 기간(월, 양 끝 포함) 안의 처방월에만 최대 추가율 1개가 %p로 더해진다.
- [ ] AC4. 라인 지급액은 라인별 1원 미만 버림, 딜러 세전 지급액은 그 합이다.
- [ ] AC5. 딜러·제약사 승인 처방 금액 합계가 소액 기준 미만이면 해당 라인은 `BELOW_MINIMUM`·0원, 같으면 지급된다.
- [ ] AC6. 개인사업자는 소득세 floor(3%), 지방소득세 floor(소득세 10%)가 공제되고, 근로소득자는 공제가 없다.
- [ ] AC7. 딜러별 확정: 확정 가능 시각(다음 달 15일 00:00 KST) 전 확정은 409, 이후 정산담당자의 딜러 확정은 201, 같은 (월, 딜러) 재확정은 409, 없는 딜러는 404, 딜러 행위자 요청은 403.
- [ ] AC8. 딜러 A 확정 후 처방·수수료율을 바꿔도 A의 행·라인은 변하지 않고 `is_final = true`이며, 미확정 딜러 B의 결과는 변경을 반영하고 `is_final = false`이다.
- [ ] AC9. 딜러 행위자는 본인 데이터만 받고, 타인 요청은 403, `company_revenue`·`company_rate`가 응답에 없다. 헤더 없음·잘못된 행위자는 401.
- [ ] AC10. 화면에서 사용자·월 선택, 새로고침, 2개 탭(정산 요약·수수료율)과 딜러 행 클릭 시 처방 상세 모달, 로딩·빈·오류·권한 없음 상태가 동작하고 PC 테이블/모바일 카드로 반응형 표시된다.
- [ ] AC13. 월별 조회는 처방월 기준이며, 제출월이 M이고 처방월이 다른 건은 "다른 처방월"·0원으로 표시되고 계산에서 제외된다.
- [ ] AC11. 정산담당자 화면의 행별 [확정] 버튼은 서버 행 `can_confirm`이 true일 때만 활성이고, 확인 모달(딜러 금액 표시)을 거치며, 요청 중 중복 제출되지 않는다. 딜러 화면에는 [확정] 버튼이 없다.
- [ ] AC14. 요약에 행별 예상/최종 배지, 확정 진행 "확정 N / 전체 M명", 합계 2줄(확정 합계·전체 합계)이 서버 값 그대로 표시된다.
- [ ] AC12. CI에서 Backend·Frontend 품질 검사와 테스트가 모두 통과한다.

## 16. 미해결 사항 및 가정

- 가정: 비율 정밀도는 0.01%(만분율 정수)로 충분하다.
- 가정: 이벤트는 제약사 필수 + 상품 선택, 중복 시 최대값 1개만 적용 (Q3 추천안).
- 가정: 정산담당자 계정은 Seeder의 1명이다.
- 결정: 딜러 D의 `M` 정산 확정 이후 제출(또는 승인)된 D의 처방월 `M` 건은 어느 정산에도 지급되지 않는다(변경 3 이후 딜러 단위로 적용. 늦게 제출된 건은 제출월 화면에 "다른 처방월"로 표시되고, 확정 전 제출됐으나 확정 후 승인된 건은 `M` 확정 결과에 "승인 아님"으로 남는다). 이월 지급·확정 취소는 이번 범위에서 제외.
- 결정: 스펙 파일은 사용자가 `main`에 직접 커밋·푸시한다(변경 3은 사용자 지시로 Main이 `main`에 직접 커밋·푸시). 템플릿 파일은 커밋 대상이 아니다.
- 결정: 브랜치는 `gh issue develop <번호>`가 만드는 GitHub 기본 이슈 브랜치명을 사용한다. 이슈 제목은 한·영 혼용, 본문은 한국어.

## 17. 승인 이력

- 사용자 승인: 승인 (2026-12-12)
- 이후 변경은 변경 제안·영향도를 사용자에게 먼저 확인한 뒤 반영한다.
- 변경 1 (2026-12-12, 사용자 승인): 수수료율 화면 제약사 필터 선택지를 위해 `GET /api/pharma-companies` 추가(6.8, 8장, 14장 7번). 영향: Issue 7 범위 소폭 증가, 다른 Issue 영향 없음.
- 변경 2 (2026-12-12, 사용자 요청): 진행 비용 절감을 위해 작업 분해 통합 — Issue 7을 6에, Issue 10을 9에 흡수(14장). 기능·API·AC 변경 없음. Issue 7·10은 종료.
- 변경 3 (2026-12-12, 사용자 승인): 정산 확정 단위를 월 전체 → (월, 딜러)로 변경. 행별 [확정] 버튼 + 확정 확인 모달, 행별 예상/최종 배지, "확정 N / 전체 M명", 합계 2줄(`confirmed_totals`/`totals`), `lines` 최상위 `is_final` 의미 재정의 + 항목 `is_final` 추가, 확정 API 경로 변경, 새 migration. 영향: 2·3·5·6.7·6.9·7·8·9·10·13·14·15(AC7·AC8·AC11 수정, AC14 추가)·16절. Merge된 #6(Backend)·#8(Frontend)의 확정 관련 코드·테스트는 Issue 18·19에서 새 계약으로 갱신. Issue 9의 계약(`lines` 최상위 `is_final`)은 dealer_id 지정 시 의미가 같아 영향 없음.

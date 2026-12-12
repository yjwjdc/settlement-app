"""Development seed data (spec 7.1).

Usage (from ``backend/``)::

    python -m app.seed

The command upgrades the database at ``DATABASE_URL`` to Alembic head, deletes every row
of every domain table and inserts the data below in one transaction. All ids are fixed,
so every run produces exactly the same rows. No settlement is confirmed.

Master data
-----------
- Grades: 1 골드, 2 실버
- Dealers: 1 김근로(EMPLOYEE, 골드), 2 이근로(EMPLOYEE, 실버), 3 박사업(BUSINESS, 골드),
  4 최사업(BUSINESS, 실버), 5 정신입(EMPLOYEE, 실버, 처방 없음 -> 0원 행)
- Pharma (company rate / minimum payout):
  1 한빛제약 40% / 100,000원, 2 누리제약 35% / 없음(0), 3 다온제약 30% / 50,000원
- Products (base rate): 1 한빛정 12%, 2 한빛캡슐 10%, 3 한빛시럽 없음,
  4 누리정 15%, 5 누리연고 없음, 6 누리주사 8%, 7 다온정 11%, 8 다온패치 9%
- Special rates: (한빛제약, 골드) 18%, (다온제약, 실버) 13%
- Events: 1 누리제약 전 상품 +2%p (2026-10~11), 2 누리정 +5%p (2026-11~12),
  3 한빛정 +3%p (2026-12), 4 다온제약 전 상품 +1%p (2026-09)

The scenario each prescription reproduces is noted next to it (status as computed for
its own prescription month unless stated otherwise). See also ``backend/README.md``.
"""

from datetime import date

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import BACKEND_DIR, Settings
from app.db import Base, create_db_engine, create_session_factory
from app.models import (
    ApprovalStatus,
    Dealer,
    DealerGrade,
    DealerType,
    Event,
    Manager,
    PharmaCompany,
    Prescription,
    Product,
    SpecialRate,
)

APPROVED = ApprovalStatus.APPROVED
PENDING = ApprovalStatus.PENDING
REJECTED = ApprovalStatus.REJECTED


def _managers() -> list[Manager]:
    return [Manager(id=1, name="정산담당자")]


def _grades() -> list[DealerGrade]:
    return [DealerGrade(id=1, name="골드"), DealerGrade(id=2, name="실버")]


def _dealers() -> list[Dealer]:
    return [
        Dealer(id=1, name="김근로", dealer_type=DealerType.EMPLOYEE, grade_id=1),
        Dealer(id=2, name="이근로", dealer_type=DealerType.EMPLOYEE, grade_id=2),
        Dealer(id=3, name="박사업", dealer_type=DealerType.BUSINESS, grade_id=1),
        Dealer(id=4, name="최사업", dealer_type=DealerType.BUSINESS, grade_id=2),
        # No prescriptions at all: appears as a zero row in the manager summary (6.5).
        Dealer(id=5, name="정신입", dealer_type=DealerType.EMPLOYEE, grade_id=2),
    ]


def _pharma_companies() -> list[PharmaCompany]:
    return [
        PharmaCompany(id=1, name="한빛제약", company_rate_bp=4000, min_payout_amount=100_000),
        PharmaCompany(id=2, name="누리제약", company_rate_bp=3500, min_payout_amount=0),
        PharmaCompany(id=3, name="다온제약", company_rate_bp=3000, min_payout_amount=50_000),
    ]


def _products() -> list[Product]:
    return [
        Product(id=1, pharma_id=1, name="한빛정 10mg", base_rate_bp=1200),
        Product(id=2, pharma_id=1, name="한빛캡슐 20mg", base_rate_bp=1000),
        # No base rate: paid only through the (한빛제약, 골드) special rate.
        Product(id=3, pharma_id=1, name="한빛시럽", base_rate_bp=None),
        Product(id=4, pharma_id=2, name="누리정", base_rate_bp=1500),
        # No base rate and 누리제약 has no special rate: always NO_RATE.
        Product(id=5, pharma_id=2, name="누리연고", base_rate_bp=None),
        Product(id=6, pharma_id=2, name="누리주사", base_rate_bp=800),
        Product(id=7, pharma_id=3, name="다온정", base_rate_bp=1100),
        Product(id=8, pharma_id=3, name="다온패치", base_rate_bp=900),
    ]


def _special_rates() -> list[SpecialRate]:
    return [
        # Overrides base rates of 한빛정/한빛캡슐 for 골드 dealers; gives 한빛시럽 a rate.
        SpecialRate(id=1, pharma_id=1, grade_id=1, rate_bp=1800),
        # Overrides 다온정 11% / 다온패치 9% for 실버 dealers.
        SpecialRate(id=2, pharma_id=3, grade_id=2, rate_bp=1300),
    ]


def _events() -> list[Event]:
    return [
        Event(
            id=1,
            name="누리제약 가을 프로모션",
            pharma_id=2,
            product_id=None,
            start_month="2026-10",
            end_month="2026-11",
            bonus_rate_bp=200,
        ),
        # Overlaps event 1 for 누리정 in 2026-11: only the larger (+5%p) applies.
        Event(
            id=2,
            name="누리정 집중 프로모션",
            pharma_id=2,
            product_id=4,
            start_month="2026-11",
            end_month="2026-12",
            bonus_rate_bp=500,
        ),
        # Only 2026-12: 한빛정 lines in 09~11 are outside the period (not applied).
        Event(
            id=3,
            name="한빛정 연말 프로모션",
            pharma_id=1,
            product_id=1,
            start_month="2026-12",
            end_month="2026-12",
            bonus_rate_bp=300,
        ),
        Event(
            id=4,
            name="다온제약 9월 프로모션",
            pharma_id=3,
            product_id=None,
            start_month="2026-09",
            end_month="2026-09",
            bonus_rate_bp=100,
        ),
    ]


# (id, dealer_id, product_id, hospital, prescription_date, submitted_date, qty, price, status)
_PrescriptionRow = tuple[int, int, int, str, date, date, int, int, ApprovalStatus]

_PRESCRIPTIONS: tuple[_PrescriptionRow, ...] = (
    # ---- 2026-09 ----
    # 김근로 x 한빛제약 total 100,000 == minimum -> PAID (equal to minimum is paid).
    # Special 18% overrides base 12%; 한빛정 event (12월) is outside the period.
    (1, 1, 1, "서울내과", date(2026, 9, 3), date(2026, 9, 5), 100, 1000, APPROVED),
    # 박사업(BUSINESS): 다온정 base 11% + 다온제약 9월 event 1%p = 12%.
    (2, 3, 7, "부산정형외과", date(2026, 9, 10), date(2026, 9, 12), 50, 2000, APPROVED),
    # 누리정 base 15%, no 누리 event in 09 (events start 10/11) -> event not applied.
    (3, 2, 4, "대구소아과", date(2026, 9, 15), date(2026, 9, 16), 20, 3000, APPROVED),
    # 최사업 x 다온제약 total 30,000 < 50,000 -> BELOW_MINIMUM.
    (4, 4, 8, "광주피부과", date(2026, 9, 20), date(2026, 9, 22), 10, 3000, APPROVED),
    # PENDING -> NOT_APPROVED.
    (5, 4, 2, "광주피부과", date(2026, 9, 21), date(2026, 9, 23), 5, 1000, PENDING),
    # ---- 2026-10 ----
    # 누리정 base 15% + 누리제약 event 2%p = 17% (event applied).
    (6, 1, 4, "서울내과", date(2026, 10, 2), date(2026, 10, 4), 30, 2000, APPROVED),
    # 누리연고: no base, no special -> NO_RATE; event 1 is in period but not applied.
    (7, 2, 5, "대구소아과", date(2026, 10, 8), date(2026, 10, 9), 10, 5000, APPROVED),
    # 박사업 x 한빛제약 in 10: 80,000 + 15,000 + late line 12 (20,000) = 115,000 -> PAID.
    # Without the late line the bundle would be below the 100,000 minimum.
    (8, 3, 1, "부산정형외과", date(2026, 10, 12), date(2026, 10, 14), 40, 2000, APPROVED),
    # 한빛시럽 (no base) paid with the 골드 special rate 18%.
    (9, 3, 3, "부산정형외과", date(2026, 10, 13), date(2026, 10, 14), 10, 1500, APPROVED),
    # 누리주사 base 8% + event 2%p = 10%.
    (10, 4, 6, "인천의원", date(2026, 10, 15), date(2026, 10, 16), 50, 1000, APPROVED),
    # REJECTED -> NOT_APPROVED.
    (11, 1, 7, "서울내과", date(2026, 10, 20), date(2026, 10, 21), 10, 2000, REJECTED),
    # Late submission: prescribed 2026-10, submitted 2026-11.
    # Viewing 2026-11 -> OTHER_MONTH (payout 0); calculated in 2026-10.
    (12, 3, 2, "부산정형외과", date(2026, 10, 28), date(2026, 11, 5), 10, 2000, APPROVED),
    # ---- 2026-11 ----
    # 김근로 x 한빛제약 total 120,000 >= minimum.
    # 한빛정: special 18% overrides base 12% (special rate priority).
    (13, 1, 1, "서울내과", date(2026, 11, 3), date(2026, 11, 4), 50, 2000, APPROVED),
    # 한빛시럽 (no base rate) paid with special 18%.
    (14, 1, 3, "서울내과", date(2026, 11, 3), date(2026, 11, 4), 20, 1000, APPROVED),
    # 누리정 in 11: pharma event +2%p and product event +5%p overlap -> max one (5%p) = 20%.
    (15, 1, 4, "강남이비인후과", date(2026, 11, 10), date(2026, 11, 11), 10, 5000, APPROVED),
    # 이근로(실버) x 한빛제약: 90,000 + NO_RATE line 10,000 = 100,000 == minimum.
    # NO_RATE amounts count toward the minimum -> line 16 PAID at base 12%.
    (16, 2, 1, "대구소아과", date(2026, 11, 5), date(2026, 11, 6), 45, 2000, APPROVED),
    # 한빛시럽 for 실버: no base, no (한빛제약, 실버) special -> NO_RATE.
    (17, 2, 3, "대구소아과", date(2026, 11, 5), date(2026, 11, 6), 10, 1000, APPROVED),
    # PENDING -> NOT_APPROVED.
    (18, 2, 6, "대구소아과", date(2026, 11, 12), date(2026, 11, 13), 8, 2500, PENDING),
    # 박사업 x 다온제약 total 45,000 < 50,000 -> BELOW_MINIMUM.
    (19, 3, 7, "부산정형외과", date(2026, 11, 7), date(2026, 11, 9), 30, 1500, APPROVED),
    # 박사업(BUSINESS) 한빛캡슐 special 18% -> withholding applies to this dealer.
    (20, 3, 2, "해운대병원", date(2026, 11, 14), date(2026, 11, 15), 60, 2000, APPROVED),
    # 최사업(실버) 다온정: special 13% overrides base 11%.
    (21, 4, 7, "인천의원", date(2026, 11, 18), date(2026, 11, 19), 40, 2000, APPROVED),
    # REJECTED -> NOT_APPROVED.
    (22, 4, 5, "인천의원", date(2026, 11, 18), date(2026, 11, 20), 3, 4000, REJECTED),
    # 7 x 1,333 = 9,331 at 10% = 933.1 -> floor 933 (per-line flooring).
    (23, 4, 6, "인천의원", date(2026, 11, 21), date(2026, 11, 22), 7, 1333, APPROVED),
    # Late submission: prescribed 2026-11, submitted 2026-12 -> OTHER_MONTH in 2026-12.
    (24, 1, 6, "강남이비인후과", date(2026, 11, 25), date(2026, 12, 3), 20, 1000, APPROVED),
    # ---- 2026-12 ----
    # 김근로 x 한빛제약 total 110,000: 한빛정 special 18% + 한빛정 event 3%p = 21%.
    (25, 1, 1, "서울내과", date(2026, 12, 1), date(2026, 12, 2), 30, 2000, APPROVED),
    (26, 1, 2, "서울내과", date(2026, 12, 1), date(2026, 12, 2), 25, 2000, APPROVED),
    # 누리정 product event only (pharma event ended in 11): 15% + 5%p = 20%.
    (27, 2, 4, "대구소아과", date(2026, 12, 3), date(2026, 12, 4), 20, 2500, APPROVED),
    # 박사업 x 다온제약 total 50,000 == minimum -> PAID at base 9% (9월 event not applied).
    (28, 3, 8, "해운대병원", date(2026, 12, 4), date(2026, 12, 7), 25, 2000, APPROVED),
    # 최사업 x 한빛제약 total 25,000 < 100,000: 한빛정 -> BELOW_MINIMUM,
    # 한빛시럽 (실버, no rate) -> NO_RATE (NO_RATE takes precedence over BELOW_MINIMUM).
    (29, 4, 1, "인천의원", date(2026, 12, 5), date(2026, 12, 7), 10, 2000, APPROVED),
    (30, 4, 3, "인천의원", date(2026, 12, 5), date(2026, 12, 7), 5, 1000, APPROVED),
    # PENDING -> NOT_APPROVED.
    (31, 2, 6, "대구소아과", date(2026, 12, 8), date(2026, 12, 9), 4, 2500, PENDING),
    # 박사업(BUSINESS) 누리정 15% + 5%p.
    (32, 3, 4, "해운대병원", date(2026, 12, 9), date(2026, 12, 10), 15, 3000, APPROVED),
)


def _prescriptions() -> list[Prescription]:
    return [
        Prescription(
            id=row_id,
            dealer_id=dealer_id,
            product_id=product_id,
            hospital_name=hospital,
            prescription_date=prescribed,
            submitted_date=submitted,
            quantity=quantity,
            unit_price=unit_price,
            approval_status=status,
        )
        for (
            row_id,
            dealer_id,
            product_id,
            hospital,
            prescribed,
            submitted,
            quantity,
            unit_price,
            status,
        ) in _PRESCRIPTIONS
    ]


def reset_and_seed(engine: Engine) -> None:
    """Delete all domain rows and insert the seed data in a single transaction.

    The schema must already be at Alembic head (``upgrade_to_head`` / ``main`` do this).
    """
    with create_session_factory(engine)() as session, session.begin():
        _clear(session)
        # Insert parents before children; flush per level so FK checks see parents.
        for rows in (
            _managers() + _grades() + _pharma_companies(),
            _dealers() + _products() + _special_rates(),
            _events() + _prescriptions(),
        ):
            session.add_all(rows)
            session.flush()


def _clear(session: Session) -> None:
    # Children first, so foreign keys are never violated.
    for table in reversed(Base.metadata.sorted_tables):
        session.execute(table.delete())


def upgrade_to_head(database_url: str) -> None:
    """Apply all Alembic migrations to ``database_url`` (no-op when already at head)."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")


def main() -> None:
    database_url = Settings.from_env().database_url
    upgrade_to_head(database_url)
    engine = create_db_engine(database_url)
    try:
        reset_and_seed(engine)
        with create_session_factory(engine)() as session:
            counts = {
                table.name: session.scalar(select(func.count()).select_from(table)) or 0
                for table in Base.metadata.sorted_tables
            }
    finally:
        engine.dispose()
    # Row counts only; the database URL is not printed.
    print("Seed complete: " + ", ".join(f"{name}={count}" for name, count in counts.items()))


if __name__ == "__main__":
    main()

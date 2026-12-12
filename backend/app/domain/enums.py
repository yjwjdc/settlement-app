"""Domain enumerations shared by the engine and the persistence layer (spec 6.1, 7)."""

from enum import StrEnum


class DealerType(StrEnum):
    EMPLOYEE = "EMPLOYEE"  # 근로소득자: 원천징수 없음
    BUSINESS = "BUSINESS"  # 개인사업자: 3% + 지방소득세


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class LineStatus(StrEnum):
    """Settlement line status (spec 6.1), in priority order."""

    NOT_APPROVED = "NOT_APPROVED"
    OTHER_MONTH = "OTHER_MONTH"
    NO_RATE = "NO_RATE"
    BELOW_MINIMUM = "BELOW_MINIMUM"
    PAID = "PAID"

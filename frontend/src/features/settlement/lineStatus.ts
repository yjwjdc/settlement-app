import type { LineStatus } from '../../api/settlement';

/** Display names of the server line status codes (spec 6.1). Mapping only; no decisions. */
export const LINE_STATUS_LABELS: Record<LineStatus, string> = {
  NOT_APPROVED: '승인 아님',
  OTHER_MONTH: '다른 처방월',
  NO_RATE: '수수료율 없음',
  BELOW_MINIMUM: '소액 기준',
  PAID: '지급',
};

/** Unknown codes (a newer server) are shown as-is rather than hidden. */
export function lineStatusLabel(status: string): string {
  return Object.hasOwn(LINE_STATUS_LABELS, status)
    ? LINE_STATUS_LABELS[status as LineStatus]
    : status;
}

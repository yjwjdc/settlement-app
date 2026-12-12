/** A clock returning the current instant. Injected so tests can pin the time. */
export type Clock = () => Date;

export const systemClock: Clock = () => new Date();

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;

/** The month before the current KST month, as `YYYY-MM` (spec 6.9 default month). */
export function previousMonthKst(now: Date): string {
  const kst = new Date(now.getTime() + KST_OFFSET_MS);
  const year = kst.getUTCFullYear();
  const monthIndex = kst.getUTCMonth(); // 0-based current month == 1-based previous month
  const [prevYear, prevMonth] = monthIndex === 0 ? [year - 1, 12] : [year, monthIndex];
  return `${prevYear}-${String(prevMonth).padStart(2, '0')}`;
}

const MONTH_PATTERN = /^\d{4}-(0[1-9]|1[0-2])$/;

export function isValidMonth(value: string): boolean {
  return MONTH_PATTERN.test(value);
}

const wonFormatter = new Intl.NumberFormat('ko-KR');

/** Server-provided integer amount with thousands separators and "원". No calculation here. */
export function formatWon(value: number): string {
  return `${wonFormatter.format(value)}원`;
}

const kstFormatter = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

/** ISO datetime -> `YYYY-MM-DD HH:mm` in KST. Unparseable input is returned unchanged. */
export function formatDateTimeKst(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const parts = Object.fromEntries(kstFormatter.formatToParts(date).map((p) => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

const countFormatter = new Intl.NumberFormat('ko-KR');

/** Server-provided count (e.g. quantity) with thousands separators. */
export function formatCount(value: number): string {
  return countFormatter.format(value);
}

/** Server percent string (already two decimals, e.g. `"12.50"`) + "%"; `null` -> "-". */
export function formatRate(rate: string | null): string {
  return rate === null ? '-' : `${rate}%`;
}

import { describe, expect, it } from 'vitest';

import { previousMonthKst } from './month';

describe('previousMonthKst', () => {
  it.each([
    ['2026-12-12T03:00:00Z', '2026-11'],
    // 2026-12-01 00:00 KST is still 2026-11-30 in UTC: KST decides the month.
    ['2026-11-30T15:00:00Z', '2026-11'],
    ['2026-11-30T14:59:59Z', '2026-10'],
    // January in KST -> December of the previous year.
    ['2025-12-31T15:30:00Z', '2025-12'],
    ['2027-01-15T00:00:00Z', '2026-12'],
  ])('at %s returns %s', (iso, expected) => {
    expect(previousMonthKst(new Date(iso))).toBe(expected);
  });
});

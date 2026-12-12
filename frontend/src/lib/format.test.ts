import { describe, expect, it } from 'vitest';

import { formatDateTimeKst, formatWon } from './format';

describe('formatWon', () => {
  it.each([
    [0, '0원'],
    [999, '999원'],
    [1000, '1,000원'],
    [1234567, '1,234,567원'],
  ])('formats %d as %s', (value, expected) => {
    expect(formatWon(value)).toBe(expected);
  });
});

describe('formatDateTimeKst', () => {
  it('renders an ISO datetime in KST as YYYY-MM-DD HH:mm', () => {
    expect(formatDateTimeKst('2026-12-15T00:00:00+09:00')).toBe('2026-12-15 00:00');
    expect(formatDateTimeKst('2026-12-15T01:30:00Z')).toBe('2026-12-15 10:30');
  });

  it('returns the raw value when it cannot be parsed', () => {
    expect(formatDateTimeKst('not-a-date')).toBe('not-a-date');
  });
});

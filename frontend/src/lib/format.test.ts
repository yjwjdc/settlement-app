import { describe, expect, it } from 'vitest';

import { formatCount, formatDateTimeKst, formatRate, formatWon } from './format';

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

describe('formatRate', () => {
  it('appends % to the server percent string without recomputing it', () => {
    expect(formatRate('12.50')).toBe('12.50%');
    expect(formatRate('0.00')).toBe('0.00%');
  });

  it('shows "-" for null', () => {
    expect(formatRate(null)).toBe('-');
  });
});

describe('formatCount', () => {
  it('adds thousands separators without a unit', () => {
    expect(formatCount(0)).toBe('0');
    expect(formatCount(1200)).toBe('1,200');
  });
});

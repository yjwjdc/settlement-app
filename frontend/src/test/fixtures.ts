import type {
  ActorOption,
  DealerSettlementSummary,
  ManagerSettlementSummary,
} from '../api/settlement';

export const ACTORS: ActorOption[] = [
  { type: 'MANAGER', id: 1, name: '박정산' },
  { type: 'DEALER', id: 1, name: '김딜러' },
  { type: 'DEALER', id: 2, name: '이딜러' },
];

export function managerSummary(
  overrides: Partial<ManagerSettlementSummary> = {},
): ManagerSettlementSummary {
  return {
    month: '2026-11',
    is_final: false,
    confirmable_at: '2026-12-15T00:00:00+09:00',
    confirmed_at: null,
    can_confirm: false,
    rows: [
      {
        dealer_id: 1,
        dealer_name: '김딜러',
        dealer_type: 'BUSINESS',
        grade_name: '골드',
        prescription_total: 1000000,
        gross_payout: 120000,
        income_tax: 3600,
        local_tax: 360,
        net_payout: 116040,
        company_revenue: 400000,
      },
      {
        dealer_id: 2,
        dealer_name: '이딜러',
        dealer_type: 'EMPLOYEE',
        grade_name: '실버',
        prescription_total: 500000,
        gross_payout: 50000,
        income_tax: 0,
        local_tax: 0,
        net_payout: 50000,
        company_revenue: 150000,
      },
    ],
    // Deliberately not the sum of the rows: the screen must show the server totals as-is.
    totals: {
      prescription_total: 9876543,
      gross_payout: 7654321,
      income_tax: 54321,
      local_tax: 4321,
      net_payout: 7595679,
      company_revenue: 3333333,
    },
    ...overrides,
  };
}

export function dealerSummary(
  overrides: Partial<DealerSettlementSummary> = {},
): DealerSettlementSummary {
  return {
    month: '2026-11',
    is_final: false,
    confirmable_at: '2026-12-15T00:00:00+09:00',
    confirmed_at: null,
    can_confirm: false,
    rows: [
      {
        dealer_id: 1,
        dealer_name: '김딜러',
        dealer_type: 'BUSINESS',
        grade_name: '골드',
        prescription_total: 1000000,
        gross_payout: 120000,
        income_tax: 3600,
        local_tax: 360,
        net_payout: 116040,
      },
    ],
    totals: {
      prescription_total: 1000000,
      gross_payout: 120000,
      income_tax: 3600,
      local_tax: 360,
      net_payout: 116040,
    },
    ...overrides,
  };
}

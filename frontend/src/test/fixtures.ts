import type {
  DealerRatesPage,
  ManagerRateItem,
  ManagerRatesPage,
  PharmaCompany,
} from '../api/rates';
import type {
  ActorOption,
  DealerSettlementRow,
  DealerSettlementSummary,
  ManagerSettlementRow,
  ManagerSettlementSummary,
  SettlementLineItem,
  SettlementLinesPage,
} from '../api/settlement';

export const ACTORS: ActorOption[] = [
  { type: 'MANAGER', id: 1, name: '박정산' },
  { type: 'DEALER', id: 1, name: '김딜러' },
  { type: 'DEALER', id: 2, name: '이딜러' },
];

/** Manager-actor row (spec 8.1): has `company_revenue` and `can_confirm`. */
export function managerRow(overrides: Partial<ManagerSettlementRow> = {}): ManagerSettlementRow {
  return {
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
    is_final: false,
    confirmed_at: null,
    can_confirm: false,
    ...overrides,
  };
}

/** Dealer-actor row (spec 8.1): no `company_revenue`, no `can_confirm`. */
export function dealerRow(overrides: Partial<DealerSettlementRow> = {}): DealerSettlementRow {
  return {
    dealer_id: 1,
    dealer_name: '김딜러',
    dealer_type: 'BUSINESS',
    grade_name: '골드',
    prescription_total: 1000000,
    gross_payout: 120000,
    income_tax: 3600,
    local_tax: 360,
    net_payout: 116040,
    is_final: false,
    confirmed_at: null,
    ...overrides,
  };
}

export function managerSummary(
  overrides: Partial<ManagerSettlementSummary> = {},
): ManagerSettlementSummary {
  return {
    month: '2026-11',
    confirmable_at: '2026-12-15T00:00:00+09:00',
    // Server counts, deliberately not derived from the rows below.
    dealer_count: 2,
    confirmed_count: 0,
    rows: [
      managerRow(),
      managerRow({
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
      }),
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
    confirmed_totals: {
      prescription_total: 0,
      gross_payout: 0,
      income_tax: 0,
      local_tax: 0,
      net_payout: 0,
      company_revenue: 0,
    },
    ...overrides,
  };
}

export function dealerSummary(
  overrides: Partial<DealerSettlementSummary> = {},
): DealerSettlementSummary {
  return {
    month: '2026-11',
    confirmable_at: '2026-12-15T00:00:00+09:00',
    dealer_count: 1,
    confirmed_count: 0,
    rows: [dealerRow()],
    totals: {
      prescription_total: 1000000,
      gross_payout: 120000,
      income_tax: 3600,
      local_tax: 360,
      net_payout: 116040,
    },
    confirmed_totals: {
      prescription_total: 0,
      gross_payout: 0,
      income_tax: 0,
      local_tax: 0,
      net_payout: 0,
    },
    ...overrides,
  };
}

export function settlementLine(overrides: Partial<SettlementLineItem> = {}): SettlementLineItem {
  return {
    prescription_id: 10,
    dealer_id: 1,
    dealer_name: '김딜러',
    pharma_id: 2,
    pharma_name: '한빛제약',
    product_id: 5,
    product_name: '한빛정',
    hospital_name: '서울병원',
    prescription_date: '2026-11-03',
    submitted_date: '2026-11-05',
    prescription_month: '2026-11',
    submitted_month: '2026-11',
    quantity: 1200,
    unit_price: 1000,
    prescription_amount: 1200000,
    applied_rate: '12.50',
    payout: 150000,
    status: 'PAID',
    is_final: false,
    ...overrides,
  };
}

export function linesPage(overrides: Partial<SettlementLinesPage> = {}): SettlementLinesPage {
  return {
    month: '2026-11',
    is_final: false,
    page: 1,
    size: 50,
    total: 1,
    items: [settlementLine()],
    ...overrides,
  };
}

/** One line of every status, including an OTHER_MONTH line shown as 0 won. */
export const LINES_ALL_STATUSES: SettlementLineItem[] = [
  settlementLine({ prescription_id: 11, status: 'NOT_APPROVED', applied_rate: null, payout: 0 }),
  settlementLine({
    prescription_id: 12,
    status: 'OTHER_MONTH',
    prescription_date: '2026-10-28',
    prescription_month: '2026-10',
    submitted_date: '2026-11-02',
    applied_rate: null,
    payout: 0,
    hospital_name: '부산병원',
  }),
  settlementLine({ prescription_id: 13, status: 'NO_RATE', applied_rate: null, payout: 0 }),
  settlementLine({ prescription_id: 14, status: 'BELOW_MINIMUM', applied_rate: '9.00', payout: 0 }),
  settlementLine({ prescription_id: 15, status: 'PAID', applied_rate: '12.50', payout: 150000 }),
];

export const PHARMAS: PharmaCompany[] = [
  { id: 2, name: '다온제약' },
  { id: 1, name: '한빛제약' },
];

export function managerRate(overrides: Partial<ManagerRateItem> = {}): ManagerRateItem {
  return {
    dealer_id: 1,
    dealer_name: '김딜러',
    grade_name: '골드',
    pharma_id: 1,
    pharma_name: '한빛제약',
    product_id: 5,
    product_name: '한빛정',
    base_rate: '10.00',
    special_rate: '18.00',
    event_bonus_rate: '1.50',
    // Deliberately not base/special + bonus: the screen must show the server value as-is.
    applied_rate: '33.33',
    company_rate: '40.00',
    ...overrides,
  };
}

export function managerRatesPage(overrides: Partial<ManagerRatesPage> = {}): ManagerRatesPage {
  return {
    month: '2026-11',
    page: 1,
    size: 50,
    total: 2,
    items: [
      managerRate(),
      managerRate({
        dealer_id: 2,
        dealer_name: '이딜러',
        grade_name: '실버',
        product_id: 6,
        product_name: '한빛시럽',
        base_rate: null,
        special_rate: null,
        event_bonus_rate: null,
        applied_rate: null,
      }),
    ],
    ...overrides,
  };
}

export function dealerRatesPage(overrides: Partial<DealerRatesPage> = {}): DealerRatesPage {
  const { company_rate: _omit, ...item } = managerRate();
  void _omit;
  return { month: '2026-11', page: 1, size: 50, total: 1, items: [item], ...overrides };
}

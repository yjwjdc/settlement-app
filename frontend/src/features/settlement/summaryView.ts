import {
  isManagerSummary,
  type DealerSettlementRow,
  type DealerSettlementTotals,
  type DealerType,
  type SettlementSummary,
} from '../../api/settlement';

export const DEALER_TYPE_LABELS: Record<DealerType, string> = {
  BUSINESS: '개인사업자',
  EMPLOYEE: '근로소득자',
};

export interface AmountCell {
  label: string;
  /** Server-provided amount, displayed as-is. */
  value: number;
}

export interface SummaryViewRow {
  dealerId: number;
  dealerName: string;
  dealerTypeLabel: string;
  gradeName: string;
  amounts: AmountCell[];
}

export interface SummaryView {
  month: string;
  amountLabels: string[];
  rows: SummaryViewRow[];
  totals: AmountCell[];
}

const COMPANY_REVENUE_LABEL = 'A회사 수입';

function baseAmounts(source: DealerSettlementTotals): AmountCell[] {
  return [
    { label: '처방 금액', value: source.prescription_total },
    { label: '세전 지급액', value: source.gross_payout },
    { label: '소득세', value: source.income_tax },
    { label: '지방소득세', value: source.local_tax },
    { label: '실지급액', value: source.net_payout },
  ];
}

function revenue(value: number): AmountCell {
  return { label: COMPANY_REVENUE_LABEL, value };
}

function baseRow(row: DealerSettlementRow, extra: AmountCell[]): SummaryViewRow {
  return {
    dealerId: row.dealer_id,
    dealerName: row.dealer_name,
    dealerTypeLabel: DEALER_TYPE_LABELS[row.dealer_type] ?? row.dealer_type,
    gradeName: row.grade_name,
    amounts: [...baseAmounts(row), ...extra],
  };
}

/**
 * Shape a summary response for display. Only picks server values; nothing is computed.
 * The company revenue column exists only when the response carries `company_revenue`.
 */
export function toSummaryView(summary: SettlementSummary): SummaryView {
  const totals = isManagerSummary(summary)
    ? [...baseAmounts(summary.totals), revenue(summary.totals.company_revenue)]
    : baseAmounts(summary.totals);
  const rows = isManagerSummary(summary)
    ? summary.rows.map((row) => baseRow(row, [revenue(row.company_revenue)]))
    : summary.rows.map((row) => baseRow(row, []));
  return {
    month: summary.month,
    amountLabels: totals.map((cell) => cell.label),
    rows,
    totals,
  };
}

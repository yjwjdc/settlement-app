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
  /** Server `is_final` of the row. */
  isFinal: boolean;
  /** Server `confirmed_at` of the row (ISO) or `null`. */
  confirmedAt: string | null;
  /**
   * Server `can_confirm` of the row; `undefined` when the response has no such field
   * (dealer actor), in which case no confirm button is shown.
   */
  canConfirm: boolean | undefined;
}

export interface TotalsLine {
  label: string;
  amounts: AmountCell[];
}

export interface SummaryView {
  month: string;
  amountLabels: string[];
  rows: SummaryViewRow[];
  /** "확정 합계" (`confirmed_totals`) then "전체 합계(예상 포함)" (`totals`). */
  totals: TotalsLine[];
  /** True when any row carries `can_confirm` (manager response). */
  showConfirm: boolean;
}

export const CONFIRMED_TOTALS_LABEL = '확정 합계';
export const ALL_TOTALS_LABEL = '전체 합계(예상 포함)';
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

function readCanConfirm(row: DealerSettlementRow): boolean | undefined {
  if (!('can_confirm' in row)) return undefined;
  return row.can_confirm === true;
}

function baseRow(row: DealerSettlementRow, extra: AmountCell[]): SummaryViewRow {
  return {
    dealerId: row.dealer_id,
    dealerName: row.dealer_name,
    dealerTypeLabel: DEALER_TYPE_LABELS[row.dealer_type] ?? row.dealer_type,
    gradeName: row.grade_name,
    amounts: [...baseAmounts(row), ...extra],
    isFinal: row.is_final,
    confirmedAt: row.confirmed_at,
    canConfirm: readCanConfirm(row),
  };
}

/**
 * Shape a summary response for display. Only picks server values; nothing is computed.
 * The company revenue column exists only when the response carries `company_revenue`;
 * the confirm column only when rows carry `can_confirm`.
 */
export function toSummaryView(summary: SettlementSummary): SummaryView {
  const manager = isManagerSummary(summary);
  const totals: TotalsLine[] = manager
    ? [
        {
          label: CONFIRMED_TOTALS_LABEL,
          amounts: [
            ...baseAmounts(summary.confirmed_totals),
            revenue(summary.confirmed_totals.company_revenue),
          ],
        },
        {
          label: ALL_TOTALS_LABEL,
          amounts: [...baseAmounts(summary.totals), revenue(summary.totals.company_revenue)],
        },
      ]
    : [
        { label: CONFIRMED_TOTALS_LABEL, amounts: baseAmounts(summary.confirmed_totals) },
        { label: ALL_TOTALS_LABEL, amounts: baseAmounts(summary.totals) },
      ];
  const rows = manager
    ? summary.rows.map((row) => baseRow(row, [revenue(row.company_revenue)]))
    : summary.rows.map((row) => baseRow(row, []));
  return {
    month: summary.month,
    amountLabels: (totals[1]?.amounts ?? []).map((cell) => cell.label),
    rows,
    totals,
    showConfirm: rows.some((row) => row.canConfirm !== undefined),
  };
}

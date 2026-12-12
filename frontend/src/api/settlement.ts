/**
 * Types and calls for the settlement API (spec 8, 8.1), mirroring backend/app/schemas.py.
 *
 * Manager and dealer summaries are distinct shapes: only the manager shape carries
 * `company_revenue`. Use `isManagerSummary` (response field presence) to tell them apart.
 */
import { apiRequest, type Actor, type ActorType } from './client';

export interface ActorOption {
  type: ActorType;
  id: number;
  name: string;
}

export type DealerType = 'BUSINESS' | 'EMPLOYEE';

export interface DealerSettlementRow {
  dealer_id: number;
  dealer_name: string;
  dealer_type: DealerType;
  grade_name: string;
  prescription_total: number;
  gross_payout: number;
  income_tax: number;
  local_tax: number;
  net_payout: number;
}

export interface ManagerSettlementRow extends DealerSettlementRow {
  company_revenue: number;
}

export interface DealerSettlementTotals {
  prescription_total: number;
  gross_payout: number;
  income_tax: number;
  local_tax: number;
  net_payout: number;
}

export interface ManagerSettlementTotals extends DealerSettlementTotals {
  company_revenue: number;
}

interface SettlementSummaryBase {
  month: string;
  is_final: boolean;
  /** ISO 8601 datetime with offset. */
  confirmable_at: string;
  /** ISO 8601 datetime with offset, `null` while the month is an estimate. */
  confirmed_at: string | null;
  can_confirm: boolean;
}

export interface DealerSettlementSummary extends SettlementSummaryBase {
  rows: DealerSettlementRow[];
  totals: DealerSettlementTotals;
}

export interface ManagerSettlementSummary extends SettlementSummaryBase {
  rows: ManagerSettlementRow[];
  totals: ManagerSettlementTotals;
}

export type SettlementSummary = ManagerSettlementSummary | DealerSettlementSummary;

/** True when the server included company revenue (manager response). */
export function isManagerSummary(summary: SettlementSummary): summary is ManagerSettlementSummary {
  return 'company_revenue' in summary.totals;
}

export function fetchActors(signal?: AbortSignal): Promise<ActorOption[]> {
  return apiRequest<ActorOption[]>('/actors', { signal });
}

export function fetchSettlementSummary(
  actor: Actor,
  month: string,
  signal?: AbortSignal,
): Promise<SettlementSummary> {
  return apiRequest<SettlementSummary>('/settlements', { actor, query: { month }, signal });
}

export function confirmSettlement(actor: Actor, month: string): Promise<ManagerSettlementSummary> {
  return apiRequest<ManagerSettlementSummary>(`/settlements/${encodeURIComponent(month)}/confirm`, {
    method: 'POST',
    actor,
  });
}

/** Line status codes in priority order (spec 6.1, backend `LineStatus`). Decided by the server. */
export const LINE_STATUSES = [
  'NOT_APPROVED',
  'OTHER_MONTH',
  'NO_RATE',
  'BELOW_MINIMUM',
  'PAID',
] as const;

export type LineStatus = (typeof LINE_STATUSES)[number];

export interface SettlementLineItem {
  prescription_id: number;
  dealer_id: number;
  dealer_name: string;
  pharma_id: number;
  pharma_name: string;
  product_id: number;
  product_name: string;
  hospital_name: string;
  /** `YYYY-MM-DD` */
  prescription_date: string;
  /** `YYYY-MM-DD` */
  submitted_date: string;
  prescription_month: string;
  submitted_month: string;
  quantity: number;
  unit_price: number;
  prescription_amount: number;
  /** Percent string with two decimals (e.g. `"12.50"`) or `null`. */
  applied_rate: string | null;
  payout: number;
  status: LineStatus;
}

export interface SettlementLinesPage {
  month: string;
  is_final: boolean;
  page: number;
  size: number;
  total: number;
  items: SettlementLineItem[];
}

export interface SettlementLinesQuery {
  month: string;
  dealerId: number;
  status: LineStatus | null;
  page: number;
  size: number;
}

export function fetchSettlementLines(
  actor: Actor,
  query: SettlementLinesQuery,
  signal?: AbortSignal,
): Promise<SettlementLinesPage> {
  return apiRequest<SettlementLinesPage>('/settlements/lines', {
    actor,
    query: {
      month: query.month,
      dealer_id: query.dealerId,
      status: query.status,
      page: query.page,
      size: query.size,
    },
    signal,
  });
}

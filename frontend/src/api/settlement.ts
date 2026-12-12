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

/** Fields shared by manager and dealer rows. */
interface SettlementRowBase {
  dealer_id: number;
  dealer_name: string;
  dealer_type: DealerType;
  grade_name: string;
  prescription_total: number;
  gross_payout: number;
  income_tax: number;
  local_tax: number;
  net_payout: number;
  /** True when this dealer's month is confirmed (row values are the snapshot). */
  is_final: boolean;
  /** ISO 8601 datetime with offset, `null` while the row is an estimate. */
  confirmed_at: string | null;
}

/** Dealer-actor row: no `company_revenue` and no `can_confirm` (spec 8.1). */
export type DealerSettlementRow = SettlementRowBase;

export interface ManagerSettlementRow extends SettlementRowBase {
  company_revenue: number;
  /** Whether the server allows confirming this dealer now. Manager responses only. */
  can_confirm: boolean;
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
  /** ISO 8601 datetime with offset. */
  confirmable_at: string;
  /** Number of rows (server count). */
  dealer_count: number;
  /** Number of rows with `is_final = true` (server count). */
  confirmed_count: number;
}

export interface DealerSettlementSummary extends SettlementSummaryBase {
  rows: DealerSettlementRow[];
  totals: DealerSettlementTotals;
  confirmed_totals: DealerSettlementTotals;
}

export interface ManagerSettlementSummary extends SettlementSummaryBase {
  rows: ManagerSettlementRow[];
  totals: ManagerSettlementTotals;
  confirmed_totals: ManagerSettlementTotals;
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

/** Confirm one dealer's month (spec 6.7). Resolves with the updated manager summary (201). */
export function confirmDealerSettlement(
  actor: Actor,
  month: string,
  dealerId: number,
): Promise<ManagerSettlementSummary> {
  return apiRequest<ManagerSettlementSummary>(
    `/settlements/${encodeURIComponent(month)}/dealers/${encodeURIComponent(String(dealerId))}/confirm`,
    { method: 'POST', actor },
  );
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
  /** Whether this line's dealer is confirmed for the month (snapshot value). */
  is_final: boolean;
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

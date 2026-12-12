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

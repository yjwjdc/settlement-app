/**
 * Types and calls for the rates screen (spec 6.8, 8), mirroring backend/app/schemas.py.
 *
 * Manager rate items carry `company_rate`; dealer items never do. Use `hasCompanyRate`
 * (response field presence) to decide whether to show that column.
 */
import { apiRequest, type Actor } from './client';

export interface DealerRateItem {
  dealer_id: number;
  dealer_name: string;
  grade_name: string;
  pharma_id: number;
  pharma_name: string;
  product_id: number;
  product_name: string;
  /** Percent strings with two decimals (e.g. `"12.50"`) or `null`. */
  base_rate: string | null;
  special_rate: string | null;
  event_bonus_rate: string | null;
  applied_rate: string | null;
}

export interface ManagerRateItem extends DealerRateItem {
  company_rate: string;
}

interface RatesPageBase {
  month: string;
  page: number;
  size: number;
  total: number;
}

export interface DealerRatesPage extends RatesPageBase {
  items: DealerRateItem[];
}

export interface ManagerRatesPage extends RatesPageBase {
  items: ManagerRateItem[];
}

export type RatesPage = ManagerRatesPage | DealerRatesPage;

export interface PharmaCompany {
  id: number;
  name: string;
}

export function isManagerRateItem(item: DealerRateItem): item is ManagerRateItem {
  return 'company_rate' in item;
}

/** True when the server included `company_rate` (manager response). */
export function hasCompanyRate(page: RatesPage): page is ManagerRatesPage {
  return page.items.some(isManagerRateItem);
}

export interface RatesQuery {
  month: string;
  pharmaId: number | null;
  dealerId: number | null;
  page: number;
  size: number;
}

export function fetchRates(
  actor: Actor,
  query: RatesQuery,
  signal?: AbortSignal,
): Promise<RatesPage> {
  return apiRequest<RatesPage>('/rates', {
    actor,
    query: {
      month: query.month,
      pharma_id: query.pharmaId,
      dealer_id: query.dealerId,
      page: query.page,
      size: query.size,
    },
    signal,
  });
}

export function fetchPharmaCompanies(actor: Actor, signal?: AbortSignal): Promise<PharmaCompany[]> {
  return apiRequest<PharmaCompany[]>('/pharma-companies', { actor, signal });
}

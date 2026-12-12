import { useId, useState, type ChangeEvent } from 'react';

import type { Actor } from '../../api/client';
import { isPermissionError } from '../../api/errors';
import { fetchPharmaCompanies, fetchRates, hasCompanyRate } from '../../api/rates';
import type { ActorOption } from '../../api/settlement';
import {
  EmptyState,
  ErrorWithRetry,
  LoadingState,
  PermissionDenied,
} from '../../components/LoadStates';
import { Pagination } from '../../components/Pagination';
import { DESKTOP_QUERY, useMediaQuery } from '../../lib/useMediaQuery';
import { useKeyedRequest } from '../../lib/useKeyedRequest';
import { RatesCards, RatesTable } from './RatesList';

export const RATES_PAGE_SIZE = 50;

interface RatesViewProps {
  actor: Actor;
  month: string;
  /** Incremented by the header refresh button to refetch the current data. */
  refreshToken: number;
  /** Server actor list; its dealers are the dealer filter options (manager only). */
  actors: ActorOption[];
}

const selectClass =
  'w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-blue-600 disabled:bg-slate-100 md:w-48';

function parseId(value: string): number | null {
  const id = Number(value);
  return value !== '' && Number.isInteger(id) ? id : null;
}

/**
 * Rates of a month per (dealer, product) (spec 6.8, 6.9 screen 2).
 *
 * Mount it with a `key` per actor so filters never leak between actors. The server limits a
 * dealer to their own rows; the dealer filter is therefore only offered to a manager.
 */
export function RatesView({ actor, month, refreshToken, actors }: RatesViewProps) {
  const isDesktop = useMediaQuery(DESKTOP_QUERY, true);
  const pharmaSelectId = useId();
  const dealerSelectId = useId();
  const [pharmaId, setPharmaId] = useState<number | null>(null);
  const [dealerId, setDealerId] = useState<number | null>(null);
  // The page belongs to one month + filter combination; any change starts from page 1.
  const filterKey = `${month}|${pharmaId ?? ''}|${dealerId ?? ''}`;
  const [paging, setPaging] = useState({ filterKey, page: 1 });
  const page = paging.filterKey === filterKey ? paging.page : 1;
  const [reloadToken, setReloadToken] = useState(0);
  const [pharmaReload, setPharmaReload] = useState(0);

  const actorType = actor.type;
  const actorId = actor.id;
  const isManager = actorType === 'MANAGER';
  const dealers = isManager ? actors.filter((a) => a.type === 'DEALER') : [];

  const pharmas = useKeyedRequest(`${actorType}:${actorId}|${pharmaReload}`, (signal) =>
    fetchPharmaCompanies({ type: actorType, id: actorId }, signal),
  );

  const requestKey = `${actorType}:${actorId}|${filterKey}|${page}|${refreshToken}|${reloadToken}`;
  const { result, lastData } = useKeyedRequest(requestKey, (signal) =>
    fetchRates(
      { type: actorType, id: actorId },
      { month, pharmaId, dealerId: isManager ? dealerId : null, page, size: RATES_PAGE_SIZE },
      signal,
    ),
  );

  function handlePharmaChange(event: ChangeEvent<HTMLSelectElement>) {
    setPharmaId(parseId(event.target.value));
  }

  function handleDealerChange(event: ChangeEvent<HTMLSelectElement>) {
    setDealerId(parseId(event.target.value));
  }

  const label = `${month} 수수료율`;
  // Pagination stays mounted while the next page loads so keyboard focus is not lost.
  const pageInfo = result === null ? lastData : result.ok ? result.data : null;
  const pharmaOptions = pharmas.result?.ok ? pharmas.result.data : [];

  let content;
  if (result === null) {
    content = <LoadingState message="수수료율을 불러오는 중입니다." />;
  } else if (!result.ok && isPermissionError(result.error)) {
    content = <PermissionDenied error={result.error} />;
  } else if (!result.ok) {
    content = (
      <ErrorWithRetry error={result.error} onRetry={() => setReloadToken((token) => token + 1)} />
    );
  } else if (result.data.items.length === 0) {
    content = <EmptyState message="표시할 수수료율이 없습니다." />;
  } else {
    const showCompanyRate = hasCompanyRate(result.data);
    content = isDesktop ? (
      <RatesTable label={label} items={result.data.items} showCompanyRate={showCompanyRate} />
    ) : (
      <RatesCards label={label} items={result.data.items} showCompanyRate={showCompanyRate} />
    );
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <label htmlFor={pharmaSelectId} className="text-xs font-medium text-slate-600">
            제약사
          </label>
          <select
            id={pharmaSelectId}
            value={pharmaId ?? ''}
            onChange={handlePharmaChange}
            className={selectClass}
          >
            <option value="">전체</option>
            {pharmaOptions.map((pharma) => (
              <option key={pharma.id} value={pharma.id}>
                {pharma.name}
              </option>
            ))}
          </select>
        </div>
        {isManager && (
          <div className="flex flex-col gap-1">
            <label htmlFor={dealerSelectId} className="text-xs font-medium text-slate-600">
              딜러
            </label>
            <select
              id={dealerSelectId}
              value={dealerId ?? ''}
              onChange={handleDealerChange}
              className={selectClass}
            >
              <option value="">전체</option>
              {dealers.map((dealer) => (
                <option key={dealer.id} value={dealer.id}>
                  {dealer.name}
                </option>
              ))}
            </select>
          </div>
        )}
        {pharmas.result && !pharmas.result.ok && (
          <p role="alert" className="flex items-center gap-2 text-sm text-red-700">
            제약사 목록을 불러오지 못했습니다.
            <button
              type="button"
              onClick={() => setPharmaReload((token) => token + 1)}
              className="rounded border border-red-400 bg-white px-2 py-1 text-xs hover:bg-red-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
            >
              제약사 목록 다시 불러오기
            </button>
          </p>
        )}
      </div>
      {content}
      {pageInfo && pageInfo.total > 0 && (
        <Pagination
          page={page}
          size={pageInfo.size}
          total={pageInfo.total}
          onPageChange={(next) => setPaging({ filterKey, page: next })}
        />
      )}
    </div>
  );
}

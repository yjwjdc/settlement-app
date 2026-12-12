import { useId, useState, type ChangeEvent } from 'react';

import type { Actor } from '../../api/client';
import { isPermissionError } from '../../api/errors';
import { LINE_STATUSES, fetchSettlementLines, type LineStatus } from '../../api/settlement';
import {
  EmptyState,
  ErrorWithRetry,
  LoadingState,
  PermissionDenied,
} from '../../components/LoadStates';
import { Modal } from '../../components/Modal';
import { Pagination } from '../../components/Pagination';
import { DESKTOP_QUERY, useMediaQuery } from '../../lib/useMediaQuery';
import { useKeyedRequest } from '../../lib/useKeyedRequest';
import { DealerLinesCards, DealerLinesTable } from './DealerLines';
import { LINE_STATUS_LABELS } from './lineStatus';

export const LINES_PAGE_SIZE = 50;

interface DealerDetailModalProps {
  actor: Actor;
  month: string;
  dealerId: number;
  dealerName: string;
  /** Header refresh token: a refresh also refetches the open modal (spec 6.9). */
  refreshToken: number;
  onClose: () => void;
}

/** Prescription lines of one dealer and month (spec 6.9 "처방 상세 모달"). */
export function DealerDetailModal({
  actor,
  month,
  dealerId,
  dealerName,
  refreshToken,
  onClose,
}: DealerDetailModalProps) {
  const isDesktop = useMediaQuery(DESKTOP_QUERY, true);
  const statusSelectId = useId();
  const [status, setStatus] = useState<LineStatus | null>(null);
  const [page, setPage] = useState(1);
  const [reloadToken, setReloadToken] = useState(0);

  const actorType = actor.type;
  const actorId = actor.id;
  const requestKey = [
    actorType,
    actorId,
    month,
    dealerId,
    status ?? '',
    page,
    refreshToken,
    reloadToken,
  ].join('|');
  const { result, lastData } = useKeyedRequest(requestKey, (signal) =>
    fetchSettlementLines(
      { type: actorType, id: actorId },
      { month, dealerId, status, page, size: LINES_PAGE_SIZE },
      signal,
    ),
  );

  function handleStatusChange(event: ChangeEvent<HTMLSelectElement>) {
    const value = event.target.value;
    setStatus((LINE_STATUSES as readonly string[]).includes(value) ? (value as LineStatus) : null);
    setPage(1);
  }

  const listLabel = `${dealerName} ${month} 처방 건`;
  // Pagination stays mounted while the next page loads so keyboard focus is not lost.
  const pageInfo = result === null ? lastData : result.ok ? result.data : null;

  let content;
  if (result === null) {
    content = <LoadingState message="처방 건을 불러오는 중입니다." />;
  } else if (!result.ok && isPermissionError(result.error)) {
    content = <PermissionDenied error={result.error} />;
  } else if (!result.ok) {
    content = (
      <ErrorWithRetry error={result.error} onRetry={() => setReloadToken((token) => token + 1)} />
    );
  } else if (result.data.items.length === 0) {
    content = <EmptyState message="표시할 처방 건이 없습니다." />;
  } else if (isDesktop) {
    content = <DealerLinesTable label={listLabel} items={result.data.items} />;
  } else {
    content = <DealerLinesCards label={listLabel} items={result.data.items} />;
  }

  const subtitle = (
    <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
      <span>{month}</span>
      {result?.ok &&
        (result.data.is_final ? (
          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800">
            최종
          </span>
        ) : (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-800">
            예상
          </span>
        ))}
    </p>
  );

  return (
    <Modal title={`${dealerName} 처방 상세`} subtitle={subtitle} onClose={onClose}>
      <div className="mb-4 flex flex-col gap-1">
        <label htmlFor={statusSelectId} className="text-xs font-medium text-slate-600">
          상태
        </label>
        <select
          id={statusSelectId}
          value={status ?? ''}
          onChange={handleStatusChange}
          className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-blue-600 md:w-48"
        >
          <option value="">전체</option>
          {LINE_STATUSES.map((code) => (
            <option key={code} value={code}>
              {LINE_STATUS_LABELS[code]}
            </option>
          ))}
        </select>
      </div>
      {content}
      {pageInfo && pageInfo.total > 0 && (
        <Pagination
          page={page}
          size={pageInfo.size}
          total={pageInfo.total}
          onPageChange={setPage}
        />
      )}
    </Modal>
  );
}

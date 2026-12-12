import { useEffect, useRef, useState } from 'react';

import type { Actor, ActorType } from '../../api/client';
import { getUserMessage, isPermissionError } from '../../api/errors';
import {
  confirmSettlement,
  fetchSettlementSummary,
  type SettlementSummary as Summary,
} from '../../api/settlement';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { formatDateTimeKst } from '../../lib/format';
import { DESKTOP_QUERY, useMediaQuery } from '../../lib/useMediaQuery';
import { DealerDetailModal } from './DealerDetailModal';
import { SummaryCards } from './SummaryCards';
import { SummaryTable } from './SummaryTable';
import { toSummaryView } from './summaryView';

interface SettlementSummaryProps {
  actor: Actor;
  month: string;
  /** Incremented by the header refresh button to refetch the current data. */
  refreshToken: number;
}

type LoadResult = { ok: true; data: Summary } | { ok: false; error: unknown };

type Feedback = { kind: 'success' | 'error'; message: string };

/**
 * Settlement summary of one actor and month (spec 6.9 screen 1).
 *
 * Mount it with a `key` per actor+month so confirmation state never leaks between selections.
 * Each load is tagged with a request key; a response for an older key is discarded and its
 * request aborted, so a late response never overwrites the latest selection.
 */
export function SettlementSummary({ actor, month, refreshToken }: SettlementSummaryProps) {
  const isDesktop = useMediaQuery(DESKTOP_QUERY, true);
  const [reloadToken, setReloadToken] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; result: LoadResult } | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const confirmingRef = useRef(false);
  const confirmButtonRef = useRef<HTMLButtonElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [detailDealer, setDetailDealer] = useState<{ id: number; name: string } | null>(null);

  const actorType: ActorType = actor.type;
  const actorId = actor.id;
  const requestKey = `${actorType}:${actorId}|${month}|${refreshToken}|${reloadToken}`;

  useEffect(() => {
    const controller = new AbortController();
    fetchSettlementSummary({ type: actorType, id: actorId }, month, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setLoaded({ key: requestKey, result: { ok: true, data } });
      },
      (error: unknown) => {
        if (!controller.signal.aborted)
          setLoaded({ key: requestKey, result: { ok: false, error } });
      },
    );
    return () => controller.abort();
  }, [actorType, actorId, month, requestKey]);

  const result = loaded?.key === requestKey ? loaded.result : null;

  function closeDialog() {
    setDialogOpen(false);
    confirmButtonRef.current?.focus();
  }

  function openDetail(dealerId: number) {
    if (!result?.ok) return;
    const row = result.data.rows.find((r) => r.dealer_id === dealerId);
    if (row) setDetailDealer({ id: row.dealer_id, name: row.dealer_name });
  }

  function closeDetail() {
    const dealerId = detailDealer?.id;
    setDetailDealer(null);
    // Back to the dealer control of the row that opened the modal.
    containerRef.current
      ?.querySelector<HTMLElement>(`[data-dealer-detail="${String(dealerId)}"]`)
      ?.focus();
  }

  function submitConfirm() {
    if (confirmingRef.current) return;
    confirmingRef.current = true;
    setConfirming(true);
    setDialogOpen(false);
    setFeedback(null);
    confirmSettlement({ type: actorType, id: actorId }, month)
      .then(
        () => {
          setFeedback({ kind: 'success', message: '정산이 확정되었습니다.' });
          setReloadToken((token) => token + 1);
        },
        (error: unknown) => {
          setFeedback({ kind: 'error', message: getUserMessage(error) });
        },
      )
      .finally(() => {
        confirmingRef.current = false;
        setConfirming(false);
      });
  }

  let content;
  if (result === null) {
    content = (
      <p role="status" className="py-8 text-center text-slate-600">
        정산 데이터를 불러오는 중입니다.
      </p>
    );
  } else if (!result.ok && isPermissionError(result.error)) {
    content = (
      <section className="rounded-lg border border-amber-300 bg-amber-50 p-4">
        <h2 className="font-semibold">권한이 없습니다</h2>
        <p className="mt-1 text-sm">{getUserMessage(result.error)}</p>
      </section>
    );
  } else if (!result.ok) {
    content = (
      <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4">
        <p>{getUserMessage(result.error)}</p>
        <button
          type="button"
          onClick={() => setReloadToken((token) => token + 1)}
          className="mt-3 rounded border border-red-400 bg-white px-3 py-1.5 text-sm hover:bg-red-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
        >
          다시 시도
        </button>
      </div>
    );
  } else {
    const summary = result.data;
    const view = toSummaryView(summary);
    content = (
      <>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <p>
            {summary.is_final ? (
              <span className="inline-block rounded-full bg-emerald-100 px-3 py-1 text-sm font-medium text-emerald-800">
                {summary.confirmed_at
                  ? `최종 정산액(${formatDateTimeKst(summary.confirmed_at)} 확정)`
                  : '최종 정산액'}
              </span>
            ) : (
              <span className="inline-block rounded-full bg-amber-100 px-3 py-1 text-sm font-medium text-amber-800">
                예상 정산액
              </span>
            )}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            {!summary.is_final && (
              <span className="text-sm text-slate-600">
                확정 가능 시각: {formatDateTimeKst(summary.confirmable_at)}
              </span>
            )}
            <button
              ref={confirmButtonRef}
              type="button"
              disabled={!summary.can_confirm || confirming}
              onClick={() => setDialogOpen(true)}
              className="rounded bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
            >
              {confirming ? '확정 중…' : '정산 확정'}
            </button>
          </div>
        </div>
        {view.rows.length === 0 ? (
          <p className="rounded-lg border border-slate-200 bg-white py-8 text-center text-slate-600">
            표시할 정산 데이터가 없습니다.
          </p>
        ) : isDesktop ? (
          <SummaryTable view={view} onDealerSelect={openDetail} />
        ) : (
          <SummaryCards view={view} onDealerSelect={openDetail} />
        )}
      </>
    );
  }

  return (
    <div ref={containerRef}>
      {feedback &&
        (feedback.kind === 'error' ? (
          <p role="alert" className="mb-4 rounded border border-red-300 bg-red-50 p-3 text-sm">
            {feedback.message}
          </p>
        ) : (
          <p
            role="status"
            className="mb-4 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm"
          >
            {feedback.message}
          </p>
        ))}
      {content}
      {dialogOpen && (
        <ConfirmDialog
          title="정산 확정"
          description={`${month} 정산을 확정합니다. 확정 후에는 값이 고정되며 취소할 수 없습니다.`}
          confirmLabel="확정"
          onConfirm={submitConfirm}
          onCancel={closeDialog}
        />
      )}
      {detailDealer && (
        <DealerDetailModal
          actor={{ type: actorType, id: actorId }}
          month={month}
          dealerId={detailDealer.id}
          dealerName={detailDealer.name}
          refreshToken={refreshToken}
          onClose={closeDetail}
        />
      )}
    </div>
  );
}

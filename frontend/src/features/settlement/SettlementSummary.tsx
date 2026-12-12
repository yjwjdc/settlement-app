import { useEffect, useRef, useState } from 'react';

import type { Actor, ActorType } from '../../api/client';
import { getUserMessage, isPermissionError } from '../../api/errors';
import {
  confirmDealerSettlement,
  fetchSettlementSummary,
  type SettlementSummary as Summary,
} from '../../api/settlement';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { formatDateTimeKst, formatWon } from '../../lib/format';
import { DESKTOP_QUERY, useMediaQuery } from '../../lib/useMediaQuery';
import { DealerDetailModal } from './DealerDetailModal';
import { SummaryCards } from './SummaryCards';
import { SummaryTable } from './SummaryTable';
import { toSummaryView, type SummaryViewRow } from './summaryView';

interface SettlementSummaryProps {
  actor: Actor;
  month: string;
  /** Incremented by the header refresh button to refetch the current data. */
  refreshToken: number;
}

/** Focus the row's [확정] button, or its dealer control when the button is gone/disabled. */
function focusRowControl(container: HTMLElement | null, dealerId: number) {
  const confirmButton = container?.querySelector<HTMLButtonElement>(
    `[data-confirm-dealer="${String(dealerId)}"]`,
  );
  if (confirmButton && !confirmButton.disabled) {
    confirmButton.focus();
    return;
  }
  container?.querySelector<HTMLElement>(`[data-dealer-detail="${String(dealerId)}"]`)?.focus();
}

type LoadResult = { ok: true; data: Summary } | { ok: false; error: unknown };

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
  // Dealer whose confirm dialog is open (spec 6.9 "확정 확인 모달").
  const [confirmTarget, setConfirmTarget] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const confirmingRef = useRef(false);
  // After a successful confirm the summary reloads; focus goes back to that row afterwards.
  const pendingFocusRef = useRef<number | null>(null);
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

  useEffect(() => {
    const dealerId = pendingFocusRef.current;
    if (dealerId === null || !result?.ok) return;
    pendingFocusRef.current = null;
    focusRowControl(containerRef.current, dealerId);
  }, [result]);

  // A reload that makes the target row no longer confirmable (already confirmed, can_confirm
  // false, or gone) drops the target, so the dialog cannot come back later, and returns focus
  // to that row. State is adjusted while rendering when `result` changes (no effect setState).
  const targetStillConfirmable =
    result?.ok === true &&
    result.data.rows.some(
      (row) => row.dealer_id === confirmTarget && 'can_confirm' in row && row.can_confirm === true,
    );
  const [seenResult, setSeenResult] = useState<LoadResult | null>(result);
  const [droppedFocus, setDroppedFocus] = useState<{
    dealerId: number;
    result: LoadResult;
  } | null>(null);
  if (result !== seenResult) {
    setSeenResult(result);
    if (confirmTarget !== null && result !== null && !confirming && !targetStillConfirmable) {
      setConfirmTarget(null);
      setConfirmError(null);
      setDroppedFocus({ dealerId: confirmTarget, result });
    }
  }
  useEffect(() => {
    if (droppedFocus && droppedFocus.result === result)
      focusRowControl(containerRef.current, droppedFocus.dealerId);
  }, [droppedFocus, result]);

  function openConfirm(dealerId: number) {
    if (confirmingRef.current) return;
    setSuccessMessage(null);
    setConfirmError(null);
    setConfirmTarget(dealerId);
  }

  function closeConfirm() {
    if (confirmingRef.current) return;
    const dealerId = confirmTarget;
    setConfirmTarget(null);
    setConfirmError(null);
    if (dealerId !== null) focusRowControl(containerRef.current, dealerId);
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

  function submitConfirm(row: SummaryViewRow) {
    if (confirmingRef.current) return;
    confirmingRef.current = true;
    setConfirming(true);
    setConfirmError(null);
    confirmDealerSettlement({ type: actorType, id: actorId }, month, row.dealerId)
      .then(
        () => {
          setConfirmTarget(null);
          setSuccessMessage(`${row.dealerName} 정산이 확정되었습니다.`);
          pendingFocusRef.current = row.dealerId;
          // Spec 6.9: re-fetch the summary instead of trusting a local update.
          setReloadToken((token) => token + 1);
        },
        (error: unknown) => {
          setConfirmError(getUserMessage(error));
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
            <span className="inline-block rounded-full bg-slate-100 px-3 py-1 text-sm font-medium text-slate-800">
              {`확정 ${summary.confirmed_count} / 전체 ${summary.dealer_count}명`}
            </span>
          </p>
          <p className="text-sm text-slate-600">
            {`확정 가능 시각: ${formatDateTimeKst(summary.confirmable_at)}`}
          </p>
        </div>
        {view.rows.length === 0 ? (
          <p className="rounded-lg border border-slate-200 bg-white py-8 text-center text-slate-600">
            표시할 정산 데이터가 없습니다.
          </p>
        ) : isDesktop ? (
          <SummaryTable view={view} onDealerSelect={openDetail} onConfirmRequest={openConfirm} />
        ) : (
          <SummaryCards view={view} onDealerSelect={openDetail} onConfirmRequest={openConfirm} />
        )}
      </>
    );
  }

  const targetRow =
    confirmTarget !== null && result?.ok
      ? toSummaryView(result.data).rows.find((row) => row.dealerId === confirmTarget)
      : undefined;
  // The dialog follows the latest server data: after a reload (e.g. header refresh) it stays
  // open with the new values only while the server still says `can_confirm = true`. While a
  // request is in flight it stays open regardless, so busy state and errors remain visible.
  const confirmRow =
    targetRow && (confirming || targetRow.canConfirm === true) ? targetRow : undefined;

  return (
    <div ref={containerRef}>
      {successMessage && (
        <p
          role="status"
          className="mb-4 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm"
        >
          {successMessage}
        </p>
      )}
      {content}
      {confirmRow && (
        <ConfirmDialog
          title={`${confirmRow.dealerName} ${month} 정산 확정`}
          confirmLabel="확정"
          busy={confirming}
          busyLabel="확정 중…"
          errorMessage={confirmError}
          onConfirm={() => submitConfirm(confirmRow)}
          onCancel={closeConfirm}
        >
          <ConfirmDetails row={confirmRow} />
        </ConfirmDialog>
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

/** Server values of the row being confirmed (spec 6.9). Nothing is computed here. */
function ConfirmDetails({ row }: { row: SummaryViewRow }) {
  const items: { label: string; value: string }[] = [
    { label: '딜러명', value: row.dealerName },
    { label: '유형', value: row.dealerTypeLabel },
    { label: '등급', value: row.gradeName },
    ...row.amounts.map((amount) => ({ label: amount.label, value: formatWon(amount.value) })),
  ];
  return (
    <>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
        {items.map((item) => (
          <div key={item.label} className="contents">
            <dt className="text-slate-600">{item.label}</dt>
            <dd className="text-right tabular-nums">{item.value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-4 font-medium text-red-700">확정 후에는 취소할 수 없습니다.</p>
    </>
  );
}

import type { KeyboardEvent, MouseEvent } from 'react';

import { formatDateTimeKst } from '../../lib/format';
import type { SummaryViewRow } from './summaryView';

/** "예상" / "최종(YYYY-MM-DD HH:mm 확정)" from the row's server `is_final` / `confirmed_at`. */
export function RowStatusBadge({ row }: { row: SummaryViewRow }) {
  if (row.isFinal) {
    return (
      <span className="inline-block rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-emerald-800">
        {row.confirmedAt ? `최종(${formatDateTimeKst(row.confirmedAt)} 확정)` : '최종'}
      </span>
    );
  }
  return (
    <span className="inline-block rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-amber-800">
      예상
    </span>
  );
}

/** Keeps clicks and keys inside the confirm control from reaching the row (detail modal). */
function stopRowActivation(event: MouseEvent | KeyboardEvent) {
  event.stopPropagation();
}

interface RowConfirmButtonProps {
  row: SummaryViewRow;
  onConfirmRequest: (dealerId: number) => void;
}

/**
 * Per-dealer [확정] button. Rendered only when the server row has `can_confirm`; enabled only
 * when it is true. `data-confirm-dealer` lets the screen return focus here.
 */
export function RowConfirmButton({ row, onConfirmRequest }: RowConfirmButtonProps) {
  if (row.canConfirm === undefined) return null;
  return (
    <button
      type="button"
      data-confirm-dealer={row.dealerId}
      aria-label={`${row.dealerName} 정산 확정`}
      aria-haspopup="dialog"
      disabled={!row.canConfirm}
      onClick={(event) => {
        event.stopPropagation();
        onConfirmRequest(row.dealerId);
      }}
      onKeyDown={stopRowActivation}
      className="rounded bg-blue-700 px-3 py-1.5 text-sm font-medium whitespace-nowrap text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
    >
      확정
    </button>
  );
}

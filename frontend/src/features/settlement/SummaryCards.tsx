import { formatWon } from '../../lib/format';
import { DealerButton } from './DealerButton';
import { RowConfirmButton, RowStatusBadge } from './RowConfirm';
import type { AmountCell, SummaryView } from './summaryView';

interface SummaryCardsProps {
  view: SummaryView;
  onDealerSelect?: (dealerId: number) => void;
  onConfirmRequest: (dealerId: number) => void;
}

function AmountList({ amounts }: { amounts: AmountCell[] }) {
  return (
    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
      {amounts.map((amount) => (
        <div key={amount.label} className="contents">
          <dt className="text-slate-600">{amount.label}</dt>
          <dd className="text-right tabular-nums">{formatWon(amount.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Mobile (< 768px) layout of the summary: one card per dealer plus two totals cards. */
export function SummaryCards({ view, onDealerSelect, onConfirmRequest }: SummaryCardsProps) {
  return (
    <ul role="list" aria-label={`${view.month} 정산 요약`} className="space-y-3">
      {view.rows.map((row) => (
        <li
          key={row.dealerId}
          onClick={() => onDealerSelect?.(row.dealerId)}
          className="cursor-pointer rounded-lg border border-slate-200 bg-white p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <DealerButton
              dealerId={row.dealerId}
              dealerName={row.dealerName}
              onKeyActivate={() => onDealerSelect?.(row.dealerId)}
              className="text-base"
            />
            <RowStatusBadge row={row} />
          </div>
          <p className="mt-1 text-sm text-slate-600">
            {row.dealerTypeLabel} · {row.gradeName}
          </p>
          <AmountList amounts={row.amounts} />
          {row.canConfirm !== undefined && (
            // Swallows clicks so a (disabled) confirm button never opens the detail.
            <div
              className="mt-3 flex cursor-default justify-end"
              onClick={(event) => event.stopPropagation()}
            >
              <RowConfirmButton row={row} onConfirmRequest={onConfirmRequest} />
            </div>
          )}
        </li>
      ))}
      {view.totals.map((line) => (
        <li key={line.label} className="rounded-lg border-2 border-slate-300 bg-slate-50 p-4">
          <p className="text-base font-semibold">{line.label}</p>
          <AmountList amounts={line.amounts} />
        </li>
      ))}
    </ul>
  );
}

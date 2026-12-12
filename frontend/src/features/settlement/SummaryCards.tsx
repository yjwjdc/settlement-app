import { formatWon } from '../../lib/format';
import { DealerButton } from './DealerButton';
import type { AmountCell, SummaryView } from './summaryView';

interface SummaryCardsProps {
  view: SummaryView;
  onDealerSelect?: (dealerId: number) => void;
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

/** Mobile (< 768px) layout of the summary: one card per dealer plus a totals card. */
export function SummaryCards({ view, onDealerSelect }: SummaryCardsProps) {
  return (
    <ul role="list" aria-label={`${view.month} 정산 요약`} className="space-y-3">
      {view.rows.map((row) => (
        <li
          key={row.dealerId}
          onClick={() => onDealerSelect?.(row.dealerId)}
          className="cursor-pointer rounded-lg border border-slate-200 bg-white p-4"
        >
          <DealerButton
            dealerId={row.dealerId}
            dealerName={row.dealerName}
            onKeyActivate={() => onDealerSelect?.(row.dealerId)}
            className="text-base"
          />
          <p className="mt-1 text-sm text-slate-600">
            {row.dealerTypeLabel} · {row.gradeName}
          </p>
          <AmountList amounts={row.amounts} />
        </li>
      ))}
      <li className="rounded-lg border-2 border-slate-300 bg-slate-50 p-4">
        <p className="text-base font-semibold">합계</p>
        <AmountList amounts={view.totals} />
      </li>
    </ul>
  );
}

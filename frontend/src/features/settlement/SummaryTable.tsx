import { formatWon } from '../../lib/format';
import { DealerButton } from './DealerButton';
import type { SummaryView } from './summaryView';

interface SummaryTableProps {
  view: SummaryView;
  onDealerSelect?: (dealerId: number) => void;
}

const cell = 'px-3 py-2 whitespace-nowrap';
const amountCell = `${cell} text-right tabular-nums`;

export function SummaryTable({ view, onDealerSelect }: SummaryTableProps) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="min-w-full text-sm">
        <caption className="sr-only">{`${view.month} 정산 요약`}</caption>
        <thead className="bg-slate-100 text-slate-700">
          <tr>
            <th scope="col" className={`${cell} text-left`}>
              딜러명
            </th>
            <th scope="col" className={`${cell} text-left`}>
              유형
            </th>
            <th scope="col" className={`${cell} text-left`}>
              등급
            </th>
            {view.amountLabels.map((label) => (
              <th key={label} scope="col" className={amountCell}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.rows.map((row) => (
            <tr
              key={row.dealerId}
              onClick={() => onDealerSelect?.(row.dealerId)}
              className="cursor-pointer border-t border-slate-200 hover:bg-slate-50"
            >
              <th scope="row" className={`${cell} text-left font-normal`}>
                <DealerButton
                  dealerId={row.dealerId}
                  dealerName={row.dealerName}
                  onKeyActivate={() => onDealerSelect?.(row.dealerId)}
                />
              </th>
              <td className={cell}>{row.dealerTypeLabel}</td>
              <td className={cell}>{row.gradeName}</td>
              {row.amounts.map((amount) => (
                <td key={amount.label} className={amountCell}>
                  {formatWon(amount.value)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
          <tr>
            <th scope="row" colSpan={3} className={`${cell} text-left`}>
              합계
            </th>
            {view.totals.map((amount) => (
              <td key={amount.label} className={amountCell}>
                {formatWon(amount.value)}
              </td>
            ))}
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

import { formatWon } from '../../lib/format';
import { DealerButton } from './DealerButton';
import { RowConfirmButton, RowStatusBadge } from './RowConfirm';
import type { SummaryView } from './summaryView';

interface SummaryTableProps {
  view: SummaryView;
  onDealerSelect?: (dealerId: number) => void;
  onConfirmRequest: (dealerId: number) => void;
}

const cell = 'px-3 py-2 whitespace-nowrap';
const amountCell = `${cell} text-right tabular-nums`;

export function SummaryTable({ view, onDealerSelect, onConfirmRequest }: SummaryTableProps) {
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
            <th scope="col" className={`${cell} text-left`}>
              상태
            </th>
            {view.amountLabels.map((label) => (
              <th key={label} scope="col" className={amountCell}>
                {label}
              </th>
            ))}
            {view.showConfirm && (
              <th scope="col" className={`${cell} text-center`}>
                확정
              </th>
            )}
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
              <td className={cell}>
                <RowStatusBadge row={row} />
              </td>
              {row.amounts.map((amount) => (
                <td key={amount.label} className={amountCell}>
                  {formatWon(amount.value)}
                </td>
              ))}
              {view.showConfirm && (
                // The whole cell swallows clicks so a (disabled) confirm button never opens the
                // prescription detail of the row.
                <td
                  className={`${cell} cursor-default text-center`}
                  onClick={(event) => event.stopPropagation()}
                >
                  <RowConfirmButton row={row} onConfirmRequest={onConfirmRequest} />
                </td>
              )}
            </tr>
          ))}
        </tbody>
        <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
          {view.totals.map((line) => (
            <tr key={line.label} className="border-t border-slate-200">
              <th scope="row" colSpan={4} className={`${cell} text-left`}>
                {line.label}
              </th>
              {line.amounts.map((amount) => (
                <td key={amount.label} className={amountCell}>
                  {formatWon(amount.value)}
                </td>
              ))}
              {view.showConfirm && <td className={cell} />}
            </tr>
          ))}
        </tfoot>
      </table>
    </div>
  );
}

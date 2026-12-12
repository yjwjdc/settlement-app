import type { SettlementLineItem } from '../../api/settlement';
import { formatCount, formatRate, formatWon } from '../../lib/format';
import { lineStatusLabel } from './lineStatus';

interface DealerLinesProps {
  /** Accessible name of the table / list. */
  label: string;
  items: SettlementLineItem[];
}

const cell = 'px-3 py-2 whitespace-nowrap';
const numberCell = `${cell} text-right tabular-nums`;

/** PC layout of a dealer's prescription lines. Every value is the server's. */
export function DealerLinesTable({ label, items }: DealerLinesProps) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="min-w-full text-sm">
        <caption className="sr-only">{label}</caption>
        <thead className="bg-slate-100 text-slate-700">
          <tr>
            <th scope="col" className={`${cell} text-left`}>
              처방일
            </th>
            <th scope="col" className={`${cell} text-left`}>
              제출일
            </th>
            <th scope="col" className={`${cell} text-left`}>
              제약사
            </th>
            <th scope="col" className={`${cell} text-left`}>
              상품
            </th>
            <th scope="col" className={`${cell} text-left`}>
              병원
            </th>
            <th scope="col" className={numberCell}>
              수량
            </th>
            <th scope="col" className={numberCell}>
              단가
            </th>
            <th scope="col" className={numberCell}>
              처방 금액
            </th>
            <th scope="col" className={numberCell}>
              적용률
            </th>
            <th scope="col" className={numberCell}>
              지급액
            </th>
            <th scope="col" className={`${cell} text-left`}>
              상태
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.prescription_id} className="border-t border-slate-200">
              <td className={cell}>{item.prescription_date}</td>
              <td className={cell}>{item.submitted_date}</td>
              <td className={cell}>{item.pharma_name}</td>
              <td className={cell}>{item.product_name}</td>
              <td className={cell}>{item.hospital_name}</td>
              <td className={numberCell}>{formatCount(item.quantity)}</td>
              <td className={numberCell}>{formatWon(item.unit_price)}</td>
              <td className={numberCell}>{formatWon(item.prescription_amount)}</td>
              <td className={numberCell}>{formatRate(item.applied_rate)}</td>
              <td className={numberCell}>{formatWon(item.payout)}</td>
              <td className={cell}>{lineStatusLabel(item.status)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Mobile layout: one card per prescription line. */
export function DealerLinesCards({ label, items }: DealerLinesProps) {
  return (
    <ul role="list" aria-label={label} className="space-y-3">
      {items.map((item) => (
        <li key={item.prescription_id} className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="flex items-start justify-between gap-2">
            <p className="font-medium">
              {item.pharma_name} · {item.product_name}
            </p>
            <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
              {lineStatusLabel(item.status)}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-600">{item.hospital_name}</p>
          <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
            <dt className="text-slate-600">처방일</dt>
            <dd className="text-right">{item.prescription_date}</dd>
            <dt className="text-slate-600">제출일</dt>
            <dd className="text-right">{item.submitted_date}</dd>
            <dt className="text-slate-600">수량</dt>
            <dd className="text-right tabular-nums">{formatCount(item.quantity)}</dd>
            <dt className="text-slate-600">단가</dt>
            <dd className="text-right tabular-nums">{formatWon(item.unit_price)}</dd>
            <dt className="text-slate-600">처방 금액</dt>
            <dd className="text-right tabular-nums">{formatWon(item.prescription_amount)}</dd>
            <dt className="text-slate-600">적용률</dt>
            <dd className="text-right tabular-nums">{formatRate(item.applied_rate)}</dd>
            <dt className="text-slate-600">지급액</dt>
            <dd className="text-right tabular-nums">{formatWon(item.payout)}</dd>
          </dl>
        </li>
      ))}
    </ul>
  );
}

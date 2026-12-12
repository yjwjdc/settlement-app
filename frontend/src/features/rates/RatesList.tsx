import { isManagerRateItem, type DealerRateItem } from '../../api/rates';
import { formatRate } from '../../lib/format';

interface RatesListProps {
  /** Accessible name of the table / list. */
  label: string;
  items: DealerRateItem[];
  /** Whether the server sent `company_rate` (manager response). */
  showCompanyRate: boolean;
}

const cell = 'px-3 py-2 whitespace-nowrap';
const rateCell = `${cell} text-right tabular-nums`;

function rowKey(item: DealerRateItem): string {
  return `${item.dealer_id}:${item.product_id}`;
}

function companyRate(item: DealerRateItem): string | null {
  return isManagerRateItem(item) ? item.company_rate : null;
}

function rateFields(item: DealerRateItem): { label: string; value: string | null }[] {
  return [
    { label: '기본율', value: item.base_rate },
    { label: '특별 수수료', value: item.special_rate },
    { label: '이벤트 추가율', value: item.event_bonus_rate },
    { label: '최종 적용률', value: item.applied_rate },
  ];
}

/** PC layout of the rates table (spec 6.8). Rates are shown exactly as the server sent them. */
export function RatesTable({ label, items, showCompanyRate }: RatesListProps) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="min-w-full text-sm">
        <caption className="sr-only">{label}</caption>
        <thead className="bg-slate-100 text-slate-700">
          <tr>
            <th scope="col" className={`${cell} text-left`}>
              딜러
            </th>
            <th scope="col" className={`${cell} text-left`}>
              등급
            </th>
            <th scope="col" className={`${cell} text-left`}>
              제약사
            </th>
            <th scope="col" className={`${cell} text-left`}>
              상품
            </th>
            <th scope="col" className={rateCell}>
              기본율
            </th>
            <th scope="col" className={rateCell}>
              특별 수수료
            </th>
            <th scope="col" className={rateCell}>
              이벤트 추가율
            </th>
            <th scope="col" className={rateCell}>
              최종 적용률
            </th>
            {showCompanyRate && (
              <th scope="col" className={rateCell}>
                제약사 수수료율
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={rowKey(item)} className="border-t border-slate-200">
              <td className={cell}>{item.dealer_name}</td>
              <td className={cell}>{item.grade_name}</td>
              <td className={cell}>{item.pharma_name}</td>
              <td className={cell}>{item.product_name}</td>
              {rateFields(item).map((field) => (
                <td key={field.label} className={rateCell}>
                  {formatRate(field.value)}
                </td>
              ))}
              {showCompanyRate && <td className={rateCell}>{formatRate(companyRate(item))}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Mobile layout: one card per (dealer, product). */
export function RatesCards({ label, items, showCompanyRate }: RatesListProps) {
  return (
    <ul role="list" aria-label={label} className="space-y-3">
      {items.map((item) => (
        <li key={rowKey(item)} className="rounded-lg border border-slate-200 bg-white p-4">
          <p className="font-medium">
            {item.pharma_name} · {item.product_name}
          </p>
          <p className="mt-1 text-sm text-slate-600">
            {item.dealer_name} · {item.grade_name}
          </p>
          <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
            {rateFields(item).map((field) => (
              <div key={field.label} className="contents">
                <dt className="text-slate-600">{field.label}</dt>
                <dd className="text-right tabular-nums">{formatRate(field.value)}</dd>
              </div>
            ))}
            {showCompanyRate && (
              <div className="contents">
                <dt className="text-slate-600">제약사 수수료율</dt>
                <dd className="text-right tabular-nums">{formatRate(companyRate(item))}</dd>
              </div>
            )}
          </dl>
        </li>
      ))}
    </ul>
  );
}

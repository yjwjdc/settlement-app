import { useId, type ChangeEvent } from 'react';

import type { Actor } from '../api/client';
import type { ActorOption } from '../api/settlement';
import { isValidMonth } from '../lib/month';

interface AppHeaderProps {
  /** `null` while the actor list is loading or failed. */
  actors: ActorOption[] | null;
  actor: Actor | null;
  onActorChange: (actor: Actor | null) => void;
  month: string;
  onMonthChange: (month: string) => void;
  onRefresh: () => void;
}

function actorValue(actor: Actor): string {
  return `${actor.type}:${actor.id}`;
}

const controlClass =
  'rounded border border-slate-300 bg-white px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-blue-600 disabled:bg-slate-100';

/** Common header (spec 6.9): actor selector, month selector and refresh button. */
export function AppHeader({
  actors,
  actor,
  onActorChange,
  month,
  onMonthChange,
  onRefresh,
}: AppHeaderProps) {
  const actorSelectId = useId();
  const monthInputId = useId();
  const managers = actors?.filter((a) => a.type === 'MANAGER') ?? [];
  const dealers = actors?.filter((a) => a.type === 'DEALER') ?? [];

  function handleActorChange(event: ChangeEvent<HTMLSelectElement>) {
    const selected = actors?.find((a) => actorValue(a) === event.target.value);
    onActorChange(selected ? { type: selected.type, id: selected.id } : null);
  }

  function handleMonthChange(event: ChangeEvent<HTMLInputElement>) {
    if (isValidMonth(event.target.value)) onMonthChange(event.target.value);
  }

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-4 md:flex-row md:items-end md:justify-between">
        <h1 className="text-xl font-semibold">딜러 월별 정산</h1>
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor={actorSelectId} className="text-xs font-medium text-slate-600">
              사용자
            </label>
            <select
              id={actorSelectId}
              value={actor ? actorValue(actor) : ''}
              onChange={handleActorChange}
              disabled={actors === null}
              className={controlClass}
            >
              <option value="">{actors === null ? '불러오는 중…' : '사용자 선택'}</option>
              {managers.length > 0 && (
                <optgroup label="정산담당자">
                  {managers.map((a) => (
                    <option key={actorValue(a)} value={actorValue(a)}>
                      {a.name}
                    </option>
                  ))}
                </optgroup>
              )}
              {dealers.length > 0 && (
                <optgroup label="딜러">
                  {dealers.map((a) => (
                    <option key={actorValue(a)} value={actorValue(a)}>
                      {a.name}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={monthInputId} className="text-xs font-medium text-slate-600">
              정산 월
            </label>
            <input
              id={monthInputId}
              type="month"
              value={month}
              onChange={handleMonthChange}
              className={controlClass}
            />
          </div>
          <button
            type="button"
            onClick={onRefresh}
            disabled={actor === null}
            aria-label="새로고침"
            title="새로고침"
            className="rounded border border-slate-300 bg-white p-1.5 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:text-slate-400"
          >
            <svg
              aria-hidden="true"
              focusable="false"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-5 w-5"
            >
              <path d="M21 12a9 9 0 1 1-2.64-6.36" />
              <path d="M21 3v6h-6" />
            </svg>
          </button>
        </div>
      </div>
    </header>
  );
}

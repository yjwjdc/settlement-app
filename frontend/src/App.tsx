import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

import type { Actor } from './api/client';
import { getUserMessage } from './api/errors';
import { fetchActors, type ActorOption } from './api/settlement';
import { AppHeader } from './components/AppHeader';
import { RatesView } from './features/rates/RatesView';
import { SettlementSummary } from './features/settlement/SettlementSummary';
import { loadStoredActor, storeActor } from './lib/actorStorage';
import { previousMonthKst, systemClock, type Clock } from './lib/month';

type TabId = 'summary' | 'rates';

const TABS: { id: TabId; label: string }[] = [
  { id: 'summary', label: '정산 요약' },
  { id: 'rates', label: '수수료율' },
];

type ActorsResult = { ok: true; actors: ActorOption[] } | { ok: false; error: unknown };

interface AppProps {
  /** Time source for the default month (KST previous month). Injected in tests. */
  now?: Clock;
}

function sameActor(a: Actor, b: Actor): boolean {
  return a.type === b.type && a.id === b.id;
}

function App({ now = systemClock }: AppProps) {
  const [actorsReload, setActorsReload] = useState(0);
  const [actorsLoaded, setActorsLoaded] = useState<{ key: number; result: ActorsResult } | null>(
    null,
  );
  const [selectedActor, setSelectedActor] = useState<Actor | null>(loadStoredActor);
  const [month, setMonth] = useState(() => previousMonthKst(now()));
  const [refreshToken, setRefreshToken] = useState(0);
  const [activeTab, setActiveTab] = useState<TabId>('summary');
  const tabRefs = useRef<Record<TabId, HTMLButtonElement | null>>({ summary: null, rates: null });

  useEffect(() => {
    const controller = new AbortController();
    fetchActors(controller.signal).then(
      (actors) => {
        if (controller.signal.aborted) return;
        setActorsLoaded({ key: actorsReload, result: { ok: true, actors } });
        // Drop a stored selection that no longer exists.
        const stored = loadStoredActor();
        if (stored && !actors.some((a) => sameActor(a, stored))) {
          storeActor(null);
          setSelectedActor(null);
        }
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          setActorsLoaded({ key: actorsReload, result: { ok: false, error } });
        }
      },
    );
    return () => controller.abort();
  }, [actorsReload]);

  const actorsResult = actorsLoaded?.key === actorsReload ? actorsLoaded.result : null;
  const actors = actorsResult?.ok ? actorsResult.actors : null;
  // Only an actor present in the server list is used for requests.
  const actor =
    actors && selectedActor && actors.some((a) => sameActor(a, selectedActor))
      ? selectedActor
      : null;

  function handleActorChange(next: Actor | null) {
    storeActor(next);
    setSelectedActor(next);
  }

  function selectTab(id: TabId) {
    setActiveTab(id);
    tabRefs.current[id]?.focus();
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let nextIndex: number | null = null;
    if (event.key === 'ArrowRight') nextIndex = (index + 1) % TABS.length;
    else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + TABS.length) % TABS.length;
    else if (event.key === 'Home') nextIndex = 0;
    else if (event.key === 'End') nextIndex = TABS.length - 1;
    const next = nextIndex === null ? undefined : TABS[nextIndex];
    if (!next) return;
    event.preventDefault();
    selectTab(next.id);
  }

  let tabContent;
  if (actorsResult === null) {
    tabContent = (
      <p role="status" className="py-8 text-center text-slate-600">
        사용자 목록을 불러오는 중입니다.
      </p>
    );
  } else if (!actorsResult.ok) {
    tabContent = (
      <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4">
        <p>{getUserMessage(actorsResult.error)}</p>
        <button
          type="button"
          onClick={() => setActorsReload((token) => token + 1)}
          className="mt-3 rounded border border-red-400 bg-white px-3 py-1.5 text-sm hover:bg-red-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
        >
          사용자 목록 다시 불러오기
        </button>
      </div>
    );
  } else if (actor === null) {
    tabContent = (
      <p className="py-8 text-center text-slate-600">
        {activeTab === 'summary'
          ? '사용자를 선택하면 정산 요약을 볼 수 있습니다.'
          : '사용자를 선택하면 수수료율을 볼 수 있습니다.'}
      </p>
    );
  } else if (activeTab === 'rates') {
    tabContent = (
      <RatesView
        key={`${actor.type}:${actor.id}`}
        actor={actor}
        month={month}
        refreshToken={refreshToken}
        actors={actorsResult.actors}
      />
    );
  } else {
    tabContent = (
      <SettlementSummary
        key={`${actor.type}:${actor.id}|${month}`}
        actor={actor}
        month={month}
        refreshToken={refreshToken}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <AppHeader
        actors={actors}
        actor={actor}
        onActorChange={handleActorChange}
        month={month}
        onMonthChange={setMonth}
        onRefresh={() => setRefreshToken((token) => token + 1)}
      />
      <main className="mx-auto max-w-6xl px-4 py-6">
        <div role="tablist" aria-label="화면" className="mb-4 flex gap-1 border-b border-slate-200">
          {TABS.map((tab, index) => {
            const selected = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[tab.id] = el;
                }}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${tab.id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                onKeyDown={(event) => handleTabKeyDown(event, index)}
                className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 ${
                  selected
                    ? 'border-blue-700 text-blue-800'
                    : 'border-transparent text-slate-600 hover:text-slate-900'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
        <section
          role="tabpanel"
          id={`panel-${activeTab}`}
          aria-labelledby={`tab-${activeTab}`}
          tabIndex={0}
          className="focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-600"
        >
          {tabContent}
        </section>
      </main>
    </div>
  );
}

export default App;

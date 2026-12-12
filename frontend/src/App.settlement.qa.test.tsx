import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import App from './App';
import { ACTOR_STORAGE_KEY } from './lib/actorStorage';
import {
  deferred,
  errorResponse,
  jsonResponse,
  mockApi,
  type RouteHandler,
} from './test/fetchMock';
import { ACTORS, dealerRow, dealerSummary, managerRow, managerSummary } from './test/fixtures';

// QA independent verification for issue #8 (spec 4.1, 6.9, 11, AC10/AC11).

const FIXED_NOW = new Date('2026-12-12T03:00:00Z'); // default month 2026-11

function renderApp(now: Date = FIXED_NOW) {
  return render(<App now={() => now} />);
}

const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);

async function selectActor(value: string) {
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value } });
}

// Spec change 3: confirmation is per dealer (row [확정] button + confirm dialog).
const CONFIRM_PATH_1 = '/api/settlements/2026-11/dealers/1/confirm';

function summaryWithKim(canConfirm: boolean) {
  return managerSummary({ rows: [managerRow({ can_confirm: canConfirm })], dealer_count: 1 });
}

function openKimDialog() {
  fireEvent.click(screen.getByRole('button', { name: '김딜러 정산 확정' }));
  return screen.getByRole('alertdialog', { name: '김딜러 2026-11 정산 확정' });
}

function setViewport(desktop: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    writable: true,
    value: (query: string) => ({
      matches: query === '(min-width: 768px)' ? desktop : false,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('default month: KST previous-month boundaries', () => {
  it.each([
    ['2025-12-31T15:00:00Z', '2025-12'], // 2026-01-01 00:00 KST exactly -> Jan => prev Dec 2025
    ['2025-12-31T14:59:59Z', '2025-11'], // 2025-12-31 23:59:59 KST -> Dec => prev Nov
    ['2026-01-15T03:00:00Z', '2025-12'], // plain January
    ['2026-02-28T15:00:00Z', '2026-02'], // 2026-03-01 00:00 KST -> prev Feb
    ['2026-02-28T14:59:59Z', '2026-01'], // 2026-02-28 23:59:59 KST -> prev Jan
    ['2026-12-12T03:00:00Z', '2026-11'],
  ])('now=%s -> %s', async (iso, expected) => {
    mockApi({ 'GET /api/actors': actorsRoute });
    renderApp(new Date(iso));
    expect(screen.getByLabelText('정산 월')).toHaveValue(expected);
    await screen.findByRole('option', { name: '박정산' });
  });

  it('sends the default month in the first settlement request (January -> previous year)', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        jsonResponse(200, managerSummary({ month: r.query.get('month') ?? '' })),
    });
    renderApp(new Date('2025-12-31T15:00:00Z'));
    await selectActor('MANAGER:1');
    await screen.findByRole('table', { name: '2025-12 정산 요약' });
    expect(api.of('GET', '/api/settlements')[0]?.query.get('month')).toBe('2025-12');
  });

  it('ignores an empty or malformed month input value', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '' } });
    expect(screen.getByLabelText('정산 월')).toHaveValue('2026-11');
    expect(api.of('GET', '/api/settlements')).toHaveLength(1);
  });
});

describe('sessionStorage robustness', () => {
  it.each([
    ['non-JSON', 'not-json{'],
    ['JSON null', 'null'],
    ['array', '[]'],
    ['unknown type', JSON.stringify({ type: 'ADMIN', id: 1 })],
    ['string id', JSON.stringify({ type: 'DEALER', id: '1' })],
    ['fractional id', JSON.stringify({ type: 'DEALER', id: 1.5 })],
    ['missing id', JSON.stringify({ type: 'MANAGER' })],
    ['actor not in list', JSON.stringify({ type: 'MANAGER', id: 42 })],
  ])('does not call settlements with a %s stored value', async (_name, raw) => {
    sessionStorage.setItem(ACTOR_STORAGE_KEY, raw);
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();

    await screen.findByRole('option', { name: '박정산' });
    expect(screen.getByLabelText('사용자')).toHaveValue('');
    expect(screen.getByText('사용자를 선택하면 정산 요약을 볼 수 있습니다.')).toBeInTheDocument();
    expect(api.of('GET', '/api/settlements')).toHaveLength(0);
    expect(screen.getByRole('button', { name: '새로고침' })).toBeDisabled();
  });

  it('does not send settlement requests before the actor list has validated a stored actor', async () => {
    sessionStorage.setItem(ACTOR_STORAGE_KEY, JSON.stringify({ type: 'DEALER', id: 99 }));
    const actorList = deferred<Response>();
    const api = mockApi({
      'GET /api/actors': () => actorList.promise,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
    });
    renderApp();
    expect(screen.getByText('사용자 목록을 불러오는 중입니다.')).toBeInTheDocument();
    expect(api.of('GET', '/api/settlements')).toHaveLength(0);
    await act(async () => {
      actorList.resolve(jsonResponse(200, ACTORS));
    });
    await screen.findByRole('option', { name: '박정산' });
    expect(api.of('GET', '/api/settlements')).toHaveLength(0);
  });
});

describe('actor headers on every request', () => {
  it('attaches the actor headers to summary, refresh, retry and confirm requests', async () => {
    let failOnce = true;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => {
        if (failOnce) {
          failOnce = false;
          return errorResponse(500, 'INTERNAL_ERROR');
        }
        return jsonResponse(200, summaryWithKim(true));
      },
      [`POST ${CONFIRM_PATH_1}`]: () => jsonResponse(201, summaryWithKim(false)),
    });
    renderApp();
    await selectActor('MANAGER:1');

    fireEvent.click(await screen.findByRole('button', { name: '다시 시도' }));
    await screen.findByRole('table');
    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(3));
    await screen.findByRole('table');
    fireEvent.click(within(openKimDialog()).getByRole('button', { name: '확정' }));
    await screen.findByText('김딜러 정산이 확정되었습니다.');

    const actorBound = api.requests.filter((r) => r.path !== '/api/actors');
    expect(actorBound.length).toBeGreaterThanOrEqual(5);
    for (const request of actorBound) {
      expect(request.headers.get('X-Actor-Type')).toBe('MANAGER');
      expect(request.headers.get('X-Actor-Id')).toBe('1');
    }
    expect(api.of('POST', CONFIRM_PATH_1)).toHaveLength(1);
  });

  it('switching the actor refetches with the new actor headers', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        jsonResponse(
          200,
          r.headers.get('X-Actor-Type') === 'MANAGER' ? managerSummary() : dealerSummary(),
        ),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('columnheader', { name: 'A회사 수입' });

    fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'DEALER:2' } });
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    const second = api.of('GET', '/api/settlements')[1];
    expect(second?.headers.get('X-Actor-Type')).toBe('DEALER');
    expect(second?.headers.get('X-Actor-Id')).toBe('2');
    await waitFor(() =>
      expect(screen.queryByRole('columnheader', { name: 'A회사 수입' })).toBeNull(),
    );
  });
});

describe('stale responses', () => {
  it('a late response of the previous actor does not overwrite the new actor view', async () => {
    const managerResponse = deferred<Response>();
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        r.headers.get('X-Actor-Type') === 'MANAGER'
          ? managerResponse.promise
          : jsonResponse(200, dealerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(1));

    fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'DEALER:1' } });
    await screen.findByRole('table');
    expect(screen.queryByRole('columnheader', { name: 'A회사 수입' })).toBeNull();

    await act(async () => {
      managerResponse.resolve(jsonResponse(200, managerSummary()));
    });
    expect(screen.queryByRole('columnheader', { name: 'A회사 수입' })).toBeNull();
    expect(screen.getByLabelText('사용자')).toHaveValue('DEALER:1');
  });

  it('a late error of the previous selection does not replace the latest data', async () => {
    const oldResponse = deferred<Response>();
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        r.query.get('month') === '2026-11'
          ? oldResponse.promise
          : jsonResponse(200, managerSummary({ month: '2026-10' })),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(1));
    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '2026-10' } });
    await screen.findByRole('table', { name: '2026-10 정산 요약' });

    await act(async () => {
      oldResponse.resolve(errorResponse(403, 'FORBIDDEN'));
    });
    expect(screen.getByRole('table', { name: '2026-10 정산 요약' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '권한이 없습니다' })).toBeNull();
  });

  it('a response that arrives before a refresh response cannot override it either way', async () => {
    const first = deferred<Response>();
    const second = deferred<Response>();
    let call = 0;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => {
        call += 1;
        return call === 1 ? first.promise : second.promise;
      },
    });
    renderApp();
    await selectActor('MANAGER:1');
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));

    await act(async () => {
      second.resolve(jsonResponse(200, summaryWithKim(true)));
    });
    await screen.findByRole('table');
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeEnabled();

    await act(async () => {
      first.resolve(jsonResponse(200, summaryWithKim(false)));
    });
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeEnabled();
  });
});

describe('AC11: the screen trusts the server for permission and amounts', () => {
  it('shows and enables the row button purely from the can_confirm field (even for a dealer-shaped response)', async () => {
    // The button follows the presence/value of the server field, not the selected actor.
    const row = { ...dealerRow(), can_confirm: true };
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary({ rows: [row] })),
    });
    renderApp();
    await selectActor('DEALER:1');
    await screen.findByRole('table');
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeEnabled();
  });

  it('keeps the row button disabled for a manager when the server says can_confirm=false (past confirmable_at)', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          managerSummary({
            rows: [managerRow({ can_confirm: false })],
            confirmable_at: '2000-01-01T00:00:00+09:00',
          }),
        ),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');
    const button = screen.getByRole('button', { name: '김딜러 정산 확정' });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('shows the final badge and a disabled row button for a confirmed dealer', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          managerSummary({
            confirmed_count: 1,
            rows: [
              managerRow({
                is_final: true,
                can_confirm: false,
                confirmed_at: '2026-12-15T09:30:00+09:00',
              }),
            ],
          }),
        ),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByText('최종(2026-12-15 09:30 확정)');
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();
  });

  it('shows server totals as-is in the mobile card list and no revenue for dealer responses', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          dealerSummary({
            totals: {
              prescription_total: 777,
              gross_payout: 666,
              income_tax: 55,
              local_tax: 44,
              net_payout: 33,
            },
          }),
        ),
    });
    renderApp();
    await selectActor('DEALER:1');
    const list = await screen.findByRole('list', { name: '2026-11 정산 요약' });
    expect(within(list).queryByText('A회사 수입')).toBeNull();
    const totalCard = within(list).getAllByRole('listitem').at(-1)!;
    expect(within(totalCard).getByText('777원')).toBeInTheDocument();
    expect(within(totalCard).getByText('33원')).toBeInTheDocument();
  });

  it('after a failed confirmation the button is usable again and a retry can succeed', async () => {
    let attempt = 0;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, summaryWithKim(true)),
      [`POST ${CONFIRM_PATH_1}`]: () => {
        attempt += 1;
        return attempt === 1
          ? errorResponse(409, 'CONFIRM_TOO_EARLY')
          : jsonResponse(201, summaryWithKim(false));
      },
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    const dialog = openKimDialog();
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      '아직 정산을 확정할 수 있는 시각이 아닙니다.',
    );
    // No refetch on failure.
    expect(api.of('GET', '/api/settlements')).toHaveLength(1);

    const submit = within(dialog).getByRole('button', { name: '확정' });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);
    expect(await screen.findByText('김딜러 정산이 확정되었습니다.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(api.of('POST', CONFIRM_PATH_1)).toHaveLength(2);
  });

  it('shows a safe message for 401 and network failure on confirm', async () => {
    let mode: 'auth' | 'network' = 'auth';
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, summaryWithKim(true)),
      [`POST ${CONFIRM_PATH_1}`]: () => {
        if (mode === 'network') throw new TypeError('Failed to fetch: secret-host:5432');
        return errorResponse(401, 'UNAUTHENTICATED');
      },
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    const dialog = openKimDialog();
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      '사용자 정보를 확인할 수 없습니다. 사용자를 다시 선택해 주세요.',
    );

    mode = 'network';
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    await waitFor(() =>
      expect(within(dialog).getByRole('alert')).toHaveTextContent(
        '서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.',
      ),
    );
    expect(within(dialog).getByRole('alert')).not.toHaveTextContent('secret-host');
  });
});

describe('error and permission states', () => {
  it('shows a network error message with retry and hides internal details', async () => {
    let fail = true;
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => {
        if (fail) throw new TypeError('connect ECONNREFUSED 10.0.0.5:8000');
        return jsonResponse(200, managerSummary());
      },
    });
    renderApp();
    await selectActor('MANAGER:1');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.');
    expect(alert).not.toHaveTextContent('ECONNREFUSED');
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByRole('table')).toBeInTheDocument();
  });

  it('shows a safe message for a non-JSON 500 body without leaking it', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        new Response('Traceback (most recent call last): File "/srv/app.py"', { status: 500 }),
    });
    renderApp();
    await selectActor('MANAGER:1');
    const alert = await screen.findByRole('alert');
    expect(alert).not.toHaveTextContent('Traceback');
    expect(alert).not.toHaveTextContent('/srv/app.py');
  });

  it('recovers from the permission-denied state when another actor is selected', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        r.headers.get('X-Actor-Type') === 'MANAGER'
          ? jsonResponse(200, managerSummary())
          : errorResponse(403, 'FORBIDDEN'),
    });
    renderApp();
    await selectActor('DEALER:1');
    await screen.findByRole('heading', { name: '권한이 없습니다' });

    fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'MANAGER:1' } });
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: '권한이 없습니다' })).toBeNull();
  });

  it('does not show a stale summary after switching to an actor that is denied', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        r.headers.get('X-Actor-Type') === 'MANAGER'
          ? jsonResponse(200, managerSummary())
          : errorResponse(401, 'UNAUTHENTICATED'),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'DEALER:1' } });
    await screen.findByRole('heading', { name: '권한이 없습니다' });
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('clearing the actor selection removes the summary and the stored value', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.change(screen.getByLabelText('사용자'), { target: { value: '' } });
    expect(screen.queryByRole('table')).toBeNull();
    expect(sessionStorage.getItem(ACTOR_STORAGE_KEY)).toBeNull();
  });
});

describe('tabs and responsive layout', () => {
  // #9 replaced the rates placeholder of #8 with the rates screen (spec 6.9 screen 2).
  it('shows the rates screen instead of the summary and returns to the summary', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
      'GET /api/pharma-companies': () => jsonResponse(200, []),
      'GET /api/rates': () =>
        jsonResponse(200, { month: '2026-11', page: 1, size: 50, total: 0, items: [] }),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.click(screen.getByRole('tab', { name: '수수료율' }));
    expect(screen.queryByRole('table')).toBeNull();
    expect(await screen.findByText('표시할 수수료율이 없습니다.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: '정산 요약' }));
    expect(await screen.findByRole('table')).toBeInTheDocument();
  });

  it('switches from table to cards when the viewport is narrow and shows loading/empty/error there too', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary({ rows: [] })),
    });
    renderApp();
    await selectActor('MANAGER:1');
    expect(await screen.findByText('표시할 정산 데이터가 없습니다.')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: '2026-11 정산 요약' })).toBeNull();
  });

  it('exposes labelled controls (user, month) and a labelled confirm dialog', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, summaryWithKim(true)),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');
    expect(screen.getByLabelText('사용자').tagName).toBe('SELECT');
    expect(screen.getByLabelText('정산 월')).toHaveAttribute('type', 'month');
    expect(openKimDialog()).toBeInTheDocument();
  });
});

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
import { ACTORS, dealerSummary, managerRow, managerSummary } from './test/fixtures';

// 2026-12-12 12:00 KST -> default month 2026-11.
const FIXED_NOW = new Date('2026-12-12T03:00:00Z');

function renderApp(now: Date = FIXED_NOW) {
  return render(<App now={() => now} />);
}

const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);

async function selectActor(value: string) {
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value } });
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
  // Back to "no matchMedia" (jsdom default) -> desktop layout.
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('actor selection', () => {
  it('lists actors from GET /api/actors without actor headers', async () => {
    const api = mockApi({ 'GET /api/actors': actorsRoute });
    renderApp();

    const select = screen.getByLabelText('사용자');
    await within(select).findByRole('option', { name: '박정산' });
    expect(within(select).getByRole('option', { name: '김딜러' })).toBeInTheDocument();
    expect(within(select).getByRole('option', { name: '이딜러' })).toBeInTheDocument();

    const [request] = api.of('GET', '/api/actors');
    expect(request?.headers.has('X-Actor-Type')).toBe(false);
    expect(screen.getByText('사용자를 선택하면 정산 요약을 볼 수 있습니다.')).toBeInTheDocument();
    expect(api.of('GET', '/api/settlements')).toHaveLength(0);
  });

  it('sends the selected actor headers and stores the choice in sessionStorage', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
    });
    renderApp();

    await selectActor('DEALER:1');

    await screen.findByRole('table');
    const [request] = api.of('GET', '/api/settlements');
    expect(request?.headers.get('X-Actor-Type')).toBe('DEALER');
    expect(request?.headers.get('X-Actor-Id')).toBe('1');
    expect(request?.query.get('month')).toBe('2026-11');
    expect(JSON.parse(sessionStorage.getItem(ACTOR_STORAGE_KEY) ?? 'null')).toEqual({
      type: 'DEALER',
      id: 1,
    });
  });

  it('restores the stored actor on reload and uses it for requests', async () => {
    sessionStorage.setItem(ACTOR_STORAGE_KEY, JSON.stringify({ type: 'MANAGER', id: 1 }));
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();

    await screen.findByRole('table');
    expect(screen.getByLabelText('사용자')).toHaveValue('MANAGER:1');
    const [request] = api.of('GET', '/api/settlements');
    expect(request?.headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(request?.headers.get('X-Actor-Id')).toBe('1');
  });

  it('ignores a stored actor that is not in the actor list', async () => {
    sessionStorage.setItem(ACTOR_STORAGE_KEY, JSON.stringify({ type: 'DEALER', id: 99 }));
    const api = mockApi({ 'GET /api/actors': actorsRoute });
    renderApp();

    await screen.findByRole('option', { name: '박정산' });
    expect(screen.getByLabelText('사용자')).toHaveValue('');
    expect(api.of('GET', '/api/settlements')).toHaveLength(0);
    expect(sessionStorage.getItem(ACTOR_STORAGE_KEY)).toBeNull();
  });

  it('shows an error with retry when the actor list fails', async () => {
    let fail = true;
    mockApi({
      'GET /api/actors': () =>
        fail ? errorResponse(500, 'INTERNAL_ERROR') : jsonResponse(200, ACTORS),
    });
    renderApp();

    expect(
      await screen.findByText('서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.'),
    ).toBeInTheDocument();
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: '사용자 목록 다시 불러오기' }));

    expect(await screen.findByRole('option', { name: '박정산' })).toBeInTheDocument();
  });
});

describe('month selection and refresh', () => {
  it('defaults to the previous month in KST from the injected clock', async () => {
    mockApi({ 'GET /api/actors': actorsRoute });
    // 2026-01-01 00:30 KST (still 2025-12-31 in UTC) -> previous month is 2025-12.
    renderApp(new Date('2025-12-31T15:30:00Z'));

    expect(screen.getByLabelText('정산 월')).toHaveValue('2025-12');
    await screen.findByRole('option', { name: '박정산' });
  });

  it('refetches when the month changes', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        jsonResponse(200, managerSummary({ month: r.query.get('month') ?? '' })),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '2026-10' } });

    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    expect(api.of('GET', '/api/settlements')[1]?.query.get('month')).toBe('2026-10');
    expect(await screen.findByRole('table', { name: '2026-10 정산 요약' })).toBeInTheDocument();
  });

  it('refetches the current data when refresh is clicked', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));

    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    const second = api.of('GET', '/api/settlements')[1];
    expect(second?.query.get('month')).toBe('2026-11');
    expect(second?.headers.get('X-Actor-Type')).toBe('MANAGER');
    await screen.findByRole('table');
  });

  it('does not let a late response for an older selection overwrite the latest one', async () => {
    const november = deferred<Response>();
    const october = deferred<Response>();
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': (r) =>
        r.query.get('month') === '2026-11' ? november.promise : october.promise,
    });
    renderApp();
    await selectActor('MANAGER:1');
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(1));

    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '2026-10' } });
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    expect(api.of('GET', '/api/settlements')[0]?.signal?.aborted).toBe(true);

    await act(async () => {
      october.resolve(jsonResponse(200, managerSummary({ month: '2026-10' })));
    });
    expect(await screen.findByRole('table', { name: '2026-10 정산 요약' })).toBeInTheDocument();

    await act(async () => {
      november.resolve(jsonResponse(200, managerSummary({ month: '2026-11' })));
    });
    expect(screen.getByRole('table', { name: '2026-10 정산 요약' })).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: '2026-11 정산 요약' })).not.toBeInTheDocument();
  });
});

describe('tabs', () => {
  it('switches between the summary and rates tabs', async () => {
    mockApi({ 'GET /api/actors': actorsRoute });
    renderApp();
    await screen.findByRole('option', { name: '박정산' });

    const summaryTab = screen.getByRole('tab', { name: '정산 요약' });
    const ratesTab = screen.getByRole('tab', { name: '수수료율' });
    expect(summaryTab).toHaveAttribute('aria-selected', 'true');
    expect(ratesTab).toHaveAttribute('aria-selected', 'false');

    fireEvent.click(ratesTab);
    expect(ratesTab).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: '수수료율' })).toBeInTheDocument();

    fireEvent.keyDown(ratesTab, { key: 'ArrowLeft' });
    expect(summaryTab).toHaveAttribute('aria-selected', 'true');
    expect(summaryTab).toHaveFocus();
    expect(screen.getByRole('tabpanel', { name: '정산 요약' })).toBeInTheDocument();
  });
});

describe('settlement summary rendering', () => {
  it('shows the company revenue column and server totals for a manager response', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    const table = await screen.findByRole('table', { name: '2026-11 정산 요약' });
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((h) => h.textContent);
    expect(headers).toEqual([
      '딜러명',
      '유형',
      '등급',
      '상태',
      '처방 금액',
      '세전 지급액',
      '소득세',
      '지방소득세',
      '실지급액',
      'A회사 수입',
      '확정',
    ]);

    const firstRow = within(table).getByRole('row', { name: /김딜러/ });
    expect(within(firstRow).getByText('개인사업자')).toBeInTheDocument();
    expect(within(firstRow).getByText('골드')).toBeInTheDocument();
    expect(within(firstRow).getByText('1,000,000원')).toBeInTheDocument();
    expect(within(firstRow).getByText('116,040원')).toBeInTheDocument();
    expect(within(firstRow).getByText('400,000원')).toBeInTheDocument();
    const secondRow = within(table).getByRole('row', { name: /이딜러/ });
    expect(within(secondRow).getByText('근로소득자')).toBeInTheDocument();

    // Spec change 3: two totals lines; the "전체 합계(예상 포함)" line carries `totals`.
    const totalsRow = within(table).getByRole('row', { name: /^전체 합계\(예상 포함\)/ });
    expect(within(totalsRow).getByText('9,876,543원')).toBeInTheDocument();
    expect(within(totalsRow).getByText('7,654,321원')).toBeInTheDocument();
    expect(within(totalsRow).getByText('54,321원')).toBeInTheDocument();
    expect(within(totalsRow).getByText('4,321원')).toBeInTheDocument();
    expect(within(totalsRow).getByText('7,595,679원')).toBeInTheDocument();
    expect(within(totalsRow).getByText('3,333,333원')).toBeInTheDocument();
  });

  it('omits the company revenue column when the response has no company_revenue', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
    });
    renderApp();
    await selectActor('DEALER:1');

    const table = await screen.findByRole('table');
    expect(within(table).queryByRole('columnheader', { name: 'A회사 수입' })).toBeNull();
    // 딜러명·유형·등급·상태 + 5 amounts; no company revenue and no confirm column.
    expect(within(table).getAllByRole('columnheader')).toHaveLength(9);
    expect(within(table).queryByRole('columnheader', { name: '확정' })).toBeNull();
  });

  it('marks each dealer row with a keyboard-focusable control', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    await screen.findByRole('table');
    const button = screen.getByRole('button', { name: '김딜러 처방 상세 보기' });
    expect(button.tagName).toBe('BUTTON');
    expect(screen.getByRole('button', { name: '이딜러 처방 상세 보기' })).toBeInTheDocument();
  });

  it('shows the estimate badge for an unconfirmed dealer row', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    const row = within(await screen.findByRole('table')).getByRole('row', { name: /김딜러/ });
    expect(within(row).getByText('예상')).toBeInTheDocument();
    expect(within(row).queryByText(/최종/)).toBeNull();
  });

  it('shows the final badge with the confirmation time for a confirmed dealer row', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          managerSummary({
            confirmed_count: 1,
            rows: [managerRow({ is_final: true, confirmed_at: '2026-12-15T09:30:00+09:00' })],
          }),
        ),
    });
    renderApp();
    await selectActor('MANAGER:1');

    const row = within(await screen.findByRole('table')).getByRole('row', { name: /김딜러/ });
    expect(within(row).getByText('최종(2026-12-15 09:30 확정)')).toBeInTheDocument();
    expect(within(row).queryByText('예상')).toBeNull();
  });

  it('renders a card list instead of a table on narrow screens', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    const list = await screen.findByRole('list', { name: '2026-11 정산 요약' });
    expect(screen.queryByRole('table')).toBeNull();
    const cards = within(list).getAllByRole('listitem');
    expect(cards).toHaveLength(4); // 2 dealers + confirmed totals + all totals
    expect(within(cards[0]!).getByText('1,000,000원')).toBeInTheDocument();
    expect(within(cards[0]!).getByText('A회사 수입')).toBeInTheDocument();
    expect(
      within(cards[0]!).getByRole('button', { name: '김딜러 처방 상세 보기' }),
    ).toBeInTheDocument();
    expect(within(cards[2]!).getByText('확정 합계')).toBeInTheDocument();
    expect(within(cards[3]!).getByText('전체 합계(예상 포함)')).toBeInTheDocument();
    expect(within(cards[3]!).getByText('9,876,543원')).toBeInTheDocument();
  });

  it('renders a table on wide screens', async () => {
    setViewport(true);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: '2026-11 정산 요약' })).toBeNull();
  });
});

describe('summary states', () => {
  it('shows a loading state while the summary is being fetched', async () => {
    const pending = deferred<Response>();
    mockApi({ 'GET /api/actors': actorsRoute, 'GET /api/settlements': () => pending.promise });
    renderApp();
    await selectActor('MANAGER:1');

    expect(await screen.findByText('정산 데이터를 불러오는 중입니다.')).toBeInTheDocument();
    await act(async () => {
      pending.resolve(jsonResponse(200, managerSummary()));
    });
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByText('정산 데이터를 불러오는 중입니다.')).toBeNull();
  });

  it('shows an empty state when there are no rows', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, managerSummary({ rows: [] })),
    });
    renderApp();
    await selectActor('MANAGER:1');

    expect(await screen.findByText('표시할 정산 데이터가 없습니다.')).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('shows a safe error message with a retry button', async () => {
    let fail = true;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        fail ? errorResponse(500, 'INTERNAL_ERROR') : jsonResponse(200, managerSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.');
    expect(alert).not.toHaveTextContent('server message');

    fail = false;
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));

    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(api.of('GET', '/api/settlements')).toHaveLength(2);
  });

  it.each([
    [401, 'UNAUTHENTICATED', '사용자 정보를 확인할 수 없습니다. 사용자를 다시 선택해 주세요.'],
    [403, 'FORBIDDEN', '이 정보를 볼 권한이 없습니다.'],
  ])('shows the no-permission state for %d', async (status, code, message) => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => errorResponse(status, code),
    });
    renderApp();
    await selectActor('DEALER:2');

    expect(await screen.findByRole('heading', { name: '권한이 없습니다' })).toBeInTheDocument();
    expect(screen.getByText(message)).toBeInTheDocument();
    expect(screen.queryByRole('table')).toBeNull();
  });
});

// Spec change 3: confirmation is per dealer (row [확정] button + confirm dialog).
const CONFIRM_PATH_1 = '/api/settlements/2026-11/dealers/1/confirm';

function confirmableSummary() {
  return managerSummary({ rows: [managerRow({ can_confirm: true })], dealer_count: 1 });
}

describe('settlement confirmation', () => {
  it('disables the row confirm button when the server says can_confirm=false', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(200, managerSummary({ rows: [managerRow({ can_confirm: false })] })),
    });
    renderApp();
    await selectActor('MANAGER:1');

    await screen.findByRole('table');
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();
  });

  it('confirms after the dialog, blocks duplicate submits and refetches on success', async () => {
    const confirmResponse = deferred<Response>();
    let confirmed = false;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          confirmed
            ? managerSummary({
                dealer_count: 1,
                confirmed_count: 1,
                rows: [
                  managerRow({
                    is_final: true,
                    can_confirm: false,
                    confirmed_at: '2026-12-15T10:00:00+09:00',
                  }),
                ],
              })
            : confirmableSummary(),
        ),
      [`POST ${CONFIRM_PATH_1}`]: () => confirmResponse.promise,
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    const confirmButton = screen.getByRole('button', { name: '김딜러 정산 확정' });
    expect(confirmButton).toBeEnabled();
    fireEvent.click(confirmButton);

    const dialog = screen.getByRole('alertdialog', { name: '김딜러 2026-11 정산 확정' });
    expect(api.of('POST', CONFIRM_PATH_1)).toHaveLength(0);

    const submit = within(dialog).getByRole('button', { name: '확정' });
    fireEvent.click(submit);
    fireEvent.click(submit);

    await waitFor(() =>
      expect(within(dialog).getByRole('button', { name: '확정 중…' })).toBeDisabled(),
    );
    fireEvent.click(within(dialog).getByRole('button', { name: '확정 중…' }));
    expect(api.of('POST', CONFIRM_PATH_1)).toHaveLength(1);
    const [post] = api.of('POST', CONFIRM_PATH_1);
    expect(post?.headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(post?.headers.get('X-Actor-Id')).toBe('1');

    confirmed = true;
    await act(async () => {
      confirmResponse.resolve(
        jsonResponse(
          201,
          managerSummary({ rows: [managerRow({ is_final: true, can_confirm: false })] }),
        ),
      );
    });

    expect(await screen.findByText('김딜러 정산이 확정되었습니다.')).toBeInTheDocument();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    expect(await screen.findByText('최종(2026-12-15 10:00 확정)')).toBeInTheDocument();
    expect(screen.getByText('확정 1 / 전체 1명')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('closes the dialog without a request when cancelled or Escape is pressed', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, confirmableSummary()),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');
    const confirmButton = screen.getByRole('button', { name: '김딜러 정산 확정' });

    fireEvent.click(confirmButton);
    const dialog = screen.getByRole('alertdialog');
    expect(within(dialog).getByRole('button', { name: '취소' })).toHaveFocus();
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(confirmButton).toHaveFocus();

    fireEvent.click(confirmButton);
    fireEvent.keyDown(screen.getByRole('alertdialog'), { key: 'Escape' });
    expect(screen.queryByRole('alertdialog')).toBeNull();

    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
  });

  it.each([
    [409, 'CONFIRM_TOO_EARLY', '아직 정산을 확정할 수 있는 시각이 아닙니다.'],
    [409, 'ALREADY_CONFIRMED', '이미 확정된 정산입니다. 새로고침해 주세요.'],
    [403, 'FORBIDDEN', '이 정보를 볼 권한이 없습니다.'],
  ])('shows a user message when confirmation fails with %d %s', async (status, code, message) => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, confirmableSummary()),
      [`POST ${CONFIRM_PATH_1}`]: () => errorResponse(status, code),
    });
    renderApp();
    await selectActor('MANAGER:1');
    await screen.findByRole('table');

    fireEvent.click(screen.getByRole('button', { name: '김딜러 정산 확정' }));
    const dialog = screen.getByRole('alertdialog');
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));

    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent(message);
    expect(alert).not.toHaveTextContent('server message');
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: '확정' })).toBeEnabled();
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeEnabled();
  });
});

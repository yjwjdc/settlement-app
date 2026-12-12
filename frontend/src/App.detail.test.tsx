import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import App from './App';
import {
  deferred,
  errorResponse,
  jsonResponse,
  mockApi,
  type RouteHandler,
} from './test/fetchMock';
import {
  ACTORS,
  LINES_ALL_STATUSES,
  dealerSummary,
  linesPage,
  managerSummary,
  settlementLine,
} from './test/fixtures';

// 2026-12-12 12:00 KST -> default month 2026-11.
const FIXED_NOW = new Date('2026-12-12T03:00:00Z');

const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);
const managerRoute: RouteHandler = () => jsonResponse(200, managerSummary());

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

async function openSummary(actorValue = 'MANAGER:1') {
  render(<App now={() => FIXED_NOW} />);
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value: actorValue } });
  await screen.findByRole('button', { name: /김딜러 처방 상세 보기/ });
}

function clickDealerRow(name = '김딜러') {
  const button = screen.getByRole('button', { name: `${name} 처방 상세 보기` });
  // Click a non-button cell of the row: the whole row opens the detail.
  const row = button.closest('tr, li');
  if (!row) throw new Error('dealer row not found');
  const cell = within(row as HTMLElement).getAllByText(/원$/)[0];
  if (!cell) throw new Error('amount cell not found');
  fireEvent.click(cell);
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('opening the prescription detail modal', () => {
  it('opens on a row click and requests the lines of that dealer and month', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    clickDealerRow('이딜러');

    const dialog = screen.getByRole('dialog', { name: '이딜러 처방 상세' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    await within(dialog).findByRole('table');
    const [request] = api.of('GET', '/api/settlements/lines');
    expect(request?.query.get('dealer_id')).toBe('2');
    expect(request?.query.get('month')).toBe('2026-11');
    expect(request?.query.get('page')).toBe('1');
    expect(request?.query.has('status')).toBe(false);
    expect(request?.headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(request?.headers.get('X-Actor-Id')).toBe('1');
  });

  it.each([['Enter'], [' ']])('opens with the %j key on the dealer control', async (key) => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    fireEvent.keyDown(screen.getByRole('button', { name: '김딜러 처방 상세 보기' }), { key });

    expect(screen.getByRole('dialog', { name: '김딜러 처방 상세' })).toBeInTheDocument();
    await waitFor(() => expect(api.of('GET', '/api/settlements/lines')).toHaveLength(1));
    expect(api.of('GET', '/api/settlements/lines')[0]?.query.get('dealer_id')).toBe('1');
  });

  it('lets a dealer actor open their own detail', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary('DEALER:1');

    clickDealerRow('김딜러');

    await within(screen.getByRole('dialog', { name: '김딜러 처방 상세' })).findByRole('table');
    const [request] = api.of('GET', '/api/settlements/lines');
    expect(request?.query.get('dealer_id')).toBe('1');
    expect(request?.headers.get('X-Actor-Type')).toBe('DEALER');
  });
});

describe('detail rendering', () => {
  it('shows the columns, formatted server values, status names and "-" for null rates', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () =>
        jsonResponse(200, linesPage({ total: 5, items: LINES_ALL_STATUSES })),
    });
    await openSummary();
    clickDealerRow();

    const dialog = screen.getByRole('dialog', { name: '김딜러 처방 상세' });
    const table = await within(dialog).findByRole('table');
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((h) => h.textContent),
    ).toEqual([
      '처방일',
      '제출일',
      '제약사',
      '상품',
      '병원',
      '수량',
      '단가',
      '처방 금액',
      '적용률',
      '지급액',
      '상태',
    ]);

    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(5);
    const statusTexts = rows.map((row) => within(row).getAllByRole('cell').at(-1)?.textContent);
    expect(statusTexts).toEqual(['승인 아님', '다른 처방월', '수수료율 없음', '소액 기준', '지급']);

    // AC13: the other-month line is shown with 0 won and no rate, as the server says.
    const otherMonth = rows[1];
    if (!otherMonth) throw new Error('missing row');
    const cells = within(otherMonth)
      .getAllByRole('cell')
      .map((c) => c.textContent);
    expect(cells).toEqual([
      '2026-10-28',
      '2026-11-02',
      '한빛제약',
      '한빛정',
      '부산병원',
      '1,200',
      '1,000원',
      '1,200,000원',
      '-',
      '0원',
      '다른 처방월',
    ]);

    const paid = rows[4];
    if (!paid) throw new Error('missing row');
    expect(within(paid).getByText('12.50%')).toBeInTheDocument();
    expect(within(paid).getByText('150,000원')).toBeInTheDocument();
    expect(within(rows[3] as HTMLElement).getByText('9.00%')).toBeInTheDocument();
  });

  it('shows the estimate or final badge from is_final', async () => {
    let final = false;
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage({ is_final: final })),
    });
    await openSummary();
    clickDealerRow();

    const dialog = screen.getByRole('dialog');
    expect(await within(dialog).findByText('예상')).toBeInTheDocument();

    final = true;
    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));
    expect(await within(dialog).findByText('최종')).toBeInTheDocument();
    expect(within(dialog).queryByText('예상')).toBeNull();
  });
});

describe('detail filter, pagination and refresh', () => {
  it('refetches with the status filter and resets to page 1', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': (r) =>
        jsonResponse(200, linesPage({ page: Number(r.query.get('page')), size: 50, total: 120 })),
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');
    await within(dialog).findByText('1 / 3 페이지');

    expect(within(dialog).getByRole('button', { name: '이전 페이지' })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('2 / 3 페이지');
    expect(api.of('GET', '/api/settlements/lines').at(-1)?.query.get('page')).toBe('2');

    fireEvent.change(within(dialog).getByLabelText('상태'), {
      target: { value: 'OTHER_MONTH' },
    });
    await within(dialog).findByText('1 / 3 페이지');
    const last = api.of('GET', '/api/settlements/lines').at(-1);
    expect(last?.query.get('status')).toBe('OTHER_MONTH');
    expect(last?.query.get('page')).toBe('1');
    expect(last?.query.get('dealer_id')).toBe('1');

    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    fireEvent.click(await within(dialog).findByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('3 / 3 페이지');
    expect(within(dialog).getByRole('button', { name: '다음 페이지' })).toBeDisabled();
  });

  it('offers every status as a filter option', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();
    clickDealerRow();

    const select = within(screen.getByRole('dialog')).getByLabelText('상태');
    expect(
      within(select)
        .getAllByRole('option')
        .map((o) => [o.getAttribute('value'), o.textContent]),
    ).toEqual([
      ['', '전체'],
      ['NOT_APPROVED', '승인 아님'],
      ['OTHER_MONTH', '다른 처방월'],
      ['NO_RATE', '수수료율 없음'],
      ['BELOW_MINIMUM', '소액 기준'],
      ['PAID', '지급'],
    ]);
  });

  it('ignores a late response of a previous filter', async () => {
    const first = deferred<Response>();
    const second = deferred<Response>();
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': (r) =>
        r.query.get('status') === 'PAID' ? second.promise : first.promise,
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');
    await waitFor(() => expect(api.of('GET', '/api/settlements/lines')).toHaveLength(1));

    fireEvent.change(within(dialog).getByLabelText('상태'), { target: { value: 'PAID' } });
    await waitFor(() => expect(api.of('GET', '/api/settlements/lines')).toHaveLength(2));
    expect(api.of('GET', '/api/settlements/lines')[0]?.signal?.aborted).toBe(true);

    await act(async () => {
      second.resolve(
        jsonResponse(200, linesPage({ items: [settlementLine({ hospital_name: '최신병원' })] })),
      );
    });
    expect(await within(dialog).findByText('최신병원')).toBeInTheDocument();

    await act(async () => {
      first.resolve(
        jsonResponse(200, linesPage({ items: [settlementLine({ hospital_name: '옛병원' })] })),
      );
    });
    expect(within(dialog).getByText('최신병원')).toBeInTheDocument();
    expect(within(dialog).queryByText('옛병원')).toBeNull();
  });

  it('refetches the open modal data when the common refresh is clicked', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();
    clickDealerRow();
    await within(screen.getByRole('dialog')).findByRole('table');

    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));

    await waitFor(() => expect(api.of('GET', '/api/settlements/lines')).toHaveLength(2));
    expect(api.of('GET', '/api/settlements/lines')[1]?.query.get('dealer_id')).toBe('1');
    expect(screen.getByRole('dialog', { name: '김딜러 처방 상세' })).toBeInTheDocument();
    await within(screen.getByRole('dialog')).findByRole('table');
  });
});

describe('detail modal keyboard and focus', () => {
  it('moves focus into the modal, traps Tab, closes on Escape and returns focus to the row', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage({ total: 120 })),
    });
    await openSummary();
    const trigger = screen.getByRole('button', { name: '이딜러 처방 상세 보기' });
    trigger.focus();
    fireEvent.keyDown(trigger, { key: 'Enter' });

    const dialog = screen.getByRole('dialog', { name: '이딜러 처방 상세' });
    expect(dialog.contains(document.activeElement)).toBe(true);
    await within(dialog).findByRole('table');

    const closeButton = within(dialog).getByRole('button', { name: '닫기' });
    const nextPage = within(dialog).getByRole('button', { name: '다음 페이지' });
    // Tab from the last focusable element wraps to the first, Shift+Tab the other way.
    nextPage.focus();
    fireEvent.keyDown(nextPage, { key: 'Tab' });
    expect(closeButton).toHaveFocus();
    fireEvent.keyDown(closeButton, { key: 'Tab', shiftKey: true });
    expect(nextPage).toHaveFocus();

    fireEvent.keyDown(nextPage, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: '이딜러 처방 상세 보기' })).toHaveFocus();
  });

  it('closes with the close button and returns focus to the dealer control of that row', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();
    clickDealerRow('김딜러');

    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: '닫기' }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: '김딜러 처방 상세 보기' })).toHaveFocus();
  });
});

describe('detail states', () => {
  it('shows a loading state, then the data', async () => {
    const pending = deferred<Response>();
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => pending.promise,
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');

    expect(within(dialog).getByText('처방 건을 불러오는 중입니다.')).toBeInTheDocument();
    await act(async () => {
      pending.resolve(jsonResponse(200, linesPage()));
    });
    expect(await within(dialog).findByRole('table')).toBeInTheDocument();
    expect(within(dialog).queryByText('처방 건을 불러오는 중입니다.')).toBeNull();
  });

  it('shows an empty state', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage({ total: 0, items: [] })),
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');

    expect(await within(dialog).findByText('표시할 처방 건이 없습니다.')).toBeInTheDocument();
    expect(within(dialog).queryByRole('table')).toBeNull();
  });

  it('shows a safe error with retry', async () => {
    let fail = true;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () =>
        fail ? errorResponse(500, 'INTERNAL_ERROR') : jsonResponse(200, linesPage()),
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');

    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent('서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.');
    expect(alert).not.toHaveTextContent('server message');

    fail = false;
    fireEvent.click(within(dialog).getByRole('button', { name: '다시 시도' }));
    expect(await within(dialog).findByRole('table')).toBeInTheDocument();
    expect(api.of('GET', '/api/settlements/lines')).toHaveLength(2);
  });

  it.each([
    [401, 'UNAUTHENTICATED', '사용자 정보를 확인할 수 없습니다. 사용자를 다시 선택해 주세요.'],
    [403, 'FORBIDDEN', '이 정보를 볼 권한이 없습니다.'],
  ])('shows the no-permission state for %d', async (status, code, message) => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => errorResponse(status, code),
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog');

    expect(
      await within(dialog).findByRole('heading', { name: '권한이 없습니다' }),
    ).toBeInTheDocument();
    expect(within(dialog).getByText(message)).toBeInTheDocument();
    expect(within(dialog).queryByRole('table')).toBeNull();
  });
});

describe('detail responsive layout', () => {
  it('renders the lines as a card list on narrow screens', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () =>
        jsonResponse(200, linesPage({ total: 5, items: LINES_ALL_STATUSES })),
    });
    await openSummary();
    clickDealerRow();
    const dialog = screen.getByRole('dialog', { name: '김딜러 처방 상세' });

    const list = await within(dialog).findByRole('list', { name: '김딜러 2026-11 처방 건' });
    expect(within(dialog).queryByRole('table')).toBeNull();
    const cards = within(list).getAllByRole('listitem');
    expect(cards).toHaveLength(5);
    const otherMonth = cards[1] as HTMLElement;
    expect(within(otherMonth).getByText('다른 처방월')).toBeInTheDocument();
    expect(within(otherMonth).getByText('0원')).toBeInTheDocument();
    expect(within(otherMonth).getByText('-')).toBeInTheDocument();
  });
});

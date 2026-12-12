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
  dealerRow,
  dealerSummary,
  linesPage,
  managerRow,
  managerSummary,
} from './test/fixtures';

// Issue #19: per-dealer confirmation UI (spec change 3, 6.7, 6.9, 8.1, AC11, AC14).

const FIXED_NOW = new Date('2026-12-12T03:00:00Z'); // default month 2026-11

const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);

const CONFIRM_PATH_2 = '/api/settlements/2026-11/dealers/2/confirm';

/** Dealer 1 confirmed, dealer 2 confirmable. Counts and totals are not derivable from the rows. */
function mixedSummary() {
  return managerSummary({
    dealer_count: 9,
    confirmed_count: 7,
    rows: [
      managerRow({
        is_final: true,
        confirmed_at: '2026-12-15T09:30:00+09:00',
        can_confirm: false,
      }),
      managerRow({
        dealer_id: 2,
        dealer_name: '이딜러',
        dealer_type: 'EMPLOYEE',
        grade_name: '실버',
        prescription_total: 500000,
        gross_payout: 50000,
        income_tax: 0,
        local_tax: 0,
        net_payout: 50000,
        company_revenue: 150000,
        can_confirm: true,
      }),
    ],
    confirmed_totals: {
      prescription_total: 1111111,
      gross_payout: 222222,
      income_tax: 3333,
      local_tax: 444,
      net_payout: 218445,
      company_revenue: 555555,
    },
  });
}

/** Summary after dealer 2 was confirmed. */
function afterConfirmSummary() {
  const summary = mixedSummary();
  return {
    ...summary,
    confirmed_count: 8,
    rows: summary.rows.map((row) =>
      row.dealer_id === 2
        ? { ...row, is_final: true, confirmed_at: '2026-12-15T10:00:00+09:00', can_confirm: false }
        : row,
    ),
  };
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

async function openSummary(actorValue = 'MANAGER:1') {
  render(<App now={() => FIXED_NOW} />);
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value: actorValue } });
  await screen.findByRole('button', { name: /김딜러 처방 상세 보기/ });
}

function openConfirmDialog(name = '이딜러') {
  fireEvent.click(screen.getByRole('button', { name: `${name} 정산 확정` }));
  return screen.getByRole('alertdialog', { name: `${name} 2026-11 정산 확정` });
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('AC14: progress, row badges and two totals lines from server values', () => {
  it('shows "확정 N / 전체 M명" and the confirmable time from the server', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();

    expect(screen.getByText('확정 7 / 전체 9명')).toBeInTheDocument();
    expect(screen.getByText('확정 가능 시각: 2026-12-15 00:00')).toBeInTheDocument();
    // The old month-level badge and button are gone.
    expect(screen.queryByText(/예상 정산액|최종 정산액/)).toBeNull();
    expect(screen.queryByRole('button', { name: '정산 확정' })).toBeNull();
  });

  it('shows an estimate or final badge per row from is_final / confirmed_at', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();

    const table = screen.getByRole('table', { name: '2026-11 정산 요약' });
    const kim = within(table).getByRole('row', { name: /김딜러/ });
    expect(within(kim).getByText('최종(2026-12-15 09:30 확정)')).toBeInTheDocument();
    expect(within(kim).queryByText('예상')).toBeNull();
    const lee = within(table).getByRole('row', { name: /이딜러/ });
    expect(within(lee).getByText('예상')).toBeInTheDocument();
    expect(within(lee).queryByText(/최종/)).toBeNull();
  });

  it('shows "확정 합계" from confirmed_totals and "전체 합계(예상 포함)" from totals', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();

    const table = screen.getByRole('table', { name: '2026-11 정산 요약' });
    const confirmedRow = within(table).getByRole('row', { name: /^확정 합계/ });
    for (const text of ['1,111,111원', '222,222원', '3,333원', '444원', '218,445원', '555,555원']) {
      expect(within(confirmedRow).getByText(text)).toBeInTheDocument();
    }
    const allRow = within(table).getByRole('row', { name: /^전체 합계\(예상 포함\)/ });
    for (const text of ['9,876,543원', '7,654,321원', '54,321원', '4,321원', '7,595,679원']) {
      expect(within(allRow).getByText(text)).toBeInTheDocument();
    }
    expect(within(allRow).getByText('3,333,333원')).toBeInTheDocument();
  });

  it('omits company revenue in every line for a dealer response', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
    });
    await openSummary('DEALER:1');

    const table = screen.getByRole('table');
    expect(within(table).queryByText('A회사 수입')).toBeNull();
    expect(within(table).getByRole('row', { name: /^확정 합계/ })).toBeInTheDocument();
    expect(within(table).getByRole('row', { name: /^전체 합계\(예상 포함\)/ })).toBeInTheDocument();
    expect(screen.getByText('확정 0 / 전체 1명')).toBeInTheDocument();
  });
});

describe('AC11: per-row confirm buttons follow the server', () => {
  it('enables a row button only when that row has can_confirm=true', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();

    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: '김딜러 정산 확정' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('shows no confirm button when rows have no can_confirm field (dealer actor)', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(200, dealerSummary({ rows: [dealerRow({ is_final: false })] })),
    });
    await openSummary('DEALER:1');

    expect(screen.queryByRole('button', { name: /정산 확정/ })).toBeNull();
    expect(screen.queryByRole('columnheader', { name: '확정' })).toBeNull();
  });
});

describe('confirm dialog', () => {
  it('shows the dealer amounts from the server and the irreversible notice', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();

    const dialog = openConfirmDialog();
    for (const text of [
      '이딜러',
      '근로소득자',
      '실버',
      '500,000원',
      '50,000원',
      '150,000원',
      '확정 후에는 취소할 수 없습니다.',
    ]) {
      expect(within(dialog).getAllByText(text).length).toBeGreaterThan(0);
    }
    for (const label of [
      '딜러명',
      '유형',
      '등급',
      '처방 금액',
      '세전 지급액',
      '소득세',
      '지방소득세',
      '실지급액',
      'A회사 수입',
    ]) {
      expect(within(dialog).getByText(label)).toBeInTheDocument();
    }
    expect(within(dialog).getByRole('button', { name: '취소' })).toHaveFocus();
  });

  it('closes on cancel and Escape without a request and returns focus to the row button', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
    });
    await openSummary();
    const rowButton = screen.getByRole('button', { name: '이딜러 정산 확정' });

    const dialog = openConfirmDialog();
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(rowButton).toHaveFocus();

    openConfirmDialog();
    fireEvent.keyDown(screen.getByRole('alertdialog'), { key: 'Escape' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(rowButton).toHaveFocus();

    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('POSTs to the dealer path once, blocks duplicates, then refetches and closes', async () => {
    const confirmResponse = deferred<Response>();
    let confirmed = false;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(200, confirmed ? afterConfirmSummary() : mixedSummary()),
      [`POST ${CONFIRM_PATH_2}`]: () => confirmResponse.promise,
    });
    await openSummary();

    const dialog = openConfirmDialog();
    const submit = within(dialog).getByRole('button', { name: '확정' });
    fireEvent.click(submit);
    fireEvent.click(submit);

    await waitFor(() =>
      expect(within(dialog).getByRole('button', { name: '확정 중…' })).toBeDisabled(),
    );
    fireEvent.click(within(dialog).getByRole('button', { name: '확정 중…' }));
    expect(api.of('POST', CONFIRM_PATH_2)).toHaveLength(1);
    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(1);
    const [post] = api.of('POST', CONFIRM_PATH_2);
    expect(post?.headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(post?.headers.get('X-Actor-Id')).toBe('1');
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    confirmed = true;
    await act(async () => {
      confirmResponse.resolve(jsonResponse(201, afterConfirmSummary()));
    });

    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(await screen.findByText('이딜러 정산이 확정되었습니다.')).toBeInTheDocument();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    expect(await screen.findByText('확정 8 / 전체 9명')).toBeInTheDocument();
    const lee = screen.getByRole('row', { name: /이딜러/ });
    expect(within(lee).getByText('최종(2026-12-15 10:00 확정)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
  });

  it.each([
    [409, 'CONFIRM_TOO_EARLY', '아직 정산을 확정할 수 있는 시각이 아닙니다.'],
    [409, 'ALREADY_CONFIRMED', '이미 확정된 정산입니다. 새로고침해 주세요.'],
    [403, 'FORBIDDEN', '이 정보를 볼 권한이 없습니다.'],
    [404, 'NOT_FOUND', '요청한 정보를 찾을 수 없습니다.'],
  ])('shows a user message for %d %s and allows retry or cancel', async (status, code, message) => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
      [`POST ${CONFIRM_PATH_2}`]: () => errorResponse(status, code),
    });
    await openSummary();

    const dialog = openConfirmDialog();
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));

    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent(message);
    expect(alert).not.toHaveTextContent('server message');
    expect(within(dialog).getByRole('button', { name: '확정' })).toBeEnabled();
    // No refetch on failure.
    expect(api.of('GET', '/api/settlements')).toHaveLength(1);

    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toHaveFocus();
  });
});

describe('confirm button does not open the prescription detail', () => {
  it('click and keyboard on the row confirm button do not open the detail modal', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, mixedSummary()),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    const rowButton = screen.getByRole('button', { name: '이딜러 정산 확정' });
    fireEvent.keyDown(rowButton, { key: 'Enter' });
    fireEvent.keyDown(rowButton, { key: ' ' });
    fireEvent.click(rowButton);
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '취소' }));

    // A disabled button (and its cell) must not open the detail either.
    const disabled = screen.getByRole('button', { name: '김딜러 정산 확정' });
    fireEvent.click(disabled);
    fireEvent.click(disabled.parentElement as HTMLElement);

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.of('GET', '/api/settlements/lines')).toHaveLength(0);
  });
});

describe('mobile cards', () => {
  it('shows badges, two totals cards and the same confirm flow', async () => {
    setViewport(false);
    let confirmed = false;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(200, confirmed ? afterConfirmSummary() : mixedSummary()),
      [`POST ${CONFIRM_PATH_2}`]: () => {
        confirmed = true;
        return jsonResponse(201, afterConfirmSummary());
      },
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    const list = screen.getByRole('list', { name: '2026-11 정산 요약' });
    expect(screen.queryByRole('table')).toBeNull();
    const cards = within(list).getAllByRole('listitem');
    expect(cards).toHaveLength(4); // 2 dealers + 2 totals
    expect(within(cards[0]!).getByText('최종(2026-12-15 09:30 확정)')).toBeInTheDocument();
    expect(within(cards[1]!).getByText('예상')).toBeInTheDocument();
    expect(within(cards[2]!).getByText('확정 합계')).toBeInTheDocument();
    expect(within(cards[2]!).getByText('1,111,111원')).toBeInTheDocument();
    expect(within(cards[3]!).getByText('전체 합계(예상 포함)')).toBeInTheDocument();
    expect(within(cards[3]!).getByText('9,876,543원')).toBeInTheDocument();
    expect(within(cards[0]!).getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();

    const dialog = openConfirmDialog();
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(await screen.findByText('확정 8 / 전체 9명')).toBeInTheDocument();
    expect(api.of('POST', CONFIRM_PATH_2)).toHaveLength(1);
    expect(api.of('GET', '/api/settlements/lines')).toHaveLength(0);
  });
});

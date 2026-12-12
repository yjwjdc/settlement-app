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

// Issue #19 QA supplement: boundaries and regressions not covered by App.settlement.confirm.test.tsx.

const FIXED_NOW = new Date('2026-12-12T03:00:00Z'); // default month 2026-11
const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);
const CONFIRM_PATH_1 = '/api/settlements/2026-11/dealers/1/confirm';
const CONFIRM_PATH_2 = '/api/settlements/2026-11/dealers/2/confirm';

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

function twoRows(first: boolean, second: boolean, overrides = {}) {
  return managerSummary({
    rows: [
      managerRow({ can_confirm: first }),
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
        can_confirm: second,
      }),
    ],
    ...overrides,
  });
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('AC14 boundaries: all confirmed and none confirmed', () => {
  it('N = M: every row is final, every button disabled, totals as served', async () => {
    const final = { is_final: true, confirmed_at: '2026-12-15T09:30:00+09:00', can_confirm: false };
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          managerSummary({
            dealer_count: 2,
            confirmed_count: 2,
            rows: [
              managerRow(final),
              managerRow({ ...final, dealer_id: 2, dealer_name: '이딜러' }),
            ],
            confirmed_totals: {
              prescription_total: 9876543,
              gross_payout: 7654321,
              income_tax: 54321,
              local_tax: 4321,
              net_payout: 7595679,
              company_revenue: 3333333,
            },
          }),
        ),
    });
    await openSummary();

    expect(screen.getByText('확정 2 / 전체 2명')).toBeInTheDocument();
    expect(screen.queryByText('예상')).toBeNull();
    expect(screen.getAllByText('최종(2026-12-15 09:30 확정)')).toHaveLength(2);
    expect(screen.getByRole('button', { name: '김딜러 정산 확정' })).toBeDisabled();
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
    const confirmedRow = screen.getByRole('row', { name: /^확정 합계/ });
    expect(within(confirmedRow).getByText('9,876,543원')).toBeInTheDocument();
  });

  it('0 confirmed: shows "확정 0 / 전체 M명", estimate badges and zero confirmed totals', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(200, twoRows(true, true, { dealer_count: 7, confirmed_count: 0 })),
    });
    await openSummary();

    expect(screen.getByText('확정 0 / 전체 7명')).toBeInTheDocument();
    expect(screen.getAllByText('예상')).toHaveLength(2);
    expect(screen.queryByText(/^최종/)).toBeNull();
    const confirmedRow = screen.getByRole('row', { name: /^확정 합계/ });
    expect(within(confirmedRow).getAllByText('0원').length).toBeGreaterThanOrEqual(6);
  });
});

describe('AC11: can_confirm=false rows ignore click and keyboard', () => {
  it('table: click and Enter/Space on a disabled button open neither confirm nor detail', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, false)),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    const button = screen.getByRole('button', { name: '김딜러 정산 확정' });
    fireEvent.click(button);
    fireEvent.keyDown(button, { key: 'Enter' });
    fireEvent.keyDown(button, { key: ' ' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.of('GET', '/api/settlements/lines')).toHaveLength(0);
    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
  });

  it('opens the confirm dialog of the clicked dealer and POSTs with that dealer id', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(true, false)),
      [`POST ${CONFIRM_PATH_1}`]: () => jsonResponse(201, twoRows(false, false)),
    });
    await openSummary();

    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '김딜러 정산 확정' }));
    const dialog = screen.getByRole('alertdialog', { name: '김딜러 2026-11 정산 확정' });
    expect(within(dialog).getByText('1,000,000원')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    await waitFor(() => expect(api.of('POST', CONFIRM_PATH_1)).toHaveLength(1));
    expect(api.of('POST', CONFIRM_PATH_2)).toHaveLength(0);
  });

  it('dealer-shaped response with can_confirm: dialog has no A company revenue', async () => {
    const row = { ...dealerRow(), can_confirm: true };
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary({ rows: [row] })),
    });
    await openSummary('DEALER:1');
    fireEvent.click(screen.getByRole('button', { name: '김딜러 정산 확정' }));
    const dialog = screen.getByRole('alertdialog');
    expect(within(dialog).queryByText('A회사 수입')).toBeNull();
    expect(within(dialog).getByText('116,040원')).toBeInTheDocument();
  });
});

describe('confirm dialog while the screen reloads', () => {
  it('refresh with the dialog open does not submit and the dialog does not come back for a confirmed row', async () => {
    let call = 0;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => {
        call += 1;
        return jsonResponse(
          200,
          call === 1
            ? twoRows(false, true)
            : twoRows(false, false, { dealer_count: 2, confirmed_count: 1 }),
        );
      },
    });
    await openSummary();
    fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    await screen.findByText('확정 1 / 전체 2명');

    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
    // BUG REPRO (AC11): the refreshed server row has can_confirm=false, so no confirm path may remain.
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('Escape and cancel are ignored while the request is in flight', async () => {
    const pending = deferred<Response>();
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, true)),
      [`POST ${CONFIRM_PATH_2}`]: () => pending.promise,
    });
    await openSummary();
    fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
    const dialog = screen.getByRole('alertdialog');
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    await waitFor(() =>
      expect(within(dialog).getByRole('button', { name: '취소' })).toBeDisabled(),
    );

    fireEvent.keyDown(dialog, { key: 'Escape' });
    fireEvent.click(within(dialog).getByRole('button', { name: '취소' }));
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    await act(async () => {
      pending.resolve(jsonResponse(201, twoRows(false, false)));
    });
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  });
});

describe('confirm failures and retry', () => {
  it('network error then retry succeeds and the refetch values are shown as served', async () => {
    let mode: 'fail' | 'ok' = 'fail';
    let confirmed = false;
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () =>
        jsonResponse(
          200,
          confirmed
            ? twoRows(false, false, {
                dealer_count: 5,
                confirmed_count: 4,
                confirmed_totals: {
                  prescription_total: 42,
                  gross_payout: 43,
                  income_tax: 44,
                  local_tax: 45,
                  net_payout: 46,
                  company_revenue: 47,
                },
              })
            : twoRows(false, true),
        ),
      [`POST ${CONFIRM_PATH_2}`]: () => {
        if (mode === 'fail') throw new TypeError('Failed to fetch: internal-host');
        confirmed = true;
        return jsonResponse(201, twoRows(false, false));
      },
    });
    await openSummary();
    fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
    const dialog = screen.getByRole('alertdialog');
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));

    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent('서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.');
    expect(alert).not.toHaveTextContent('internal-host');
    expect(api.of('GET', '/api/settlements')).toHaveLength(1);

    mode = 'ok';
    fireEvent.click(within(dialog).getByRole('button', { name: '확정' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(await screen.findByText('확정 4 / 전체 5명')).toBeInTheDocument();
    const confirmedRow = screen.getByRole('row', { name: /^확정 합계/ });
    for (const text of ['42원', '43원', '44원', '45원', '46원', '47원']) {
      expect(within(confirmedRow).getByText(text)).toBeInTheDocument();
    }
    expect(api.of('POST', CONFIRM_PATH_2)).toHaveLength(2);
  });

  it('409 ALREADY_CONFIRMED does not leave a stale error when the dialog is reopened', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, true)),
      [`POST ${CONFIRM_PATH_2}`]: () => errorResponse(409, 'ALREADY_CONFIRMED'),
    });
    await openSummary();
    fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '확정' }));
    await within(screen.getByRole('alertdialog')).findByRole('alert');
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '취소' }));

    fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
    expect(within(screen.getByRole('alertdialog')).queryByRole('alert')).toBeNull();
  });
});

describe('detail modal regression and mobile keyboard handling', () => {
  it('table: clicking the row and pressing Enter on the dealer button still open the detail', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, true)),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();

    fireEvent.click(screen.getByRole('row', { name: /이딜러/ }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await waitFor(() => expect(api.of('GET', '/api/settlements/lines')).toHaveLength(1));
    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

    fireEvent.keyDown(screen.getByRole('button', { name: /김딜러 처방 상세 보기/ }), {
      key: 'Enter',
    });
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });

  it('mobile: confirm button click, Enter, Space and the disabled button never open the detail', async () => {
    setViewport(false);
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, true)),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();
    expect(screen.queryByRole('table')).toBeNull();

    const enabled = screen.getByRole('button', { name: '이딜러 정산 확정' });
    fireEvent.keyDown(enabled, { key: 'Enter' });
    fireEvent.keyDown(enabled, { key: ' ' });
    fireEvent.click(enabled);
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: '취소' }));
    expect(enabled).toHaveFocus();

    const disabled = screen.getByRole('button', { name: '김딜러 정산 확정' });
    fireEvent.click(disabled);
    fireEvent.keyDown(disabled, { key: 'Enter' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(api.of('GET', '/api/settlements/lines')).toHaveLength(0);
  });

  it('mobile: tapping the card still opens the detail', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': () => jsonResponse(200, twoRows(false, true)),
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    await openSummary();
    fireEvent.click(screen.getByRole('button', { name: /이딜러 처방 상세 보기/ }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });
});

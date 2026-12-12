import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import App from './App';
import { errorResponse, jsonResponse, mockApi, type RouteHandler } from './test/fetchMock';
import { ACTORS, managerRow, managerSummary } from './test/fixtures';

// Issue #19 re-QA: reload behaviour of the confirm dialog (fix a072ed6).

const FIXED_NOW = new Date('2026-12-12T03:00:00Z');
const actorsRoute: RouteHandler = () => jsonResponse(200, ACTORS);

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

function dealer2(overrides = {}) {
  return managerRow({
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
    ...overrides,
  });
}

function summary(row2: ReturnType<typeof dealer2> | null, extra = {}) {
  return managerSummary({
    rows: row2 ? [managerRow({ can_confirm: false }), row2] : [managerRow({ can_confirm: false })],
    ...extra,
  });
}

async function openDialogThenRefresh(responses: Array<() => Response>) {
  let call = 0;
  const api = mockApi({
    'GET /api/actors': actorsRoute,
    'GET /api/settlements': () => {
      const handler = responses[Math.min(call, responses.length - 1)];
      call += 1;
      return handler!();
    },
  });
  render(<App now={() => FIXED_NOW} />);
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'MANAGER:1' } });
  await screen.findByRole('button', { name: /김딜러 처방 상세 보기/ });
  fireEvent.click(screen.getByRole('button', { name: '이딜러 정산 확정' }));
  expect(screen.getByRole('alertdialog')).toBeInTheDocument();
  return { api, refresh: () => fireEvent.click(screen.getByRole('button', { name: '새로고침' })) };
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('reload while the confirm dialog is open', () => {
  it('still confirmable after reload: dialog stays open with the new server amount', async () => {
    const { api, refresh } = await openDialogThenRefresh([
      () => jsonResponse(200, summary(dealer2())),
      () => jsonResponse(200, summary(dealer2({ prescription_total: 777000, net_payout: 70000 }))),
    ]);
    expect(within(screen.getByRole('alertdialog')).getByText('500,000원')).toBeInTheDocument();

    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));

    await waitFor(() =>
      expect(within(screen.getByRole('alertdialog')).getByText('777,000원')).toBeInTheDocument(),
    );
    const dialog = screen.getByRole('alertdialog', { name: '이딜러 2026-11 정산 확정' });
    expect(within(dialog).queryByText('500,000원')).toBeNull();
    expect(within(dialog).getByText('70,000원')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: '확정' })).toBeEnabled();
    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
  });

  it('target row disappears on reload: dialog closes and does not come back after a later reload', async () => {
    const { api, refresh } = await openDialogThenRefresh([
      () => jsonResponse(200, summary(dealer2())),
      () => jsonResponse(200, summary(null)),
      () => jsonResponse(200, summary(dealer2())),
    ]);
    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(screen.queryByRole('button', { name: '이딜러 정산 확정' })).toBeNull();

    // The row returns with can_confirm=true: the old target must not reopen the dialog.
    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(3));
    await screen.findByRole('button', { name: '이딜러 정산 확정' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
  });

  it('reload fails: dialog is not shown and does not reappear after a later successful reload', async () => {
    const { api, refresh } = await openDialogThenRefresh([
      () => jsonResponse(200, summary(dealer2())),
      () => errorResponse(500, 'INTERNAL_ERROR'),
      () => jsonResponse(200, summary(dealer2())),
    ]);
    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());

    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(3));
    await screen.findByRole('button', { name: '이딜러 정산 확정' });
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(api.requests.filter((r) => r.method === 'POST')).toHaveLength(0);
  });

  it('can_confirm becomes false (table): dialog closes and focus moves to the dealer-name button', async () => {
    const { api, refresh } = await openDialogThenRefresh([
      () => jsonResponse(200, summary(dealer2())),
      () => jsonResponse(200, summary(dealer2({ can_confirm: false }))),
    ]);
    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());

    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /이딜러 처방 상세 보기/ })).toHaveFocus(),
    );
  });

  it('can_confirm becomes false (mobile): dialog closes and focus moves to the dealer-name button', async () => {
    setViewport(false);
    const { api, refresh } = await openDialogThenRefresh([
      () => jsonResponse(200, summary(dealer2())),
      () => jsonResponse(200, summary(dealer2({ can_confirm: false }))),
    ]);
    refresh();
    await waitFor(() => expect(api.of('GET', '/api/settlements')).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: '이딜러 정산 확정' })).toBeDisabled();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /이딜러 처방 상세 보기/ })).toHaveFocus(),
    );
  });
});

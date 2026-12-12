import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import App from './App';
import { errorResponse, jsonResponse, mockApi, type RouteHandler } from './test/fetchMock';
import {
  ACTORS,
  LINES_ALL_STATUSES,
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

async function openDetail(name = '김딜러') {
  render(<App now={() => FIXED_NOW} />);
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value: 'MANAGER:1' } });
  const trigger = await screen.findByRole('button', { name: `${name} 처방 상세 보기` });
  fireEvent.keyDown(trigger, { key: 'Enter' });
  return screen.getByRole('dialog', { name: `${name} 처방 상세` });
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('QA: detail pagination', () => {
  it('disables prev on the first page, requests page 2 on next, and disables next on the last page', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': (r) =>
        jsonResponse(200, linesPage({ page: Number(r.query.get('page')), total: 120 })),
    });
    const dialog = await openDetail();
    await within(dialog).findByText('1 / 3 페이지');
    expect(within(dialog).getByRole('button', { name: '이전 페이지' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: '다음 페이지' })).toBeEnabled();

    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('2 / 3 페이지');
    expect(api.of('GET', '/api/settlements/lines').at(-1)?.query.get('page')).toBe('2');

    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('3 / 3 페이지');
    expect(within(dialog).getByRole('button', { name: '다음 페이지' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: '이전 페이지' })).toBeEnabled();

    fireEvent.click(within(dialog).getByRole('button', { name: '이전 페이지' }));
    await within(dialog).findByText('2 / 3 페이지');
    expect(api.of('GET', '/api/settlements/lines').at(-1)?.query.get('page')).toBe('2');
  });

  it('shows no pagination when the total is exactly one page and disables both buttons', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage({ total: 50 })),
    });
    const dialog = await openDetail();
    await within(dialog).findByText('1 / 1 페이지');
    expect(within(dialog).getByRole('button', { name: '이전 페이지' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: '다음 페이지' })).toBeDisabled();
  });

  it('sends the status filter together with the page when paging after filtering', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': (r) =>
        jsonResponse(200, linesPage({ page: Number(r.query.get('page')), total: 120 })),
    });
    const dialog = await openDetail();
    await within(dialog).findByText('1 / 3 페이지');
    fireEvent.change(within(dialog).getByLabelText('상태'), { target: { value: 'PAID' } });
    await within(dialog).findByText('1 / 3 페이지');
    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('2 / 3 페이지');
    const last = api.of('GET', '/api/settlements/lines').at(-1);
    expect(last?.query.get('status')).toBe('PAID');
    expect(last?.query.get('page')).toBe('2');
    expect(last?.query.get('dealer_id')).toBe('1');
  });
});

describe('QA: detail permission, reopen and layout', () => {
  it.each([
    [401, 'UNAUTHENTICATED'],
    [403, 'FORBIDDEN'],
  ])(
    'shows the permission-denied state for %i without retry or server text',
    async (status, code) => {
      mockApi({
        'GET /api/actors': actorsRoute,
        'GET /api/settlements': managerRoute,
        'GET /api/settlements/lines': () => errorResponse(status, code),
      });
      const dialog = await openDetail();
      expect(await within(dialog).findByText('권한이 없습니다')).toBeInTheDocument();
      expect(within(dialog).queryByRole('button', { name: '다시 시도' })).toBeNull();
      expect(within(dialog).queryByText(/server message/)).toBeNull();
      expect(within(dialog).queryByRole('table')).toBeNull();
    },
  );

  it('starts a reopened modal for another dealer with no status filter and page 1', async () => {
    const api = mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': (r) =>
        jsonResponse(200, linesPage({ page: Number(r.query.get('page')), total: 120 })),
    });
    const dialog = await openDetail('김딜러');
    await within(dialog).findByText('1 / 3 페이지');
    fireEvent.change(within(dialog).getByLabelText('상태'), { target: { value: 'NO_RATE' } });
    await within(dialog).findByText('1 / 3 페이지');
    fireEvent.click(within(dialog).getByRole('button', { name: '다음 페이지' }));
    await within(dialog).findByText('2 / 3 페이지');
    fireEvent.click(within(dialog).getByRole('button', { name: '닫기' }));

    fireEvent.keyDown(screen.getByRole('button', { name: '이딜러 처방 상세 보기' }), {
      key: ' ',
    });
    const second = screen.getByRole('dialog', { name: '이딜러 처방 상세' });
    await within(second).findByText('1 / 3 페이지');
    const last = api.of('GET', '/api/settlements/lines').at(-1);
    expect(last?.query.get('dealer_id')).toBe('2');
    expect(last?.query.get('page')).toBe('1');
    expect(last?.query.has('status')).toBe(false);
    expect(within(second).getByLabelText('상태')).toHaveValue('');
  });

  it('renders status names, 0 won and "-" for every status in the PC table', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () =>
        jsonResponse(200, linesPage({ total: 5, items: LINES_ALL_STATUSES })),
    });
    const dialog = await openDetail();
    const table = await within(dialog).findByRole('table');
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(5);
    const labels = ['승인 아님', '다른 처방월', '수수료율 없음', '소액 기준', '지급'];
    rows.forEach((row, i) => {
      const cells = within(row).getAllByRole('cell');
      expect(cells.at(-1)).toHaveTextContent(new RegExp(`^${labels[i]}$`));
    });
    // OTHER_MONTH (AC13): payout 0원 and applied rate "-".
    const otherCells = within(rows[1] as HTMLElement).getAllByRole('cell');
    expect(otherCells.at(-2)).toHaveTextContent('0원');
    expect(otherCells.at(-3)).toHaveTextContent('-');
    // BELOW_MINIMUM keeps the server rate but pays 0원.
    const below = within(rows[3] as HTMLElement).getAllByRole('cell');
    expect(below.at(-3)).toHaveTextContent('9.00%');
    expect(below.at(-2)).toHaveTextContent('0원');
  });

  it('formats large amounts with thousand separators and shows the server rate string unchanged', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () =>
        jsonResponse(
          200,
          linesPage({
            items: [
              settlementLine({
                quantity: 1234567,
                unit_price: 1500,
                prescription_amount: 1851850500,
                applied_rate: '7.35',
                payout: 136113711,
              }),
            ],
          }),
        ),
    });
    const dialog = await openDetail();
    const table = await within(dialog).findByRole('table');
    expect(within(table).getByText('1,851,850,500원')).toBeInTheDocument();
    expect(within(table).getByText('136,113,711원')).toBeInTheDocument();
    expect(within(table).getByText('1,500원')).toBeInTheDocument();
    expect(within(table).getByText('7.35%')).toBeInTheDocument();
  });

  it('uses a full-screen dialog on mobile, with cards instead of a table', async () => {
    setViewport(false);
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => jsonResponse(200, linesPage()),
    });
    const dialog = await openDetail();
    await within(dialog).findByRole('list', { name: '김딜러 2026-11 처방 건' });
    expect(dialog.className).toContain('h-full');
    expect(dialog.className).toContain('w-full');
    expect(within(dialog).queryByRole('table')).toBeNull();
  });

  it('closes on ESC while loading and returns focus to the row control', async () => {
    mockApi({
      'GET /api/actors': actorsRoute,
      'GET /api/settlements': managerRoute,
      'GET /api/settlements/lines': () => new Promise<Response>(() => {}),
    });
    const dialog = await openDetail();
    expect(await within(dialog).findByRole('status')).toBeInTheDocument();
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(dialog, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('button', { name: '김딜러 처방 상세 보기' })).toHaveFocus();
  });
});

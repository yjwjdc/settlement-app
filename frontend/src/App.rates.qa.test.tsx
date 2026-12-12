import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import App from './App';
import { errorResponse, jsonResponse, mockApi, type RouteHandler } from './test/fetchMock';
import {
  ACTORS,
  PHARMAS,
  dealerRatesPage,
  dealerSummary,
  managerRate,
  managerRatesPage,
  managerSummary,
} from './test/fixtures';

// 2026-12-12 12:00 KST -> default month 2026-11.
const FIXED_NOW = new Date('2026-12-12T03:00:00Z');

const baseRoutes: Record<string, RouteHandler> = {
  'GET /api/actors': () => jsonResponse(200, ACTORS),
  'GET /api/settlements': () => jsonResponse(200, managerSummary()),
  'GET /api/pharma-companies': () => jsonResponse(200, PHARMAS),
};

async function openRates(actorValue = 'MANAGER:1') {
  render(<App now={() => FIXED_NOW} />);
  await screen.findByRole('option', { name: '박정산' });
  fireEvent.change(screen.getByLabelText('사용자'), { target: { value: actorValue } });
  fireEvent.click(screen.getByRole('tab', { name: '수수료율' }));
  return screen.getByRole('tabpanel', { name: '수수료율' });
}

beforeEach(() => {
  sessionStorage.clear();
});

afterEach(() => {
  delete (window as { matchMedia?: unknown }).matchMedia;
});

describe('QA: rates pagination and filters', () => {
  it('disables prev on page 1, pages forward to the last page and disables next', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': (r) =>
        jsonResponse(200, managerRatesPage({ page: Number(r.query.get('page')), total: 101 })),
    });
    const panel = await openRates();
    await within(panel).findByText('1 / 3 페이지');
    expect(within(panel).getByRole('button', { name: '이전 페이지' })).toBeDisabled();
    fireEvent.click(within(panel).getByRole('button', { name: '다음 페이지' }));
    await within(panel).findByText('2 / 3 페이지');
    fireEvent.click(within(panel).getByRole('button', { name: '다음 페이지' }));
    await within(panel).findByText('3 / 3 페이지');
    expect(within(panel).getByRole('button', { name: '다음 페이지' })).toBeDisabled();
    expect(api.of('GET', '/api/rates').at(-1)?.query.get('page')).toBe('3');
    fireEvent.click(within(panel).getByRole('button', { name: '이전 페이지' }));
    await within(panel).findByText('2 / 3 페이지');
    expect(api.of('GET', '/api/rates').at(-1)?.query.get('page')).toBe('2');
  });

  it('resets to page 1 on dealer filter change and on month change', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': (r) =>
        jsonResponse(200, managerRatesPage({ page: Number(r.query.get('page')), total: 120 })),
    });
    const panel = await openRates();
    await within(panel).findByText('1 / 3 페이지');
    fireEvent.click(within(panel).getByRole('button', { name: '다음 페이지' }));
    await within(panel).findByText('2 / 3 페이지');

    fireEvent.change(within(panel).getByLabelText('딜러'), { target: { value: '2' } });
    await within(panel).findByText('1 / 3 페이지');
    let last = api.of('GET', '/api/rates').at(-1);
    expect(last?.query.get('dealer_id')).toBe('2');
    expect(last?.query.get('page')).toBe('1');

    fireEvent.click(within(panel).getByRole('button', { name: '다음 페이지' }));
    await within(panel).findByText('2 / 3 페이지');
    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '2026-10' } });
    await waitFor(() =>
      expect(api.of('GET', '/api/rates').at(-1)?.query.get('month')).toBe('2026-10'),
    );
    await within(panel).findByText('1 / 3 페이지');
    last = api.of('GET', '/api/rates').at(-1);
    expect(last?.query.get('page')).toBe('1');
  });

  it('does not send dealer_id for a dealer actor and hides the dealer filter', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
      'GET /api/rates': () => jsonResponse(200, dealerRatesPage()),
    });
    const panel = await openRates('DEALER:1');
    await within(panel).findByRole('table');
    expect(within(panel).queryByLabelText('딜러')).toBeNull();
    expect(api.of('GET', '/api/rates')[0]?.query.has('dealer_id')).toBe(false);
    expect(api.of('GET', '/api/rates')[0]?.headers.get('X-Actor-Type')).toBe('DEALER');
  });

  it('combines pharma and dealer filters in one request', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': () => jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();
    await within(panel).findByRole('table');
    const pharmaSelect = within(panel).getByLabelText('제약사');
    await within(pharmaSelect).findByRole('option', { name: '다온제약' });
    fireEvent.change(pharmaSelect, { target: { value: '2' } });
    fireEvent.change(within(panel).getByLabelText('딜러'), { target: { value: '1' } });
    await waitFor(() => {
      const last = api.of('GET', '/api/rates').at(-1);
      expect(last?.query.get('pharma_id')).toBe('2');
      expect(last?.query.get('dealer_id')).toBe('1');
    });
    fireEvent.change(pharmaSelect, { target: { value: '' } });
    await waitFor(() =>
      expect(api.of('GET', '/api/rates').at(-1)?.query.has('pharma_id')).toBe(false),
    );
  });
});

describe('QA: rates states and rendering', () => {
  it.each([
    [401, 'UNAUTHENTICATED'],
    [403, 'FORBIDDEN'],
  ])(
    'shows the permission-denied state for %i without retry or server text',
    async (status, code) => {
      mockApi({ ...baseRoutes, 'GET /api/rates': () => errorResponse(status, code) });
      const panel = await openRates();
      expect(await within(panel).findByText('권한이 없습니다')).toBeInTheDocument();
      expect(within(panel).queryByRole('button', { name: '다시 시도' })).toBeNull();
      expect(within(panel).queryByText(/server message/)).toBeNull();
    },
  );

  it('renders server rate strings verbatim without recomputing (no float rounding)', async () => {
    mockApi({
      ...baseRoutes,
      'GET /api/rates': () =>
        jsonResponse(
          200,
          managerRatesPage({
            total: 1,
            items: [
              managerRate({
                base_rate: '0.10',
                special_rate: '0.20',
                event_bonus_rate: '0.05',
                applied_rate: '99.99',
                company_rate: '0.00',
              }),
            ],
          }),
        ),
    });
    const panel = await openRates();
    const table = await within(panel).findByRole('table');
    expect(within(table).getByText('0.10%')).toBeInTheDocument();
    expect(within(table).getByText('0.20%')).toBeInTheDocument();
    expect(within(table).getByText('0.05%')).toBeInTheDocument();
    expect(within(table).getByText('99.99%')).toBeInTheDocument();
    expect(within(table).getByText('0.00%')).toBeInTheDocument();
  });

  it('returns to the summary tab and back without losing the data', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': () => jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();
    await within(panel).findByRole('table');
    fireEvent.click(screen.getByRole('tab', { name: /정산 요약/ }));
    expect(
      await screen.findByRole('button', { name: '김딜러 처방 상세 보기' }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: '수수료율' }));
    await within(screen.getByRole('tabpanel', { name: '수수료율' })).findByRole('table');
    expect(api.of('GET', '/api/rates').length).toBeGreaterThanOrEqual(1);
  });
});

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

describe('rates tab loading', () => {
  it('fetches the rates of the selected month when the tab is opened', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': () => jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();

    await within(panel).findByRole('table', { name: '2026-11 수수료율' });
    const [request] = api.of('GET', '/api/rates');
    expect(request?.query.get('month')).toBe('2026-11');
    expect(request?.query.get('page')).toBe('1');
    expect(request?.query.has('pharma_id')).toBe(false);
    expect(request?.query.has('dealer_id')).toBe(false);
    expect(request?.headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(request?.headers.get('X-Actor-Id')).toBe('1');
    const [pharmaRequest] = api.of('GET', '/api/pharma-companies');
    expect(pharmaRequest?.headers.get('X-Actor-Type')).toBe('MANAGER');
  });

  it('asks for a user before showing rates', async () => {
    const api = mockApi(baseRoutes);
    render(<App now={() => FIXED_NOW} />);
    await screen.findByRole('option', { name: '박정산' });
    fireEvent.click(screen.getByRole('tab', { name: '수수료율' }));

    expect(screen.getByText('사용자를 선택하면 수수료율을 볼 수 있습니다.')).toBeInTheDocument();
    expect(api.of('GET', '/api/rates')).toHaveLength(0);
  });

  it('refetches on month change and on refresh', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': (r) =>
        jsonResponse(200, managerRatesPage({ month: r.query.get('month') ?? '' })),
    });
    const panel = await openRates();
    await within(panel).findByRole('table', { name: '2026-11 수수료율' });

    fireEvent.change(screen.getByLabelText('정산 월'), { target: { value: '2026-10' } });
    expect(await within(panel).findByRole('table', { name: '2026-10 수수료율' })).toBeVisible();
    expect(api.of('GET', '/api/rates').at(-1)?.query.get('month')).toBe('2026-10');

    fireEvent.click(screen.getByRole('button', { name: '새로고침' }));
    await waitFor(() => expect(api.of('GET', '/api/rates')).toHaveLength(3));
    expect(api.of('GET', '/api/rates')[2]?.query.get('month')).toBe('2026-10');
    await within(panel).findByRole('table');
  });
});

describe('rates rendering', () => {
  it('shows server rates as-is with "%", "-" for null, and the company rate for a manager response', async () => {
    mockApi({ ...baseRoutes, 'GET /api/rates': () => jsonResponse(200, managerRatesPage()) });
    const panel = await openRates();

    const table = await within(panel).findByRole('table');
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((h) => h.textContent),
    ).toEqual([
      '딜러',
      '등급',
      '제약사',
      '상품',
      '기본율',
      '특별 수수료',
      '이벤트 추가율',
      '최종 적용률',
      '제약사 수수료율',
    ]);
    const rows = within(table).getAllByRole('row').slice(1);
    expect(
      within(rows[0] as HTMLElement)
        .getAllByRole('cell')
        .map((c) => c.textContent),
    ).toEqual([
      '김딜러',
      '골드',
      '한빛제약',
      '한빛정',
      '10.00%',
      '18.00%',
      '1.50%',
      '33.33%',
      '40.00%',
    ]);
    expect(
      within(rows[1] as HTMLElement)
        .getAllByRole('cell')
        .map((c) => c.textContent),
    ).toEqual(['이딜러', '실버', '한빛제약', '한빛시럽', '-', '-', '-', '-', '40.00%']);
  });

  it('hides the company rate column and the dealer filter for a dealer actor', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/settlements': () => jsonResponse(200, dealerSummary()),
      'GET /api/rates': () => jsonResponse(200, dealerRatesPage()),
    });
    const panel = await openRates('DEALER:1');

    const table = await within(panel).findByRole('table');
    expect(within(table).queryByRole('columnheader', { name: '제약사 수수료율' })).toBeNull();
    expect(within(table).getAllByRole('columnheader')).toHaveLength(8);
    expect(within(panel).queryByLabelText('딜러')).toBeNull();
    expect(within(panel).getByLabelText('제약사')).toBeInTheDocument();
    expect(api.of('GET', '/api/rates')[0]?.query.has('dealer_id')).toBe(false);
    expect(api.of('GET', '/api/rates')[0]?.headers.get('X-Actor-Type')).toBe('DEALER');
  });

  it('decides the company rate column by the response field, not by the actor', async () => {
    mockApi({ ...baseRoutes, 'GET /api/rates': () => jsonResponse(200, dealerRatesPage()) });
    const panel = await openRates('MANAGER:1');

    const table = await within(panel).findByRole('table');
    expect(within(table).queryByRole('columnheader', { name: '제약사 수수료율' })).toBeNull();
  });
});

describe('rates filters, pagination and races', () => {
  it('loads pharma options and refetches with pharma_id from page 1', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': (r) =>
        jsonResponse(200, managerRatesPage({ page: Number(r.query.get('page')), total: 120 })),
    });
    const panel = await openRates();
    await within(panel).findByText('1 / 3 페이지');

    const pharmaSelect = within(panel).getByLabelText('제약사');
    await within(pharmaSelect).findByRole('option', { name: '다온제약' });
    expect(
      within(pharmaSelect)
        .getAllByRole('option')
        .map((o) => [o.getAttribute('value'), o.textContent]),
    ).toEqual([
      ['', '전체'],
      ['2', '다온제약'],
      ['1', '한빛제약'],
    ]);

    fireEvent.click(within(panel).getByRole('button', { name: '다음 페이지' }));
    await within(panel).findByText('2 / 3 페이지');
    expect(api.of('GET', '/api/rates').at(-1)?.query.get('page')).toBe('2');

    fireEvent.change(pharmaSelect, { target: { value: '1' } });
    await within(panel).findByText('1 / 3 페이지');
    const last = api.of('GET', '/api/rates').at(-1);
    expect(last?.query.get('pharma_id')).toBe('1');
    expect(last?.query.get('page')).toBe('1');
  });

  it('shows the dealer filter to a manager with dealers from the actor list', async () => {
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': () => jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();
    await within(panel).findByRole('table');

    const dealerSelect = within(panel).getByLabelText('딜러');
    expect(
      within(dealerSelect)
        .getAllByRole('option')
        .map((o) => [o.getAttribute('value'), o.textContent]),
    ).toEqual([
      ['', '전체'],
      ['1', '김딜러'],
      ['2', '이딜러'],
    ]);

    fireEvent.change(dealerSelect, { target: { value: '2' } });
    await waitFor(() => expect(api.of('GET', '/api/rates')).toHaveLength(2));
    expect(api.of('GET', '/api/rates')[1]?.query.get('dealer_id')).toBe('2');
  });

  it('ignores a late response of a previous filter', async () => {
    const first = deferred<Response>();
    const second = deferred<Response>();
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': (r) => (r.query.get('pharma_id') === '2' ? second.promise : first.promise),
    });
    const panel = await openRates();
    const pharmaSelect = within(panel).getByLabelText('제약사');
    await within(pharmaSelect).findByRole('option', { name: '다온제약' });

    fireEvent.change(pharmaSelect, { target: { value: '2' } });
    await waitFor(() => expect(api.of('GET', '/api/rates')).toHaveLength(2));
    expect(api.of('GET', '/api/rates')[0]?.signal?.aborted).toBe(true);

    await act(async () => {
      second.resolve(
        jsonResponse(
          200,
          managerRatesPage({ total: 1, items: [managerRate({ product_name: '다온정' })] }),
        ),
      );
    });
    expect(await within(panel).findByText('다온정')).toBeInTheDocument();

    await act(async () => {
      first.resolve(
        jsonResponse(
          200,
          managerRatesPage({ total: 1, items: [managerRate({ product_name: '옛상품' })] }),
        ),
      );
    });
    expect(within(panel).getByText('다온정')).toBeInTheDocument();
    expect(within(panel).queryByText('옛상품')).toBeNull();
  });
});

describe('rates states', () => {
  it('shows a loading state, then the data', async () => {
    const pending = deferred<Response>();
    mockApi({ ...baseRoutes, 'GET /api/rates': () => pending.promise });
    const panel = await openRates();

    expect(within(panel).getByText('수수료율을 불러오는 중입니다.')).toBeInTheDocument();
    await act(async () => {
      pending.resolve(jsonResponse(200, managerRatesPage()));
    });
    expect(await within(panel).findByRole('table')).toBeInTheDocument();
    expect(within(panel).queryByText('수수료율을 불러오는 중입니다.')).toBeNull();
  });

  it('shows an empty state', async () => {
    mockApi({
      ...baseRoutes,
      'GET /api/rates': () => jsonResponse(200, managerRatesPage({ total: 0, items: [] })),
    });
    const panel = await openRates();

    expect(await within(panel).findByText('표시할 수수료율이 없습니다.')).toBeInTheDocument();
    expect(within(panel).queryByRole('table')).toBeNull();
  });

  it('shows a safe error with retry', async () => {
    let fail = true;
    const api = mockApi({
      ...baseRoutes,
      'GET /api/rates': () =>
        fail ? errorResponse(500, 'INTERNAL_ERROR') : jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();

    const alert = await within(panel).findByRole('alert');
    expect(alert).toHaveTextContent('서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.');
    expect(alert).not.toHaveTextContent('server message');
    fail = false;
    fireEvent.click(within(panel).getByRole('button', { name: '다시 시도' }));
    expect(await within(panel).findByRole('table')).toBeInTheDocument();
    expect(api.of('GET', '/api/rates')).toHaveLength(2);
  });

  it.each([
    [401, 'UNAUTHENTICATED', '사용자 정보를 확인할 수 없습니다. 사용자를 다시 선택해 주세요.'],
    [403, 'FORBIDDEN', '이 정보를 볼 권한이 없습니다.'],
  ])('shows the no-permission state for %d', async (status, code, message) => {
    mockApi({ ...baseRoutes, 'GET /api/rates': () => errorResponse(status, code) });
    const panel = await openRates();

    expect(
      await within(panel).findByRole('heading', { name: '권한이 없습니다' }),
    ).toBeInTheDocument();
    expect(within(panel).getByText(message)).toBeInTheDocument();
    expect(within(panel).queryByRole('table')).toBeNull();
  });

  it('keeps working when the pharma options fail to load', async () => {
    mockApi({
      ...baseRoutes,
      'GET /api/pharma-companies': () => errorResponse(500, 'INTERNAL_ERROR'),
      'GET /api/rates': () => jsonResponse(200, managerRatesPage()),
    });
    const panel = await openRates();

    expect(await within(panel).findByRole('table')).toBeInTheDocument();
    expect(await within(panel).findByText('제약사 목록을 불러오지 못했습니다.')).toBeVisible();
  });
});

describe('rates responsive layout', () => {
  it('renders cards on narrow screens', async () => {
    setViewport(false);
    mockApi({ ...baseRoutes, 'GET /api/rates': () => jsonResponse(200, managerRatesPage()) });
    const panel = await openRates();

    const list = await within(panel).findByRole('list', { name: '2026-11 수수료율' });
    expect(within(panel).queryByRole('table')).toBeNull();
    const cards = within(list).getAllByRole('listitem');
    expect(cards).toHaveLength(2);
    expect(within(cards[0] as HTMLElement).getByText('33.33%')).toBeInTheDocument();
    expect(within(cards[0] as HTMLElement).getByText('제약사 수수료율')).toBeInTheDocument();
    expect(within(cards[1] as HTMLElement).getAllByText('-')).toHaveLength(4);
  });
});

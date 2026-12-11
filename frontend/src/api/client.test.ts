import { describe, expect, it, vi } from 'vitest';

import { apiRequest } from './client';
import { ApiError, NetworkError, RequestCancelledError, getUserMessage } from './errors';

type FetchMock = ReturnType<typeof vi.fn<typeof fetch>>;

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function mockFetch(impl: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  const fn: FetchMock = vi.fn<typeof fetch>(impl);
  vi.stubGlobal('fetch', fn);
  return fn;
}

function lastCall(fn: FetchMock): { url: string; init: RequestInit; headers: Headers } {
  const call = fn.mock.calls.at(-1);
  if (!call) throw new Error('fetch was not called');
  const [input, init = {}] = call;
  return { url: String(input), init, headers: new Headers(init.headers) };
}

async function captureError(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
  } catch (error) {
    return error;
  }
  throw new Error('expected promise to reject');
}

describe('apiRequest success', () => {
  it('prefixes /api and returns parsed JSON', async () => {
    const fn = mockFetch(async () => jsonResponse(200, { status: 'ok' }));

    const result = await apiRequest<{ status: string }>('/health');

    expect(result).toEqual({ status: 'ok' });
    const { url, init, headers } = lastCall(fn);
    expect(url).toBe('/api/health');
    expect(init.method).toBe('GET');
    expect(headers.get('Accept')).toBe('application/json');
    expect(headers.has('X-Actor-Type')).toBe(false);
    expect(headers.has('X-Actor-Id')).toBe(false);
  });

  it('serialises query parameters and skips empty values', async () => {
    const fn = mockFetch(async () => jsonResponse(200, { items: [] }));

    await apiRequest('/settlements/lines', {
      query: { month: '2026-11', dealer_id: 3, status: undefined, page: null },
    });

    expect(lastCall(fn).url).toBe('/api/settlements/lines?month=2026-11&dealer_id=3');
  });

  it('sends a JSON body with Content-Type for POST', async () => {
    const fn = mockFetch(async () => jsonResponse(201, { is_final: true }));

    const result = await apiRequest('/settlements/2026-11/confirm', {
      method: 'POST',
      body: { note: 'x' },
    });

    expect(result).toEqual({ is_final: true });
    const { init, headers } = lastCall(fn);
    expect(init.method).toBe('POST');
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(init.body).toBe(JSON.stringify({ note: 'x' }));
  });

  it('returns undefined for 204 No Content', async () => {
    mockFetch(async () => new Response(null, { status: 204 }));

    await expect(apiRequest('/something', { method: 'POST' })).resolves.toBeUndefined();
  });
});

describe('apiRequest actor headers', () => {
  it('sends X-Actor-Type and X-Actor-Id when an actor is given', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/settlements', {
      query: { month: '2026-11' },
      actor: { type: 'DEALER', id: 7 },
    });

    const { headers } = lastCall(fn);
    expect(headers.get('X-Actor-Type')).toBe('DEALER');
    expect(headers.get('X-Actor-Id')).toBe('7');
  });

  it('supports the MANAGER actor type', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/settlements', { actor: { type: 'MANAGER', id: 1 } });

    const { headers } = lastCall(fn);
    expect(headers.get('X-Actor-Type')).toBe('MANAGER');
    expect(headers.get('X-Actor-Id')).toBe('1');
  });
});

describe('apiRequest error conversion (spec 8.2)', () => {
  it.each([
    [401, 'UNAUTHENTICATED'],
    [403, 'FORBIDDEN'],
    [404, 'NOT_FOUND'],
    [409, 'CONFIRM_TOO_EARLY'],
    [409, 'ALREADY_CONFIRMED'],
    [422, 'VALIDATION_ERROR'],
    [500, 'INTERNAL_ERROR'],
  ] as const)('converts %i %s into a typed ApiError', async (status, code) => {
    mockFetch(async () => jsonResponse(status, { error: { code, message: 'server text' } }));

    const error = await captureError(apiRequest('/settlements'));

    expect(error).toBeInstanceOf(ApiError);
    expect(error).not.toBeInstanceOf(NetworkError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(status);
    expect(apiError.code).toBe(code);
    expect(apiError.serverMessage).toBe('server text');
  });

  it('maps an unrecognised error code to UNKNOWN_ERROR but keeps the status', async () => {
    mockFetch(async () => jsonResponse(418, { error: { code: 'TEAPOT', message: 'x' } }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(418);
    expect(error.code).toBe('UNKNOWN_ERROR');
  });

  it('handles a non-JSON error body safely', async () => {
    mockFetch(
      async () =>
        new Response('<html>Bad Gateway</html>', {
          status: 502,
          headers: { 'Content-Type': 'text/html' },
        }),
    );

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
    expect(error.code).toBe('UNKNOWN_ERROR');
    expect(error.serverMessage).toBeUndefined();
  });

  it('handles a JSON error body that does not match the error format', async () => {
    mockFetch(async () => jsonResponse(500, { detail: 'Traceback ...' }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(500);
    expect(error.code).toBe('UNKNOWN_ERROR');
    expect(error.serverMessage).toBeUndefined();
  });

  it('treats an unparsable success body as an ApiError', async () => {
    mockFetch(async () => new Response('not json', { status: 200 }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(200);
    expect(error.code).toBe('UNKNOWN_ERROR');
  });
});

describe('apiRequest network errors and cancellation', () => {
  it('wraps a fetch rejection into NetworkError, distinct from ApiError', async () => {
    mockFetch(async () => {
      throw new TypeError('Failed to fetch');
    });

    const error = await captureError(apiRequest('/health'));

    expect(error).toBeInstanceOf(NetworkError);
    expect(error).not.toBeInstanceOf(ApiError);
  });

  it('passes the AbortSignal to fetch and throws RequestCancelledError when aborted', async () => {
    const fn = mockFetch(
      (_input, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            reject(new DOMException('The operation was aborted.', 'AbortError'));
          });
        }),
    );
    const controller = new AbortController();

    const promise = apiRequest('/settlements', { signal: controller.signal });
    controller.abort();
    const error = await captureError(promise);

    expect(lastCall(fn).init.signal).toBe(controller.signal);
    expect(error).toBeInstanceOf(RequestCancelledError);
    expect(error).not.toBeInstanceOf(NetworkError);
  });
});

describe('getUserMessage', () => {
  it('never exposes the raw server message', () => {
    const error = new ApiError(500, 'INTERNAL_ERROR', 'sqlite3.OperationalError at /srv/app.py');

    const message = getUserMessage(error);

    expect(message).not.toContain('sqlite3');
    expect(message.length).toBeGreaterThan(0);
  });

  it('returns distinct messages for permission, auth, network and unknown errors', () => {
    const messages = [
      getUserMessage(new ApiError(401, 'UNAUTHENTICATED')),
      getUserMessage(new ApiError(403, 'FORBIDDEN')),
      getUserMessage(new NetworkError()),
      getUserMessage(new Error('boom')),
    ];

    expect(new Set(messages).size).toBe(messages.length);
  });

  it('covers every known error code', () => {
    const codes = [
      'UNAUTHENTICATED',
      'FORBIDDEN',
      'VALIDATION_ERROR',
      'CONFIRM_TOO_EARLY',
      'ALREADY_CONFIRMED',
      'NOT_FOUND',
      'INTERNAL_ERROR',
      'UNKNOWN_ERROR',
    ] as const;

    for (const code of codes) {
      expect(getUserMessage(new ApiError(400, code))).toMatch(/\S/);
    }
  });
});

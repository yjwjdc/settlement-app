import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiRequest } from './client';
import { ApiError, NetworkError, RequestCancelledError, getUserMessage } from './errors';

type FetchMock = ReturnType<typeof vi.fn<typeof fetch>>;

function mockFetch(impl: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  const fn: FetchMock = vi.fn<typeof fetch>(impl);
  vi.stubGlobal('fetch', fn);
  return fn;
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

async function captureError(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise;
  } catch (error) {
    return error;
  }
  throw new Error('expected promise to reject');
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('error code and status pairs (spec 8.2) keep their status', () => {
  it.each([
    [401, 'UNAUTHENTICATED'],
    [403, 'FORBIDDEN'],
    [404, 'NOT_FOUND'],
    [409, 'CONFIRM_TOO_EARLY'],
    [409, 'ALREADY_CONFIRMED'],
    [422, 'VALIDATION_ERROR'],
    [500, 'INTERNAL_ERROR'],
  ] as const)('%i %s: status and code preserved, user message is safe', async (status, code) => {
    mockFetch(async () =>
      jsonResponse(status, { error: { code, message: 'secret server detail /srv/x.py' } }),
    );

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(status);
    expect(error.code).toBe(code);
    const message = getUserMessage(error);
    expect(message).toMatch(/\S/);
    expect(message).not.toContain('secret');
    expect(message).not.toContain('/srv');
  });
});

describe('malformed error bodies', () => {
  it('handles an empty body on an error status', async () => {
    mockFetch(async () => new Response('', { status: 500 }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(500);
    expect(error.code).toBe('UNKNOWN_ERROR');
    expect(error.serverMessage).toBeUndefined();
  });

  it('handles {error:{}} with neither code nor message', async () => {
    mockFetch(async () => jsonResponse(400, { error: {} }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error.status).toBe(400);
    expect(error.code).toBe('UNKNOWN_ERROR');
    expect(error.serverMessage).toBeUndefined();
  });

  it('keeps a known code when the message is missing', async () => {
    mockFetch(async () => jsonResponse(403, { error: { code: 'FORBIDDEN' } }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error.status).toBe(403);
    expect(error.code).toBe('FORBIDDEN');
    expect(error.serverMessage).toBeUndefined();
  });

  it('ignores a non-string message and non-string code', async () => {
    mockFetch(async () => jsonResponse(422, { error: { code: 42, message: { a: 1 } } }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error.status).toBe(422);
    expect(error.code).toBe('UNKNOWN_ERROR');
    expect(error.serverMessage).toBeUndefined();
  });

  it.each([['null'], ['[]'], ['"text"'], ['123'], ['{"error":null}'], ['{"error":"boom"}']])(
    'handles JSON error body %s without throwing a raw error',
    async (raw) => {
      mockFetch(async () => new Response(raw, { status: 500 }));

      const error = await captureError(apiRequest('/x'));

      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).status).toBe(500);
      expect((error as ApiError).code).toBe('UNKNOWN_ERROR');
    },
  );

  it('does not treat inherited Object properties as error codes', async () => {
    mockFetch(async () => jsonResponse(500, { error: { code: 'toString', message: 'x' } }));

    const error = (await captureError(apiRequest('/x'))) as ApiError;

    expect(error.code).toBe('UNKNOWN_ERROR');
  });
});

describe('cancellation and network distinctions', () => {
  it('throws RequestCancelledError for an already-aborted signal', async () => {
    const fn = mockFetch(async (_input, init) => {
      if (init?.signal?.aborted) throw new DOMException('aborted', 'AbortError');
      return jsonResponse(200, {});
    });
    const controller = new AbortController();
    controller.abort();

    const error = await captureError(apiRequest('/x', { signal: controller.signal }));

    expect(error).toBeInstanceOf(RequestCancelledError);
    expect(error).not.toBeInstanceOf(NetworkError);
    expect(error).not.toBeInstanceOf(ApiError);
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it('treats a fetch failure with an aborted signal as cancellation even if not AbortError', async () => {
    mockFetch(async () => {
      throw new TypeError('Failed to fetch');
    });
    const controller = new AbortController();
    controller.abort();

    const error = await captureError(apiRequest('/x', { signal: controller.signal }));

    expect(error).toBeInstanceOf(RequestCancelledError);
  });

  it('keeps NetworkError when a signal is given but never aborted', async () => {
    mockFetch(async () => {
      throw new TypeError('Failed to fetch');
    });
    const controller = new AbortController();

    const error = await captureError(apiRequest('/x', { signal: controller.signal }));

    expect(error).toBeInstanceOf(NetworkError);
    expect(error).not.toBeInstanceOf(RequestCancelledError);
  });

  it('keeps the original failure as cause', async () => {
    const cause = new TypeError('Failed to fetch');
    mockFetch(async () => {
      throw cause;
    });

    const error = (await captureError(apiRequest('/x'))) as NetworkError;

    expect(error.cause).toBe(cause);
  });

  it('the three error classes are mutually distinct', () => {
    const api = new ApiError(500, 'INTERNAL_ERROR');
    const net = new NetworkError();
    const cancel = new RequestCancelledError();

    expect(api).not.toBeInstanceOf(NetworkError);
    expect(api).not.toBeInstanceOf(RequestCancelledError);
    expect(net).not.toBeInstanceOf(ApiError);
    expect(net).not.toBeInstanceOf(RequestCancelledError);
    expect(cancel).not.toBeInstanceOf(ApiError);
    expect(cancel).not.toBeInstanceOf(NetworkError);
    expect(new Set([api.name, net.name, cancel.name]).size).toBe(3);
  });
});

describe('getUserMessage robustness', () => {
  it.each([[undefined], [null], ['string'], [42], [{ message: 'leak' }], [new Error('leak')]])(
    'returns a safe non-empty message for %o',
    (value) => {
      const message = getUserMessage(value);

      expect(message).toMatch(/\S/);
      expect(message).not.toContain('leak');
    },
  );

  it('returns a message for cancellation distinct from the network message', () => {
    expect(getUserMessage(new RequestCancelledError())).not.toBe(
      getUserMessage(new NetworkError()),
    );
  });
});

describe('request construction', () => {
  it('stringifies actor ids, including 0 and large numbers', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/x', { actor: { type: 'MANAGER', id: 0 } });
    expect(new Headers(fn.mock.calls.at(-1)?.[1]?.headers).get('X-Actor-Id')).toBe('0');

    await apiRequest('/x', { actor: { type: 'DEALER', id: 123456 } });
    const headers = new Headers(fn.mock.calls.at(-1)?.[1]?.headers);
    expect(headers.get('X-Actor-Id')).toBe('123456');
    expect(headers.get('X-Actor-Type')).toBe('DEALER');
  });

  it('omits Content-Type and body when no body is given', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/x');

    const init = fn.mock.calls.at(-1)?.[1];
    expect(init?.body).toBeUndefined();
    expect(new Headers(init?.headers).has('Content-Type')).toBe(false);
  });

  it('adds a leading slash and encodes query values', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('settlements', { query: { q: 'a b&c', flag: false, n: 0 } });

    expect(String(fn.mock.calls.at(-1)?.[0])).toBe('/api/settlements?q=a+b%26c&flag=false&n=0');
  });

  it('serialises falsy JSON bodies such as 0 and false', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/x', { method: 'POST', body: 0 });
    expect(fn.mock.calls.at(-1)?.[1]?.body).toBe('0');

    await apiRequest('/x', { method: 'POST', body: false });
    expect(fn.mock.calls.at(-1)?.[1]?.body).toBe('false');
  });

  it('does not send actor headers unless provided on each call (no leakage between calls)', async () => {
    const fn = mockFetch(async () => jsonResponse(200, {}));

    await apiRequest('/x', { actor: { type: 'DEALER', id: 1 } });
    await apiRequest('/x');

    expect(new Headers(fn.mock.calls.at(-1)?.[1]?.headers).has('X-Actor-Id')).toBe(false);
  });
});

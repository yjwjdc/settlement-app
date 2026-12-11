import { ApiError, NetworkError, RequestCancelledError, toApiErrorCode } from './errors';

export const API_BASE_PATH = '/api';

export type ActorType = 'MANAGER' | 'DEALER';

/** The acting user sent as `X-Actor-Type` / `X-Actor-Id` (spec 4.1). Not a security boundary. */
export interface Actor {
  type: ActorType;
  id: number;
}

export type QueryValue = string | number | boolean | null | undefined;

export interface ApiRequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** Path params are the caller's job; values here become the query string. Empty values are skipped. */
  query?: Record<string, QueryValue>;
  /** Serialised as JSON. */
  body?: unknown;
  actor?: Actor;
  signal?: AbortSignal;
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const normalisedPath = path.startsWith('/') ? path : `/${path}`;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === '') continue;
    params.append(key, String(value));
  }
  const search = params.toString();
  return `${API_BASE_PATH}${normalisedPath}${search ? `?${search}` : ''}`;
}

function buildHeaders(options: ApiRequestOptions): Headers {
  const headers = new Headers({ Accept: 'application/json' });
  if (options.body !== undefined) headers.set('Content-Type', 'application/json');
  if (options.actor) {
    headers.set('X-Actor-Type', options.actor.type);
    headers.set('X-Actor-Id', String(options.actor.id));
  }
  return headers;
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (text === '') return undefined;
  return JSON.parse(text) as unknown;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/** Convert a non-2xx response into an ApiError, tolerating non-JSON or unexpected bodies. */
async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await readJson(response);
  } catch {
    return new ApiError(response.status, 'UNKNOWN_ERROR');
  }
  const error = isRecord(body) ? body.error : undefined;
  if (!isRecord(error)) return new ApiError(response.status, 'UNKNOWN_ERROR');
  const message = typeof error.message === 'string' ? error.message : undefined;
  return new ApiError(response.status, toApiErrorCode(error.code), message);
}

function isAbort(error: unknown, signal: AbortSignal | undefined): boolean {
  return signal?.aborted === true || (error instanceof DOMException && error.name === 'AbortError');
}

/**
 * Send a JSON request to the backend under `/api`.
 *
 * Resolves with the parsed JSON body (`undefined` for an empty body such as 204).
 * Rejects with `ApiError`, `NetworkError` or `RequestCancelledError`.
 * The response type `T` is not validated at runtime; it must match the backend contract.
 */
export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal } = options;
  const init: RequestInit = { method, headers: buildHeaders(options) };
  if (body !== undefined) init.body = JSON.stringify(body);
  if (signal) init.signal = signal;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), init);
  } catch (error) {
    if (isAbort(error, signal)) throw new RequestCancelledError({ cause: error });
    throw new NetworkError({ cause: error });
  }

  if (!response.ok) throw await toApiError(response);

  try {
    return (await readJson(response)) as T;
  } catch (error) {
    if (isAbort(error, signal)) throw new RequestCancelledError({ cause: error });
    throw new ApiError(response.status, 'UNKNOWN_ERROR');
  }
}

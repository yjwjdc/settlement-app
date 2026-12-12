/**
 * Typed API errors.
 *
 * - `ApiError`: the server answered with a non-2xx status (or an unreadable body).
 * - `NetworkError`: the request never got a response (server down, offline, CORS, ...).
 * - `RequestCancelledError`: the caller aborted the request via `AbortSignal`.
 *
 * UI code must show `getUserMessage(error)` and never `error.serverMessage` directly.
 */

/** Error codes defined in spec 8.2, plus a fallback for anything unexpected. */
export const API_ERROR_CODES = [
  'UNAUTHENTICATED',
  'FORBIDDEN',
  'VALIDATION_ERROR',
  'CONFIRM_TOO_EARLY',
  'ALREADY_CONFIRMED',
  'NOT_FOUND',
  'INTERNAL_ERROR',
  'UNKNOWN_ERROR',
] as const;

export type ApiErrorCode = (typeof API_ERROR_CODES)[number];

export function toApiErrorCode(value: unknown): ApiErrorCode {
  return typeof value === 'string' && (API_ERROR_CODES as readonly string[]).includes(value)
    ? (value as ApiErrorCode)
    : 'UNKNOWN_ERROR';
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  /** Message from the server body. For logging/debugging only; do not render it. */
  readonly serverMessage: string | undefined;

  constructor(status: number, code: ApiErrorCode, serverMessage?: string) {
    super(`API request failed with status ${status} (${code})`);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.serverMessage = serverMessage;
  }
}

export class NetworkError extends Error {
  constructor(options?: { cause?: unknown }) {
    super('Network request failed', options);
    this.name = 'NetworkError';
  }
}

export class RequestCancelledError extends Error {
  constructor(options?: { cause?: unknown }) {
    super('Request was cancelled', options);
    this.name = 'RequestCancelledError';
  }
}

const API_ERROR_MESSAGES: Record<ApiErrorCode, string> = {
  UNAUTHENTICATED: '사용자 정보를 확인할 수 없습니다. 사용자를 다시 선택해 주세요.',
  FORBIDDEN: '이 정보를 볼 권한이 없습니다.',
  VALIDATION_ERROR: '요청 값이 올바르지 않습니다. 입력을 확인해 주세요.',
  CONFIRM_TOO_EARLY: '아직 정산을 확정할 수 있는 시각이 아닙니다.',
  ALREADY_CONFIRMED: '이미 확정된 정산입니다. 새로고침해 주세요.',
  NOT_FOUND: '요청한 정보를 찾을 수 없습니다.',
  INTERNAL_ERROR: '서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.',
  UNKNOWN_ERROR: '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.',
};

const NETWORK_ERROR_MESSAGE = '서버에 연결할 수 없습니다. 네트워크 상태를 확인해 주세요.';
const CANCELLED_MESSAGE = '요청이 취소되었습니다.';
const FALLBACK_MESSAGE = '알 수 없는 오류가 발생했습니다.';

/** Single mapping point from any thrown value to a safe, user-facing message. */
export function getUserMessage(error: unknown): string {
  if (error instanceof ApiError) return API_ERROR_MESSAGES[error.code];
  if (error instanceof NetworkError) return NETWORK_ERROR_MESSAGE;
  if (error instanceof RequestCancelledError) return CANCELLED_MESSAGE;
  return FALLBACK_MESSAGE;
}

/** 401/403: shown as the "no permission" state instead of a retryable error. */
export function isPermissionError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 401 || error.status === 403);
}

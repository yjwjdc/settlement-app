import { getUserMessage } from '../api/errors';

export function LoadingState({ message }: { message: string }) {
  return (
    <p role="status" className="py-8 text-center text-slate-600">
      {message}
    </p>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <p className="rounded-lg border border-slate-200 bg-white py-8 text-center text-slate-600">
      {message}
    </p>
  );
}

/** 401/403 state. Only the safe mapped message is shown, never the server text. */
export function PermissionDenied({ error }: { error: unknown }) {
  return (
    <section className="rounded-lg border border-amber-300 bg-amber-50 p-4">
      <h2 className="font-semibold">권한이 없습니다</h2>
      <p className="mt-1 text-sm">{getUserMessage(error)}</p>
    </section>
  );
}

export function ErrorWithRetry({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4">
      <p>{getUserMessage(error)}</p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-3 rounded border border-red-400 bg-white px-3 py-1.5 text-sm hover:bg-red-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
      >
        다시 시도
      </button>
    </div>
  );
}

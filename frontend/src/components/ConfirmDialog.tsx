import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  type KeyboardEvent,
  type ReactNode,
} from 'react';

interface ConfirmDialogProps {
  title: string;
  /** Dialog body (described by `aria-describedby`). */
  children: ReactNode;
  confirmLabel: string;
  /** While true both buttons are disabled and Escape is ignored (request in flight). */
  busy?: boolean;
  busyLabel?: string;
  /** Safe, user-facing error message shown inside the dialog. */
  errorMessage?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * Modal confirmation: focuses "취소" on open, Escape cancels, Tab stays inside.
 * Returning focus to the trigger is the caller's job (`onCancel`).
 */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  busy = false,
  busyLabel,
  errorMessage = null,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const wasBusy = useRef(false);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  // Disabled buttons drop focus; give it back to "취소" once the request settles. A layout
  // effect runs in the same commit, so it can never fire late and steal focus after the
  // caller has already closed the dialog and moved focus back to the trigger.
  useLayoutEffect(() => {
    if (wasBusy.current && !busy) cancelRef.current?.focus();
    wasBusy.current = busy;
  }, [busy]);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (!busy) onCancel();
      return;
    }
    if (event.key === 'Tab') {
      // Two focusable buttons: keep focus cycling between them.
      event.preventDefault();
      if (busy) return;
      const next =
        document.activeElement === cancelRef.current ? confirmRef.current : cancelRef.current;
      next?.focus();
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
        aria-busy={busy}
        onKeyDown={handleKeyDown}
        className="max-h-full w-full max-w-md overflow-y-auto rounded-lg bg-white p-6 shadow-xl"
      >
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        <div id={descriptionId} className="mt-2 text-sm text-slate-700">
          {children}
        </div>
        {errorMessage && (
          <p role="alert" className="mt-4 rounded border border-red-300 bg-red-50 p-3 text-sm">
            {errorMessage}
          </p>
        )}
        <div className="mt-6 flex justify-end gap-2">
          <button
            ref={cancelRef}
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="rounded border border-slate-300 px-4 py-2 text-sm hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:text-slate-400"
          >
            취소
          </button>
          <button
            ref={confirmRef}
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className="rounded bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
          >
            {busy && busyLabel ? busyLabel : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

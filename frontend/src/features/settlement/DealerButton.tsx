import type { KeyboardEvent } from 'react';

interface DealerButtonProps {
  dealerId: number;
  dealerName: string;
  /** Opens the prescription detail from the keyboard (Enter / Space). */
  onKeyActivate?: () => void;
  className?: string;
}

/**
 * Keyboard-focusable trigger for a dealer's prescription detail (spec 6.9).
 *
 * A mouse click bubbles to the row/card click handler, which opens the detail. Other controls
 * placed in the same row (e.g. a per-dealer confirm button) must stop click propagation so
 * they do not open the detail. `data-dealer-detail` lets the modal return focus here.
 */
export function DealerButton({
  dealerId,
  dealerName,
  onKeyActivate,
  className = '',
}: DealerButtonProps) {
  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    // Handle the key here instead of relying on the synthesized click, so the open does
    // not depend on browser click synthesis for buttons inside clickable rows.
    event.preventDefault();
    event.stopPropagation();
    onKeyActivate?.();
  }

  return (
    <button
      type="button"
      data-dealer-detail={dealerId}
      aria-label={`${dealerName} 처방 상세 보기`}
      aria-haspopup="dialog"
      onKeyDown={handleKeyDown}
      className={`rounded text-left font-medium text-blue-800 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 ${className}`}
    >
      {dealerName}
    </button>
  );
}

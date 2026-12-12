interface DealerButtonProps {
  dealerName: string;
  className?: string;
}

/**
 * Keyboard-focusable trigger for a dealer's prescription detail (spec 6.9).
 * The click bubbles to the row/card handler; the detail modal itself is #9.
 */
export function DealerButton({ dealerName, className = '' }: DealerButtonProps) {
  return (
    <button
      type="button"
      aria-label={`${dealerName} 처방 상세 보기`}
      className={`rounded text-left font-medium text-blue-800 underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 ${className}`}
    >
      {dealerName}
    </button>
  );
}

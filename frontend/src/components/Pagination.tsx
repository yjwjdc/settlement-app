interface PaginationProps {
  page: number;
  /** Page size and total count as returned by the server. */
  size: number;
  total: number;
  onPageChange: (page: number) => void;
}

const buttonClass =
  'rounded border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:text-slate-400';

/** Previous/next pagination over a server-paginated list. */
export function Pagination({ page, size, total, onPageChange }: PaginationProps) {
  const pageCount = Math.max(1, Math.ceil(total / Math.max(1, size)));
  return (
    <nav aria-label="페이지" className="mt-4 flex flex-wrap items-center justify-between gap-2">
      <p className="text-sm text-slate-600">총 {total.toLocaleString('ko-KR')}건</p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className={buttonClass}
        >
          이전 페이지
        </button>
        <span className="text-sm tabular-nums" aria-live="polite">
          {page} / {pageCount} 페이지
        </span>
        <button
          type="button"
          disabled={page >= pageCount}
          onClick={() => onPageChange(page + 1)}
          className={buttonClass}
        >
          다음 페이지
        </button>
      </div>
    </nav>
  );
}

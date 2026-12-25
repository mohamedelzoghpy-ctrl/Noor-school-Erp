type Props = {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
};

/** Pagination bar matching the existing Students/Users pages markup. */
export default function Pagination({ page, pageSize, total, onPageChange }: Props) {
  const totalPages = Math.max(1, Math.ceil(total / Math.max(1, pageSize)));
  if (total <= pageSize) return null;
  return (
    <div className="pagination">
      <button
        className="btn"
        type="button"
        disabled={page <= 1}
        onClick={() => onPageChange(Math.max(1, page - 1))}
      >
        السابق
      </button>
      <span className="muted">
        صفحة {page} من {totalPages} — {total} سجل
      </span>
      <button
        className="btn"
        type="button"
        disabled={page >= totalPages}
        onClick={() => onPageChange(page + 1)}
      >
        التالي
      </button>
    </div>
  );
}

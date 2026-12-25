import { useEffect, useState } from "react";

import { apiFetch } from "../api/client";

type AuditRow = {
  id: number;
  user_id: number | null;
  action: string;
  entity: string | null;
  entity_id: string | null;
  created_at: string | null;
};

export default function AuditLogs() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await apiFetch<AuditRow[]>("/audit-logs?limit=200");
        if (active) setRows(data);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر التحميل");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>سجل التدقيق</h2>
          <p className="muted">آخر {rows.length} عملية</p>
        </div>
      </div>
      {error && <div className="error-box">{error}</div>}
      {loading ? (
        <div className="card">جارٍ التحميل...</div>
      ) : (
        <div className="card table-card">
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>المستخدم</th>
                <th>الإجراء</th>
                <th>الكيان</th>
                <th>المعرف</th>
                <th>الوقت</th>
              </tr>
            </thead>
            <tbody>
              {rows.length > 0 ? (
                rows.map((row) => (
                  <tr key={row.id}>
                    <td>{row.id}</td>
                    <td>{row.user_id ?? "—"}</td>
                    <td>{row.action}</td>
                    <td>{row.entity ?? "—"}</td>
                    <td>{row.entity_id ?? "—"}</td>
                    <td>{row.created_at ?? "—"}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="empty-cell">
                    لا توجد سجلات
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

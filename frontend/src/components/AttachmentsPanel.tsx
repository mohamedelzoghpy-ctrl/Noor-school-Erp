import { useCallback, useEffect, useRef, useState } from "react";

import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";

type Attachment = {
  id: number;
  entity_type: string;
  entity_id: string;
  filename: string;
  content_type: string | null;
  size_bytes: number;
  created_at: string | null;
};

export default function AttachmentsPanel({
  entityType,
  entityId,
}: {
  entityType: string;
  entityId: number | string;
}) {
  const { can } = useAuth();
  const canManage = can("students.manage");
  const [items, setItems] = useState<Attachment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiFetch<Attachment[]>(
        `/attachments?entity_type=${encodeURIComponent(entityType)}&entity_id=${encodeURIComponent(String(entityId))}`,
      );
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل المرفقات");
    }
  }, [entityType, entityId]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleUpload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("entity_type", entityType);
      formData.append("entity_id", String(entityId));
      formData.append("file", file);
      const access = localStorage.getItem("school_erp_access");
      const res = await fetch("/api/v1/attachments", {
        method: "POST",
        headers: access ? { Authorization: `Bearer ${access}` } : {},
        body: formData,
      });
      if (!res.ok) throw new Error("تعذر رفع الملف");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر رفع الملف");
    } finally {
      setBusy(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDelete = async (id: number) => {
    if (!window.confirm("حذف هذا المرفق؟")) return;
    try {
      await apiFetch(`/attachments/${id}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حذف المرفق");
    }
  };

  const handleDownload = (id: number) => {
    const access = localStorage.getItem("school_erp_access");
    const url = `/api/v1/attachments/${id}/download`;
    // Simple navigation; token in header not possible, use fetch+blob
    void (async () => {
      try {
        const res = await fetch(url, {
          headers: access ? { Authorization: `Bearer ${access}` } : {},
        });
        if (!res.ok) throw new Error("تعذر تنزيل الملف");
        const blob = await res.blob();
        const objectUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = objectUrl;
        a.download = items.find((i) => i.id === id)?.filename ?? "file";
        a.click();
        URL.revokeObjectURL(objectUrl);
      } catch (err) {
        setError(err instanceof Error ? err.message : "تعذر تنزيل الملف");
      }
    })();
  };

  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="page-head" style={{ marginBottom: 8 }}>
        <h3 style={{ margin: 0 }}>المرفقات</h3>
        {canManage && (
          <>
            <button
              className="btn btn-primary"
              type="button"
              disabled={busy}
              onClick={() => fileInputRef.current?.click()}
            >
              {busy ? "جارٍ الرفع..." : "رفع ملف"}
            </button>
            <input
              ref={fileInputRef}
              type="file"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleUpload(f);
              }}
            />
          </>
        )}
      </div>
      {error && <div className="error-box">{error}</div>}
      <div className="table-card">
        <table className="table">
          <thead>
            <tr>
              <th>الاسم</th>
              <th>الحجم</th>
              <th>النوع</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr>
                <td className="empty-cell" colSpan={4}>
                  لا توجد مرفقات
                </td>
              </tr>
            ) : (
              items.map((item) => (
                <tr key={item.id}>
                  <td>{item.filename}</td>
                  <td>{item.size_bytes} B</td>
                  <td>{item.content_type ?? "—"}</td>
                  <td>
                    <button className="btn" type="button" onClick={() => handleDownload(item.id)}>
                      تنزيل
                    </button>
                    {canManage && (
                      <button
                        className="btn"
                        type="button"
                        style={{ marginInlineStart: 8 }}
                        onClick={() => void handleDelete(item.id)}
                      >
                        حذف
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import type { ApiPage, Student } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import AttachmentsPanel from "../components/AttachmentsPanel";

const PAGE_SIZE = 10;

const STATUS_LABELS: Record<string, string> = {
  active: "نشط",
  transferred: "منقول",
  graduated: "متخرج",
  withdrawn: "منسحب",
};

const GENDER_LABELS: Record<string, string> = {
  male: "ذكر",
  female: "أنثى",
};

const EMPTY_FORM = {
  full_name: "",
  birth_date: "",
  gender: "",
  national_id: "",
  admission_date: "",
};

export default function Students() {
  const { can } = useAuth();
  const canManage = can("students.manage");

  const [data, setData] = useState<ApiPage<Student> | null>(null);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [importing, setImporting] = useState(false);
  const [attachmentsStudent, setAttachmentsStudent] = useState<Student | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const fetchStudents = useCallback(async (targetPage: number, targetSearch: string) => {
    setError(null);
    const params = new URLSearchParams({
      page: String(targetPage),
      page_size: String(PAGE_SIZE),
    });
    if (targetSearch) params.set("search", targetSearch);
    try {
      const result = await apiFetch<ApiPage<Student>>(`/students?${params.toString()}`);
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الطلاب");
    }
  }, []);

  useEffect(() => {
    void fetchStudents(page, search);
  }, [fetchStudents, page, search]);

  const submitSearch = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setSearch(searchInput.trim());
  };

  const submitStudent = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiFetch<Student>("/students", {
        method: "POST",
        body: JSON.stringify({
          full_name: form.full_name,
          birth_date: form.birth_date || null,
          gender: form.gender || null,
          national_id: form.national_id || null,
          admission_date: form.admission_date || null,
        }),
      });
      setForm(EMPTY_FORM);
      setShowForm(false);
      setPage(1);
      setSearch("");
      setSearchInput("");
      await fetchStudents(1, "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة الطالب");
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadTemplate = async () => {
    setError(null);
    try {
      const access = localStorage.getItem("school_erp_access");
      const res = await fetch("/api/v1/students/import-template", {
        headers: access ? { Authorization: `Bearer ${access}` } : {},
      });
      if (!res.ok) throw new Error("تعذر تنزيل النموذج");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "students_import_template.xlsx";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تنزيل النموذج");
    }
  };

  const handleImportFile = async (file: File) => {
    setImporting(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const access = localStorage.getItem("school_erp_access");
      const res = await fetch("/api/v1/students/import", {
        method: "POST",
        headers: access ? { Authorization: `Bearer ${access}` } : {},
        body: formData,
      });
      if (!res.ok) {
        throw new Error("تعذر استيراد الملف");
      }
      const result = (await res.json()) as { created: number; skipped: number };
      await fetchStudents(1, "");
      setPage(1);
      setSearch("");
      setSearchInput("");
      setError(null);
      alert(`تم إنشاء ${result.created}، تم تخطي ${result.skipped}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر استيراد الملف");
    } finally {
      setImporting(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>الطلاب</h2>
          <p className="muted">{data ? `الإجمالي: ${data.total}` : "جارٍ التحميل..."}</p>
        </div>
        {canManage && (
          <div className="form-actions">
            <button
              className="btn btn-primary"
              type="button"
              onClick={() => setShowForm((value) => !value)}
            >
              {showForm ? "إغلاق" : "إضافة طالب"}
            </button>
            <button
              className="btn"
              type="button"
              disabled={importing}
              onClick={() => fileInputRef.current?.click()}
            >
              {importing ? "جارٍ الاستيراد..." : "استيراد Excel"}
            </button>
            <button
              className="btn"
              type="button"
              onClick={() => void handleDownloadTemplate()}
            >
              نموذج الاستيراد
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls,.csv"
              style={{ display: "none" }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleImportFile(f);
              }}
            />
          </div>
        )}
      </div>

      {error && <div className="error-box">{error}</div>}

      {showForm && canManage && (
        <form className="card form-grid" onSubmit={(event) => void submitStudent(event)}>
          <label className="field">
            <span>الاسم الكامل</span>
            <input
              value={form.full_name}
              onChange={(event) => setForm({ ...form, full_name: event.target.value })}
              required
              minLength={2}
              placeholder="اسم الطالب"
            />
          </label>
          <label className="field">
            <span>تاريخ الميلاد</span>
            <input
              type="date"
              value={form.birth_date}
              onChange={(event) => setForm({ ...form, birth_date: event.target.value })}
            />
          </label>
          <label className="field">
            <span>الجنس</span>
            <select
              value={form.gender}
              onChange={(event) => setForm({ ...form, gender: event.target.value })}
            >
              <option value="">—</option>
              <option value="male">ذكر</option>
              <option value="female">أنثى</option>
            </select>
          </label>
          <label className="field">
            <span>الرقم القومي / الهوية</span>
            <input
              value={form.national_id}
              onChange={(event) => setForm({ ...form, national_id: event.target.value })}
            />
          </label>
          <label className="field">
            <span>تاريخ القبول</span>
            <input
              type="date"
              value={form.admission_date}
              onChange={(event) => setForm({ ...form, admission_date: event.target.value })}
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "جارٍ الحفظ..." : "حفظ الطالب"}
            </button>
          </div>
        </form>
      )}

      <form className="search-row" onSubmit={submitSearch}>
        <input
          value={searchInput}
          onChange={(event) => setSearchInput(event.target.value)}
          placeholder="بحث بالاسم أو رقم الطالب أو الهوية..."
        />
        <button className="btn" type="submit">
          بحث
        </button>
      </form>

      <div className="card table-card">
        <table className="table">
          <thead>
            <tr>
              <th>الرقم</th>
              <th>الاسم</th>
              <th>الجنس</th>
              <th>تاريخ الميلاد</th>
              <th>الحالة</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data && data.items.length > 0 ? (
              data.items.map((student) => (
                <tr key={student.id}>
                  <td>{student.student_no}</td>
                  <td>{student.full_name}</td>
                  <td>
                    {student.gender ? GENDER_LABELS[student.gender] ?? student.gender : "—"}
                  </td>
                  <td>{student.birth_date ?? "—"}</td>
                  <td>
                    <span className={`badge badge-${student.status}`}>
                      {STATUS_LABELS[student.status] ?? student.status}
                    </span>
                  </td>
                  <td>
                    <button className="btn" type="button" onClick={() => setAttachmentsStudent(student)}>
                      مرفقات
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={6} className="empty-cell">
                  لا يوجد طلاب بعد
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="pagination">
        <button
          className="btn"
          type="button"
          disabled={page <= 1}
          onClick={() => setPage((value) => Math.max(1, value - 1))}
        >
          السابق
        </button>
        <span className="muted">
          صفحة {page} من {totalPages}
        </span>
        <button
          className="btn"
          type="button"
          disabled={page >= totalPages}
          onClick={() => setPage((value) => value + 1)}
        >
          التالي
        </button>
      </div>

      {attachmentsStudent && (
        <div className="modal-backdrop" onClick={() => setAttachmentsStudent(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="page-head">
              <h3 style={{ margin: 0 }}>مرفقات: {attachmentsStudent.full_name}</h3>
              <button className="btn" type="button" onClick={() => setAttachmentsStudent(null)}>
                إغلاق
              </button>
            </div>
            <AttachmentsPanel entityType="student" entityId={attachmentsStudent.id} />
          </div>
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";

import { apiFetch } from "../api/client";

type Child = {
  student_id: number;
  student_no: string;
  full_name: string;
  section_name: string | null;
  academic_year_name: string | null;
};

type PortalMe = { children: Child[]; online_payment_enabled: boolean };

type PortalGradeRow = {
  subject_id: number;
  subject_name: string;
  weighted_score: number | null;
  letter: string | null;
  is_pass: boolean | null;
};

type PortalGrades = {
  student_id: number;
  full_name: string;
  term_id: number;
  rows: PortalGradeRow[];
};

type PortalAttendance = {
  student_id: number;
  full_name: string;
  from_date: string;
  to_date: string;
  present: number;
  absent: number;
  late: number;
  excused: number;
  total: number;
};

type PortalInvoice = {
  id: number;
  number: string;
  student_id: number;
  student_no: string;
  full_name: string;
  academic_year_id: number;
  term_id: number;
  status: "issued" | "paid" | "partially_paid" | "voided";
  total: number;
  paid_total: number;
  due_date: string;
  voided_at: string | null;
  voided_reason: string | null;
};

type PortalInvoices = {
  student_id: number;
  full_name: string;
  academic_year_id: number | null;
  rows: PortalInvoice[];
};

type Term = { id: number; name: string };

const STATUS_LABELS: Record<PortalInvoice["status"], string> = {
  issued: "صادرة",
  partially_paid: "مدفوعة جزئيًا",
  paid: "مدفوعة",
  voided: "ملغاة",
};

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Portal() {
  const [children, setChildren] = useState<Child[]>([]);
  const [onlinePayment, setOnlinePayment] = useState(false);
  const [selectedId, setSelectedId] = useState<number | "">("");
  const [terms, setTerms] = useState<Term[]>([]);
  const [termId, setTermId] = useState("");

  const [grades, setGrades] = useState<PortalGrades | null>(null);
  const [attendance, setAttendance] = useState<PortalAttendance | null>(null);
  const [invoices, setInvoices] = useState<PortalInvoices | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [payingId, setPayingId] = useState<number | null>(null);
  const [paymentNotice, setPaymentNotice] = useState<string | null>(null);
  const [paymentRefresh, setPaymentRefresh] = useState(0);

  const loadChildren = useCallback(async () => {
    const data = await apiFetch<PortalMe>("/portal/me");
    setChildren(data.children);
    setOnlinePayment(Boolean(data.online_payment_enabled));
    if (data.children.length > 0) {
      setSelectedId((current) =>
        current === "" || !data.children.some((child) => child.student_id === current)
          ? data.children[0].student_id
          : current,
      );
    }
  }, []);

  const loadTerms = useCallback(async (yearId: string) => {
    if (!yearId) {
      setTerms([]);
      return;
    }
    const list = await apiFetch<Term[]>(`/academic-years/${yearId}/terms`);
    setTerms(list);
    if (list.length > 0) setTermId(String(list[0].id));
  }, []);

  const loadYears = useCallback(async () => {
    const list =
      await apiFetch<{ id: number; name: string; is_active: boolean }[]>("/academic-years");
    return list;
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await loadChildren();
        if (!active) return;
        const years = await loadYears();
        const activeYear = years.find((year) => year.is_active) ?? years[0];
        if (activeYear) await loadTerms(String(activeYear.id));
        if (new URLSearchParams(window.location.search).get("payment") === "done") {
          setPaymentNotice("تم الدفع بنجاح");
          setPaymentRefresh((value) => value + 1);
          window.history.replaceState({}, "", "/portal");
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل بوابة الطالب");
      }
    })();
    return () => {
      active = false;
    };
  }, [loadChildren, loadTerms, loadYears]);

  useEffect(() => {
    if (selectedId === "") return;
    setLoading(true);
    setError(null);
    (async () => {
      try {
        const params = termId ? `?term_id=${termId}` : "";
        const [gradeData, attendanceData, invoiceData] = await Promise.all([
          apiFetch<PortalGrades>(`/portal/students/${selectedId}/grades${params}`),
          apiFetch<PortalAttendance>(`/portal/students/${selectedId}/attendance`),
          apiFetch<PortalInvoices>(`/portal/students/${selectedId}/invoices`),
        ]);
        setGrades(gradeData);
        setAttendance(attendanceData);
        setInvoices(invoiceData);
      } catch (err) {
        setError(err instanceof Error ? err.message : "تعذر تحميل بيانات الطالب");
      } finally {
        setLoading(false);
      }
    })();
  }, [selectedId, termId, paymentRefresh]);

  const currentChild = children.find((child) => child.student_id === selectedId) ?? null;

  if (children.length === 0) {
    return (
      <div className="card">
        <p className="muted">
          لا توجد طلاب مرتبطون بهذا الحساب. تواصل مع إدارة المدرسة لربط ولي الأمر أو الطالب.
        </p>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>بوابة الطالب وولي الأمر</h2>
          <p className="muted">بيانات الطالب المرتبطين بحسابك فقط: الدرجات، الحضور والفواتير.</p>
        </div>
      </div>

      {paymentNotice && (
        <div className="card" style={{ color: "green" }}>
          {paymentNotice}
        </div>
      )}
      {error && <div className="error-box">{error}</div>}

      <section className="card">
        <h3>الطالب</h3>
        <div className="form-grid">
          <label className="field">
            <span>اختر الطالب</span>
            <select
              value={selectedId}
              onChange={(event) => setSelectedId(Number(event.target.value))}
            >
              {children.map((child) => (
                <option key={child.student_id} value={child.student_id}>
                  {child.student_no} — {child.full_name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>الفصل</span>
            <select value={termId} onChange={(event) => setTermId(event.target.value)}>
              <option value="">اختر الفصل</option>
              {terms.map((term) => (
                <option key={term.id} value={term.id}>
                  {term.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {currentChild && (
          <p className="muted" style={{ marginTop: 8 }}>
            {currentChild.full_name} — القسم: {currentChild.section_name ?? "—"} — السنة:{" "}
            {currentChild.academic_year_name ?? "—"}
          </p>
        )}
      </section>

      {loading ? (
        <div className="card">
          <div className="muted">جارٍ التحميل...</div>
        </div>
      ) : (
        <>
          <section className="card">
            <h3>الدرجات — الفصل {termId}</h3>
            {grades && grades.rows.length > 0 ? (
              <div className="table-card">
                <table className="table">
                  <thead>
                    <tr>
                      <th>المادة</th>
                      <th>الدرجة النهائية</th>
                      <th>الحرف</th>
                      <th>ناجح</th>
                    </tr>
                  </thead>
                  <tbody>
                    {grades.rows.map((row) => (
                      <tr key={row.subject_id}>
                        <td>{row.subject_name}</td>
                        <td>
                          {row.weighted_score === null
                            ? "—"
                            : Number(row.weighted_score).toFixed(2)}
                        </td>
                        <td>{row.letter ?? "—"}</td>
                        <td>{row.is_pass === null ? "—" : row.is_pass ? "نعم" : "لا"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="muted">لا توجد نتائج لهذا الطالب في الفصل المختار.</div>
            )}
          </section>

          <section className="card">
            <h3>الملخص الدراسي</h3>
            {attendance && (
              <div className="stat-grid">
                <div className="stat-card">
                  <span className="stat-value">{attendance.present}</span>
                  <span className="stat-label">حاضر</span>
                </div>
                <div className="stat-card">
                  <span className="stat-value">{attendance.absent}</span>
                  <span className="stat-label">غائب</span>
                </div>
                <div className="stat-card">
                  <span className="stat-value">{attendance.late}</span>
                  <span className="stat-label">متأخر</span>
                </div>
                <div className="stat-card">
                  <span className="stat-value">{attendance.excused}</span>
                  <span className="stat-label">بإذن</span>
                </div>
                <div className="stat-card">
                  <span className="stat-value">{attendance.total}</span>
                  <span className="stat-label">إجمالي الأيام المسجلة</span>
                </div>
              </div>
            )}
            {attendance && (
              <p className="muted">
                الفترة: {attendance.from_date} → {attendance.to_date} — {attendance.full_name}
              </p>
            )}
          </section>

          <section className="card">
            <h3>الفواتير</h3>
            {invoices && invoices.rows.length > 0 ? (
              <div className="table-card">
                <table className="table">
                  <thead>
                    <tr>
                      <th>رقم الفاتورة</th>
                      <th>الإجمالي</th>
                      <th>المدفوع</th>
                      <th>المستحق</th>
                      <th>الحالة</th>
                      <th>استحقاق</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {invoices.rows.map((invoice) => (
                      <tr key={invoice.id}>
                        <td>{invoice.number}</td>
                        <td>{money(invoice.total)}</td>
                        <td>{money(invoice.paid_total)}</td>
                        <td>{money(invoice.total - invoice.paid_total)}</td>
                        <td>
                          <span className={`badge badge-${invoice.status}`}>
                            {STATUS_LABELS[invoice.status] ?? invoice.status}
                          </span>
                          {invoice.status === "voided" && invoice.voided_reason && (
                            <div className="muted" style={{ fontSize: 12 }}>
                              {invoice.voided_reason}
                            </div>
                          )}
                        </td>
                        <td>{invoice.due_date}</td>
                        <td>
                          {invoice.status !== "voided" &&
                            invoice.total - invoice.paid_total > 0.001 &&
                            (onlinePayment ? (
                              <button
                                className="btn btn-primary"
                                type="button"
                                disabled={payingId === invoice.id}
                                onClick={() => {
                                  setPayingId(invoice.id);
                                  setError(null);
                                  void (async () => {
                                    try {
                                      const res = await apiFetch<{
                                        checkout_url: string | null;
                                        provider: string;
                                        provider_ref: string;
                                      }>(`/portal/invoices/${invoice.id}/pay-online`, {
                                        method: "POST",
                                      });
                                      if (res.checkout_url) {
                                        window.location.href = res.checkout_url;
                                      } else if (res.provider === "mock") {
                                        await apiFetch(
                                          `/portal/payments/${res.provider_ref}/mock-complete`,
                                          { method: "POST" },
                                        );
                                        setPaymentNotice("تم الدفع بنجاح");
                                        setPaymentRefresh((n) => n + 1);
                                        await loadChildren();
                                      }
                                    } catch (err) {
                                      setError(
                                        err instanceof Error ? err.message : "تعذر بدء الدفع",
                                      );
                                    } finally {
                                      setPayingId(null);
                                    }
                                  })();
                                }}
                              >
                                {payingId === invoice.id ? "جارٍ..." : "دفع إلكتروني"}
                              </button>
                            ) : (
                              <span className="muted">السداد في المدرسة</span>
                            ))}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="muted">لا توجد فواتير لهذا الطالب.</div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

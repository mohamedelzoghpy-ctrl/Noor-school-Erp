import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiDownload, apiFetch, apiFetchPage } from "../api/client";
import Pagination from "../components/Pagination";
import type { FeeItem, FeePlan, Invoice, InvoiceSummary, JournalEntry } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type Year = { id: number; name: string; is_active: boolean };
type Term = { id: number; academic_year_id: number; name: string; seq: number };
type Student = { id: number; student_no: string; full_name: string };

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

const PAGE_SIZE = 20;

const statusLabel: Record<InvoiceSummary["status"], string> = {
  issued: "صادرة",
  partially_paid: "مدفوعة جزئيًا",
  paid: "مدفوعة",
  voided: "ملغاة",
};

export default function Fees() {
  const { can } = useAuth();
  const canManageFees = can("fees.manage");
  const canManageAccounting = can("accounting.manage");

  const [years, setYears] = useState<Year[]>([]);
  const [terms, setTerms] = useState<Term[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [yearId, setYearId] = useState("");
  const [termId, setTermId] = useState("");

  const [feeItems, setFeeItems] = useState<FeeItem[]>([]);
  const [plans, setPlans] = useState<FeePlan[]>([]);
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [invoicePage, setInvoicePage] = useState(1);
  const [invoiceTotal, setInvoiceTotal] = useState(0);
  const [journal, setJournal] = useState<JournalEntry[]>([]);
  const [journalPage, setJournalPage] = useState(1);
  const [journalTotal, setJournalTotal] = useState(0);

  const [itemName, setItemName] = useState("");
  const [itemAmount, setItemAmount] = useState("");

  const [invStudentId, setInvStudentId] = useState("");
  const [invDescription, setInvDescription] = useState("");
  const [invQuantity, setInvQuantity] = useState("1");
  const [invUnitPrice, setInvUnitPrice] = useState("");
  const [invDueDate, setInvDueDate] = useState("");
  const [invoiceLines, setInvoiceLines] = useState<
    { description: string; quantity: number; unit_price: number }[]
  >([]);

  const [journalLines, setJournalLines] = useState<
    { account_code: string; account_name: string; debit: number; credit: number }[]
  >([]);
  const [journalMemo, setJournalMemo] = useState("");

  const [voidTarget, setVoidTarget] = useState<InvoiceSummary | null>(null);
  const [voidReason, setVoidReason] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadYears = useCallback(async () => {
    const data = await apiFetch<Year[]>("/academic-years");
    setYears(data);
    const active = data.find((year) => year.is_active) ?? data[0];
    if (active) setYearId(String(active.id));
  }, []);

  const loadTerms = useCallback(async (year: string) => {
    setTerms([]);
    setTermId("");
    if (!year) return;
    const data = await apiFetch<Term[]>(`/academic-years/${year}/terms`);
    setTerms(data);
    if (data.length > 0) setTermId(String(data[0].id));
  }, []);

  const loadStudents = useCallback(async () => {
    const data = await apiFetch<{ items: Student[] }>("/students?page_size=100");
    setStudents(data.items);
  }, []);

  const loadFeeItems = useCallback(async (year: string) => {
    setFeeItems([]);
    if (!year) return;
    setFeeItems(await apiFetch<FeeItem[]>(`/fee-items?academic_year_id=${year}`));
  }, []);

  const loadPlans = useCallback(async (year: string) => {
    setPlans([]);
    if (!year) return;
    setPlans(await apiFetch<FeePlan[]>(`/fee-plans?academic_year_id=${year}`));
  }, []);

  const loadInvoices = useCallback(async (year: string, page = 1) => {
    if (!year) {
      setInvoices([]);
      setInvoiceTotal(0);
      return;
    }
    const result = await apiFetchPage<InvoiceSummary[]>(
      `/invoices?academic_year_id=${year}&page=${page}&page_size=${PAGE_SIZE}`,
    );
    setInvoices(result.data);
    setInvoiceTotal(result.total);
    setInvoicePage(result.page);
  }, []);

  const loadJournal = useCallback(async (page = 1) => {
    const result = await apiFetchPage<JournalEntry[]>(
      `/journal-entries?page=${page}&page_size=${PAGE_SIZE}`,
    );
    setJournal(result.data);
    setJournalTotal(result.total);
    setJournalPage(result.page);
  }, []);

  useEffect(() => {
    void loadYears().catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل السنوات"),
    );
  }, [loadYears]);

  useEffect(() => {
    if (!yearId) return;
    void loadTerms(yearId).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الفصول"),
    );
  }, [yearId, loadTerms]);

  useEffect(() => {
    if (!yearId) return;
    setInvoicePage(1);
    void Promise.all([loadFeeItems(yearId), loadPlans(yearId), loadStudents()]).catch(
      (err: unknown) => setError(err instanceof Error ? err.message : "تعذر تحميل البيانات"),
    );
  }, [yearId, loadFeeItems, loadPlans, loadStudents]);

  useEffect(() => {
    if (!yearId) return;
    void loadInvoices(yearId, invoicePage).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الفواتير"),
    );
  }, [yearId, invoicePage, loadInvoices]);

  useEffect(() => {
    void loadJournal(journalPage).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل القيود"),
    );
  }, [journalPage, loadJournal]);

  const addFeeItem = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!yearId) throw new Error("اختر السنة الدراسية أولًا");
      await apiFetch("/fee-items", {
        method: "POST",
        body: JSON.stringify({
          academic_year_id: Number(yearId),
          name: itemName,
          amount: Number(itemAmount),
        }),
      });
      setItemName("");
      setItemAmount("");
      await loadFeeItems(yearId);
      setMessage("تمت إضافة بند الرسوم");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة بند الرسوم");
    } finally {
      setBusy(false);
    }
  };

  const addLineToInvoice = () => {
    setInvoiceLines([
      ...invoiceLines,
      {
        description: invDescription || "بند رسوم",
        quantity: Number(invQuantity) || 1,
        unit_price: Number(invUnitPrice) || 0,
      },
    ]);
    setInvDescription("");
    setInvUnitPrice("");
  };

  const createInvoice = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!yearId || !termId) throw new Error("اختر السنة والفصل أولًا");
      if (!invStudentId) throw new Error("اختر الطالب");
      if (invoiceLines.length === 0) throw new Error("أضف سطرًا واحدًا على الأقل");
      // نحتاج معرّف التسجيل: نجلبه من قائمة الطلاب غير المتاحة، لذلك نستخدم أول تسجيل مطابق.
      // الواجهة تطلب اختيار الطالب فقط؛ نجلب التسجيل عبر تفاصيل الطالب.
      const student = students.find((row) => String(row.id) === invStudentId);
      if (!student) throw new Error("الطالب غير موجود");
      const detail = await apiFetch<{ enrollments: { id: number; academic_year_id: number }[] }>(
        `/students/${student.id}`,
      );
      const enrollment = detail.enrollments.find((row) => String(row.academic_year_id) === yearId);
      if (!enrollment) throw new Error("الطالب غير مسجّل في هذه السنة");

      await apiFetch("/invoices", {
        method: "POST",
        body: JSON.stringify({
          student_id: student.id,
          enrollment_id: enrollment.id,
          academic_year_id: Number(yearId),
          term_id: Number(termId),
          issue_date: new Date().toISOString().slice(0, 10),
          due_date:
            invDueDate ||
            (() => {
              const due = new Date();
              due.setDate(due.getDate() + 30);
              return due.toISOString().slice(0, 10);
            })(),
          lines: invoiceLines,
        }),
      });
      setInvoiceLines([]);
      setInvDescription("");
      setInvQuantity("1");
      setInvUnitPrice("");
      setInvDueDate("");
      await loadInvoices(yearId, invoicePage);
      setMessage("تمت إنشاء الفاتورة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إنشاء الفاتورة");
    } finally {
      setBusy(false);
    }
  };

  const payInvoice = async (invoiceId: number) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/invoices/${invoiceId}/pay`, { method: "POST" });
      await loadInvoices(yearId, invoicePage);
      await loadJournal(journalPage);
      setMessage("تم تسجيل الدفع والقيد المحاسبي");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الدفع");
    } finally {
      setBusy(false);
    }
  };

  const voidInvoice = async (event: FormEvent) => {
    event.preventDefault();
    if (!voidTarget) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const reason = voidReason.trim();
      if (!reason) throw new Error("اكتب سبب الإلغاء");
      await apiFetch(`/invoices/${voidTarget.id}/void`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      });
      setVoidTarget(null);
      setVoidReason("");
      await loadInvoices(yearId, invoicePage);
      await loadJournal(journalPage);
      setMessage(`تم إلغاء الفاتورة ${voidTarget.number} وعكس قيود الدفع`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إلغاء الفاتورة");
    } finally {
      setBusy(false);
    }
  };

  const addJournalLine = () => {
    setJournalLines([...journalLines, { account_code: "", account_name: "", debit: 0, credit: 0 }]);
  };

  const updateJournalLine = (
    index: number,
    field: "account_code" | "account_name" | "debit" | "credit",
    value: string | number,
  ) => {
    setJournalLines(
      journalLines.map((line, i) => (i === index ? { ...line, [field]: value } : line)),
    );
  };

  const createJournal = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (journalLines.length < 2) throw new Error("أضف صفين على الأقل للقيد");
      const valid = journalLines.filter(
        (line) => line.account_code && (line.debit > 0 || line.credit > 0),
      );
      if (valid.length < 2) throw new Error("كل صف يحتاج رمز حساب ومبلغ");
      const totalDebit = valid.reduce((sum, line) => sum + line.debit, 0);
      const totalCredit = valid.reduce((sum, line) => sum + line.credit, 0);
      if (totalDebit !== totalCredit)
        throw new Error("القيد غير متوازن: مجموع المدين لا يساوي مجموع الدائن");

      await apiFetch("/journal-entries", {
        method: "POST",
        body: JSON.stringify({
          number: `JRN-${Date.now()}`,
          entry_date: new Date().toISOString().slice(0, 10),
          kind: "other",
          memo: journalMemo || null,
          lines: valid,
        }),
      });
      setJournalLines([]);
      setJournalMemo("");
      await loadJournal(journalPage);
      setMessage("تمت إضافة القيد المحاسبي");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة القيد");
    } finally {
      setBusy(false);
    }
  };

  const downloadInvoicePdf = async (invoice: InvoiceSummary) => {
    setError(null);
    try {
      await apiDownload(`/invoices/${invoice.id}/pdf`, `invoice-${invoice.number}.pdf`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تنزيل الملف");
    }
  };

  const invoiceDetail = async (invoiceId: number) => {
    try {
      const detail = await apiFetch<Invoice>(`/invoices/${invoiceId}`);
      // نعرض نافذة مبسّطة باستخدام message مؤقت
      const lines = detail.lines
        .map((line) => `${line.description} × ${line.quantity} = ${money(line.total)}`)
        .join(" | ");
      const installments = detail.installments
        .map((item) => `${item.due_date}: ${money(item.amount)} (مدفوع ${money(item.paid_amount)})`)
        .join(" | ");
      setMessage(
        `فاتورة ${detail.number} — الإجمالي ${money(detail.total)} — المدفوع ${money(detail.paid_total)}\n${lines}\n${installments}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الفاتورة");
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>الرسوم والمحاسبة</h2>
          <p className="muted">بنود وخطط رسوم، فواتير بأقساط، وقيود محاسبية متوازنة.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>السنة والفصل</h3>
        <div className="form-grid">
          <label className="field">
            <span>السنة الدراسية</span>
            <select value={yearId} onChange={(event) => setYearId(event.target.value)}>
              <option value="">اختر السنة</option>
              {years.map((year) => (
                <option key={year.id} value={year.id}>
                  {year.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>الفصل الدراسي</span>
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
      </section>

      <section className="card">
        <h3>بنود الرسوم</h3>
        {canManageFees && (
          <form className="form-grid" onSubmit={(event) => void addFeeItem(event)}>
            <label className="field">
              <span>اسم البند</span>
              <input
                value={itemName}
                onChange={(event) => setItemName(event.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="field">
              <span>المبلغ</span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={itemAmount}
                onChange={(event) => setItemAmount(event.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة بند
              </button>
            </div>
          </form>
        )}
        {feeItems.length === 0 ? (
          <div className="muted">لا توجد بنود رسوم لهذه السنة.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>البند</th>
                  <th>المبلغ</th>
                  <th>متكرر</th>
                </tr>
              </thead>
              <tbody>
                {feeItems.map((item) => (
                  <tr key={item.id}>
                    <td>{item.name}</td>
                    <td>{money(item.amount)}</td>
                    <td>{item.is_recurring ? "نعم" : "لا"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {plans.length > 0 && (
          <ul className="hint-list">
            {plans.map((plan) => (
              <li key={plan.id}>
                خطة: {plan.name} ({plan.items.length} بند)
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <h3>فاتورة جديدة</h3>
        {canManageFees ? (
          <form onSubmit={(event) => void createInvoice(event)}>
            <div className="form-grid">
              <label className="field">
                <span>الطالب</span>
                <select
                  value={invStudentId}
                  onChange={(event) => setInvStudentId(event.target.value)}
                  required
                >
                  <option value="">اختر الطالب</option>
                  {students.map((student) => (
                    <option key={student.id} value={student.id}>
                      {student.student_no} — {student.full_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>تاريخ الاستحقاق</span>
                <input
                  type="date"
                  value={invDueDate}
                  onChange={(event) => setInvDueDate(event.target.value)}
                />
              </label>
            </div>

            <div className="form-grid" style={{ marginTop: 12 }}>
              <label className="field">
                <span>وصف السطر</span>
                <input
                  value={invDescription}
                  onChange={(event) => setInvDescription(event.target.value)}
                  placeholder="مثال: رسوم صف"
                />
              </label>
              <label className="field">
                <span>الكمية</span>
                <input
                  type="number"
                  min="1"
                  value={invQuantity}
                  onChange={(event) => setInvQuantity(event.target.value)}
                />
              </label>
              <label className="field">
                <span>سعر الوحدة</span>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={invUnitPrice}
                  onChange={(event) => setInvUnitPrice(event.target.value)}
                />
              </label>
              <div className="form-actions">
                <button type="button" className="btn" onClick={addLineToInvoice}>
                  إضافة سطر
                </button>
              </div>
            </div>

            {invoiceLines.length > 0 && (
              <div className="table-card" style={{ marginTop: 12 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>الوصف</th>
                      <th>الكمية</th>
                      <th>السعر</th>
                      <th>الإجمالي</th>
                    </tr>
                  </thead>
                  <tbody>
                    {invoiceLines.map((line, index) => (
                      <tr key={index}>
                        <td>{line.description}</td>
                        <td>{line.quantity}</td>
                        <td>{money(line.unit_price)}</td>
                        <td>{money(line.quantity * line.unit_price)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="form-actions" style={{ marginTop: 12 }}>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إنشاء الفاتورة
              </button>
            </div>
          </form>
        ) : (
          <div className="muted">لإدارة الفواتير تحتاج صلاحية إدارة الرسوم.</div>
        )}
      </section>

      <section className="card">
        <h3>الفواتير</h3>
        {voidTarget && (
          <form
            className="form-grid"
            onSubmit={(event) => void voidInvoice(event)}
            style={{ marginBottom: 12 }}
          >
            <label className="field">
              <span>سبب إلغاء الفاتورة {voidTarget.number}</span>
              <input
                value={voidReason}
                onChange={(event) => setVoidReason(event.target.value)}
                required
                maxLength={255}
                placeholder="مثال: فاتورة خاطئة"
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-danger" type="submit" disabled={busy}>
                تأكيد الإلغاء
              </button>
              <button
                className="btn"
                type="button"
                onClick={() => {
                  setVoidTarget(null);
                  setVoidReason("");
                }}
              >
                تراجع
              </button>
            </div>
          </form>
        )}
        {invoices.length === 0 ? (
          <div className="muted">لا توجد فواتير بعد.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>رقم الفاتورة</th>
                  <th>الطالب</th>
                  <th>الإجمالي</th>
                  <th>المدفوع</th>
                  <th>الحالة</th>
                  <th>استحقاق</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {invoices.map((invoice) => (
                  <tr key={invoice.id}>
                    <td>{invoice.number}</td>
                    <td>
                      {invoice.student_no} — {invoice.full_name}
                    </td>
                    <td>{money(invoice.total)}</td>
                    <td>{money(invoice.paid_total)}</td>
                    <td>
                      <span className={`badge badge-${invoice.status}`}>
                        {statusLabel[invoice.status]}
                      </span>
                      {invoice.status === "voided" && (
                        <div className="muted" style={{ fontSize: 12 }}>
                          {invoice.voided_reason ?? "—"}
                          {invoice.voided_at ? ` — ${invoice.voided_at.slice(0, 10)}` : ""}
                        </div>
                      )}
                    </td>
                    <td>{invoice.due_date}</td>
                    <td>
                      <div className="form-actions">
                        <button
                          type="button"
                          className="btn btn-small"
                          onClick={() => void invoiceDetail(invoice.id)}
                        >
                          تفاصيل
                        </button>
                        <button
                          type="button"
                          className="btn btn-small"
                          onClick={() => void downloadInvoicePdf(invoice)}
                        >
                          PDF
                        </button>
                        {canManageAccounting &&
                          invoice.status !== "paid" &&
                          invoice.status !== "voided" && (
                            <button
                              type="button"
                              className="btn btn-small btn-primary"
                              disabled={busy}
                              onClick={() => void payInvoice(invoice.id)}
                            >
                              دفع
                            </button>
                          )}
                        {canManageAccounting && invoice.status !== "voided" && (
                          <button
                            type="button"
                            className="btn btn-small btn-danger"
                            disabled={busy}
                            onClick={() => {
                              setVoidTarget(invoice);
                              setVoidReason("");
                            }}
                          >
                            إلغاء
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={invoicePage}
              pageSize={PAGE_SIZE}
              total={invoiceTotal}
              onPageChange={setInvoicePage}
            />
          </div>
        )}
      </section>

      <section className="card">
        <h3>قيد محاسبي جديد</h3>
        {canManageAccounting ? (
          <form onSubmit={(event) => void createJournal(event)}>
            <label className="field">
              <span>الملخص</span>
              <input value={journalMemo} onChange={(event) => setJournalMemo(event.target.value)} />
            </label>
            {journalLines.map((line, index) => (
              <div className="form-grid" key={index} style={{ marginTop: 8 }}>
                <label className="field">
                  <span>رمز الحساب</span>
                  <input
                    value={line.account_code}
                    onChange={(event) =>
                      updateJournalLine(index, "account_code", event.target.value)
                    }
                    placeholder="1000"
                  />
                </label>
                <label className="field">
                  <span>اسم الحساب</span>
                  <input
                    value={line.account_name}
                    onChange={(event) =>
                      updateJournalLine(index, "account_name", event.target.value)
                    }
                  />
                </label>
                <label className="field">
                  <span>مدين</span>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={line.debit || ""}
                    onChange={(event) =>
                      updateJournalLine(index, "debit", Number(event.target.value))
                    }
                  />
                </label>
                <label className="field">
                  <span>دائن</span>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={line.credit || ""}
                    onChange={(event) =>
                      updateJournalLine(index, "credit", Number(event.target.value))
                    }
                  />
                </label>
              </div>
            ))}
            <div className="form-actions" style={{ marginTop: 8 }}>
              <button type="button" className="btn" onClick={addJournalLine}>
                إضافة صف
              </button>
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة القيد
              </button>
            </div>
          </form>
        ) : (
          <div className="muted">لإضافة قيود محاسبية تحتاج صلاحية المحاسبة.</div>
        )}
      </section>

      <section className="card">
        <h3>القيود المحاسبية</h3>
        {journal.length === 0 ? (
          <div className="muted">لا توجد قيود بعد.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>الرقم</th>
                  <th>التاريخ</th>
                  <th>الملخص</th>
                  <th>مدين</th>
                  <th>دائن</th>
                  <th>متوازن</th>
                </tr>
              </thead>
              <tbody>
                {journal.map((entry) => (
                  <tr key={entry.id}>
                    <td>{entry.number}</td>
                    <td>{entry.entry_date}</td>
                    <td>{entry.memo ?? "—"}</td>
                    <td>{money(entry.total_debit)}</td>
                    <td>{money(entry.total_credit)}</td>
                    <td>{entry.total_debit === entry.total_credit ? "نعم" : "لا"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={journalPage}
              pageSize={PAGE_SIZE}
              total={journalTotal}
              onPageChange={setJournalPage}
            />
          </div>
        )}
      </section>
    </div>
  );
}

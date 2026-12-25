import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch, apiFetchPage } from "../api/client";
import Pagination from "../components/Pagination";
import PrintPreviewButton from "../components/PrintPreviewButton";
import { useAuth } from "../auth/AuthContext";

type Expense = {
  id: number;
  expense_date: string;
  category: string;
  description: string;
  amount: number | string;
  payment_method: string;
  beneficiary: string | null;
  reference: string | null;
  journal_entry_id: number | null;
};

type TrialBalanceRow = {
  account_code: string;
  account_name: string;
  debit: number | string;
  credit: number | string;
  balance: number | string;
};

type TrialBalance = {
  rows: TrialBalanceRow[];
  total_debit: number | string;
  total_credit: number | string;
};

type LedgerRow = {
  entry_id: number;
  entry_number: string;
  entry_date: string;
  kind: string;
  memo: string | null;
  debit: number | string;
  credit: number | string;
  balance: number | string;
};

type Ledger = {
  account_code: string;
  rows: LedgerRow[];
  total_debit: number | string;
  total_credit: number | string;
};

const PAGE_SIZE = 20;
const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;
const today = () => new Date().toISOString().slice(0, 10);

export default function Accounting() {
  const { can } = useAuth();
  const canView = can("accounting.view");
  const canManage = can("accounting.manage");

  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [expensesPage, setExpensesPage] = useState(1);
  const [expensesTotal, setExpensesTotal] = useState(0);
  const [filterFrom, setFilterFrom] = useState("");
  const [filterTo, setFilterTo] = useState("");

  const [expenseDate, setExpenseDate] = useState(today);
  const [category, setCategory] = useState("");
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("cash");
  const [beneficiary, setBeneficiary] = useState("");
  const [reference, setReference] = useState("");

  const [tb, setTb] = useState<TrialBalance | null>(null);
  const [tbFrom, setTbFrom] = useState("");
  const [tbTo, setTbTo] = useState("");

  const [accountCode, setAccountCode] = useState("1000");
  const [ledger, setLedger] = useState<Ledger | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadExpenses = useCallback(
    async (page = 1) => {
      const params = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
      if (filterFrom) params.set("from_date", filterFrom);
      if (filterTo) params.set("to_date", filterTo);
      const result = await apiFetchPage<Expense[]>(`/expenses?${params.toString()}`);
      setExpenses(result.data);
      setExpensesTotal(result.total);
      setExpensesPage(result.page);
    },
    [filterFrom, filterTo],
  );

  const loadTrialBalance = useCallback(
    async (from = tbFrom, to = tbTo) => {
      const params = new URLSearchParams();
      if (from) params.set("from_date", from);
      if (to) params.set("to_date", to);
      const query = params.toString();
      setTb(await apiFetch<TrialBalance>(`/accounting/trial-balance${query ? `?${query}` : ""}`));
    },
    [tbFrom, tbTo],
  );

  const loadLedger = useCallback(async () => {
    if (!accountCode.trim()) return;
    const params = new URLSearchParams({ account_code: accountCode.trim() });
    if (tbFrom) params.set("from_date", tbFrom);
    if (tbTo) params.set("to_date", tbTo);
    setLedger(await apiFetch<Ledger>(`/accounting/ledger?${params.toString()}`));
  }, [accountCode, tbFrom, tbTo]);

  useEffect(() => {
    if (!canView) return;
    void loadExpenses(1).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل المصروفات"),
    );
    void loadTrialBalance("", "").catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل ميزان المراجعة"),
    );
  }, [canView, loadExpenses, loadTrialBalance]);

  const createExpense = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/expenses", {
        method: "POST",
        body: JSON.stringify({
          expense_date: expenseDate,
          category,
          description,
          amount: Number(amount),
          payment_method: paymentMethod,
          beneficiary: beneficiary || null,
          reference: reference || null,
        }),
      });
      setCategory("");
      setDescription("");
      setAmount("");
      setBeneficiary("");
      setReference("");
      await loadExpenses(1);
      await loadTrialBalance();
      setMessage("تم تسجيل المصروف وإنشاء القيد المحاسبي");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل المصروف");
    } finally {
      setBusy(false);
    }
  };

  const showTrialBalance = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      await loadTrialBalance();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل ميزان المراجعة");
    }
  };

  const showLedger = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      await loadLedger();
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل دفتر الأستاذ");
    }
  };

  if (!canView) {
    return <div className="card">لا تملك صلاحية عرض المحاسبة.</div>;
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>المحاسبة والمصروفات</h2>
          <p className="muted">تسجيل المصروفات بقيود متوازنة، ميزان المراجعة، ودفتر الأستاذ.</p>
        </div>
        <PrintPreviewButton />
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>المصروفات</h3>
        {canManage && (
          <form className="form-grid" onSubmit={(event) => void createExpense(event)}>
            <label className="field">
              <span>التاريخ</span>
              <input
                type="date"
                value={expenseDate}
                max={today()}
                onChange={(event) => setExpenseDate(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>التصنيف</span>
              <input
                value={category}
                onChange={(event) => setCategory(event.target.value)}
                minLength={2}
                required
                placeholder="نظافة، كهرباء، صيانة..."
              />
            </label>
            <label className="field">
              <span>الوصف</span>
              <input
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                minLength={2}
                required
              />
            </label>
            <label className="field">
              <span>المبلغ</span>
              <input
                type="number"
                min="0.01"
                step="0.01"
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>طريقة الدفع</span>
              <select
                value={paymentMethod}
                onChange={(event) => setPaymentMethod(event.target.value)}
              >
                <option value="cash">نقدي</option>
                <option value="bank">بنك</option>
              </select>
            </label>
            <label className="field">
              <span>المستفيد (اختياري)</span>
              <input value={beneficiary} onChange={(event) => setBeneficiary(event.target.value)} />
            </label>
            <label className="field">
              <span>المرجع (اختياري)</span>
              <input value={reference} onChange={(event) => setReference(event.target.value)} />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                {busy ? "جارٍ الحفظ..." : "تسجيل المصروف"}
              </button>
            </div>
          </form>
        )}
        {!canManage && <p className="muted">تسجيل المصروفات يحتاج صلاحية إدارة المحاسبة.</p>}

        <div className="form-grid" style={{ marginTop: 12 }}>
          <label className="field">
            <span>من تاريخ</span>
            <input
              type="date"
              value={filterFrom}
              onChange={(event) => setFilterFrom(event.target.value)}
            />
          </label>
          <label className="field">
            <span>إلى تاريخ</span>
            <input
              type="date"
              value={filterTo}
              onChange={(event) => setFilterTo(event.target.value)}
            />
          </label>
          <div className="form-actions">
            <button className="btn" type="button" onClick={() => void loadExpenses(1)}>
              تصفية
            </button>
          </div>
        </div>

        {expenses.length === 0 ? (
          <div className="muted">لا توجد مصروفات.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>التاريخ</th>
                  <th>التصنيف</th>
                  <th>الوصف</th>
                  <th>المبلغ</th>
                  <th>طريقة الدفع</th>
                  <th>المستفيد</th>
                  <th>قيد محاسبي</th>
                </tr>
              </thead>
              <tbody>
                {expenses.map((item) => (
                  <tr key={item.id}>
                    <td>{item.expense_date}</td>
                    <td>{item.category}</td>
                    <td>{item.description}</td>
                    <td>{money(item.amount)}</td>
                    <td>{item.payment_method === "bank" ? "بنك" : "نقدي"}</td>
                    <td>{item.beneficiary ?? "—"}</td>
                    <td>{item.journal_entry_id ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={expensesPage}
              pageSize={PAGE_SIZE}
              total={expensesTotal}
              onPageChange={(next) => void loadExpenses(next)}
            />
          </div>
        )}
      </section>

      <section className="card">
        <h3>ميزان المراجعة</h3>
        <form className="form-grid" onSubmit={(event) => void showTrialBalance(event)}>
          <label className="field">
            <span>من تاريخ</span>
            <input type="date" value={tbFrom} onChange={(event) => setTbFrom(event.target.value)} />
          </label>
          <label className="field">
            <span>إلى تاريخ</span>
            <input type="date" value={tbTo} onChange={(event) => setTbTo(event.target.value)} />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit">
              عرض الميزان
            </button>
          </div>
        </form>

        {!tb || tb.rows.length === 0 ? (
          <div className="muted">لا توجد قيود محاسبية بعد.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>رمز الحساب</th>
                  <th>اسم الحساب</th>
                  <th>مدين</th>
                  <th>دائن</th>
                  <th>الرصيد</th>
                </tr>
              </thead>
              <tbody>
                {tb.rows.map((row) => (
                  <tr key={row.account_code}>
                    <td>{row.account_code}</td>
                    <td>{row.account_name}</td>
                    <td>{money(row.debit)}</td>
                    <td>{money(row.credit)}</td>
                    <td>{money(row.balance)}</td>
                  </tr>
                ))}
                <tr>
                  <td colSpan={2}>
                    <strong>الإجمالي</strong>
                  </td>
                  <td>
                    <strong>{money(tb.total_debit)}</strong>
                  </td>
                  <td>
                    <strong>{money(tb.total_credit)}</strong>
                  </td>
                  <td>
                    <strong>
                      {money(Number(tb.total_debit) - Number(tb.total_credit)) === "0.00"
                        ? "متوازن"
                        : "غير متوازن"}
                    </strong>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h3>دفتر الأستاذ (كشف حساب)</h3>
        <form className="form-grid" onSubmit={(event) => void showLedger(event)}>
          <label className="field">
            <span>رمز الحساب</span>
            <input
              value={accountCode}
              onChange={(event) => setAccountCode(event.target.value)}
              required
              placeholder="1000"
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit">
              عرض الكشف
            </button>
          </div>
        </form>

        {ledger && (
          <>
            {ledger.rows.length === 0 ? (
              <div className="muted">لا توجد حركات على هذا الحساب.</div>
            ) : (
              <div className="table-card">
                <table className="table">
                  <thead>
                    <tr>
                      <th>التاريخ</th>
                      <th>رقم القيد</th>
                      <th>النوع</th>
                      <th>البيان</th>
                      <th>مدين</th>
                      <th>دائن</th>
                      <th>الرصيد</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.rows.map((row) => (
                      <tr key={`${row.entry_id}-${row.entry_number}-${row.debit}-${row.credit}`}>
                        <td>{row.entry_date}</td>
                        <td>{row.entry_number}</td>
                        <td>{row.kind}</td>
                        <td>{row.memo ?? "—"}</td>
                        <td>{money(row.debit)}</td>
                        <td>{money(row.credit)}</td>
                        <td>{money(row.balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="muted" style={{ marginTop: 8 }}>
              إجمالي مدين: {money(ledger.total_debit)} — إجمالي دائن: {money(ledger.total_credit)}
            </p>
          </>
        )}
      </section>
    </div>
  );
}

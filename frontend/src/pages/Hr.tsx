import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch, apiFetchPage } from "../api/client";
import Pagination from "../components/Pagination";
import { useAuth } from "../auth/AuthContext";
import type {
  PayrollRunOut,
  PayrollRunSummary,
  StaffAttendanceSheet,
  StaffLeave,
} from "../api/hrTypes";

type Staff = {
  id: number;
  full_name: string;
  employee_no: string | null;
  job_title: string | null;
};

const STATUS_LABELS: Record<string, string> = {
  present: "حاضر",
  absent: "غائب",
  late: "متأخر",
  excused: "بإذن",
};

const LEAVE_TYPE_LABELS: Record<string, string> = {
  annual: "سنوية",
  sick: "مرضية",
  unpaid: "بدون راتب",
  other: "أخرى",
};

const LEAVE_STATUS_LABELS: Record<string, string> = {
  pending: "بانتظار القرار",
  approved: "موافق",
  rejected: "مرفوض",
};

const RUNS_PAGE_SIZE = 20;

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Hr() {
  const { can } = useAuth();
  const canManageStaff = can("staff.manage");
  const canViewPayroll = can("payroll.view");
  const canApprovePayroll = can("payroll.manage") || can("accounting.manage");

  const [staff, setStaff] = useState<Staff[]>([]);
  const [attendance, setAttendance] = useState<StaffAttendanceSheet | null>(null);
  const [attendanceDate, setAttendanceDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [leaves, setLeaves] = useState<StaffLeave[]>([]);
  const [runs, setRuns] = useState<PayrollRunSummary[]>([]);
  const [runsPage, setRunsPage] = useState(1);
  const [runsTotal, setRunsTotal] = useState(0);
  const [activeRun, setActiveRun] = useState<PayrollRunOut | null>(null);

  const [leaveStaffId, setLeaveStaffId] = useState("");
  const [leaveType, setLeaveType] = useState("annual");
  const [leaveStart, setLeaveStart] = useState("");
  const [leaveEnd, setLeaveEnd] = useState("");
  const [leaveReason, setLeaveReason] = useState("");

  const [payrollMonth, setPayrollMonth] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  });
  const [payrollDetails, setPayrollDetails] = useState(false);
  const [applyAttendance, setApplyAttendance] = useState(true);

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadStaff = useCallback(async () => {
    const data = await apiFetch<Staff[]>("/staff");
    setStaff(data);
    return data;
  }, []);

  const loadAttendance = useCallback(async (date: string) => {
    const data = await apiFetch<StaffAttendanceSheet>(`/hr/attendance?attendance_date=${date}`);
    setAttendance(data);
  }, []);

  const loadLeaves = useCallback(async () => {
    setLeaves(await apiFetch<StaffLeave[]>("/hr/leaves"));
  }, []);

  const loadRuns = useCallback(async (page = 1) => {
    const result = await apiFetchPage<PayrollRunSummary[]>(
      `/hr/payroll-runs?page=${page}&page_size=${RUNS_PAGE_SIZE}`,
    );
    setRuns(result.data);
    setRunsTotal(result.total);
    setRunsPage(result.page);
  }, []);

  const loadRun = useCallback(async (runId: number) => {
    const data = await apiFetch<PayrollRunOut>(`/hr/payroll-runs/${runId}`);
    setActiveRun(data);
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await loadStaff();
        if (!active) return;
        if (data.length > 0) {
          setLeaveStaffId(String(data[0].id));
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل الموظفين");
      }
    })();
    return () => {
      active = false;
    };
  }, [loadStaff]);

  useEffect(() => {
    if (!attendanceDate) return;
    void loadAttendance(attendanceDate).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الحضور"),
    );
  }, [attendanceDate, loadAttendance]);

  useEffect(() => {
    void loadLeaves().catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الإجازات"),
    );
  }, [loadLeaves]);

  useEffect(() => {
    void loadRuns(runsPage).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الرواتب"),
    );
  }, [runsPage, loadRuns]);

  const saveAttendance = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!attendance) throw new Error("لا يوجد كشف");
      const records = attendance.items
        .filter((row) => row.status !== null)
        .map((row) => ({ staff_id: row.staff_id, status: row.status, notes: row.notes }));
      if (records.length === 0) throw new Error("اختر حالة موظف واحد على الأقل");
      await apiFetch("/hr/attendance", {
        method: "PUT",
        body: JSON.stringify({ attendance_date: attendanceDate, records }),
      });
      await loadAttendance(attendanceDate);
      setMessage(`تم حفظ حضور ${records.length} موظف`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ الحضور");
    } finally {
      setBusy(false);
    }
  };

  const createLeave = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!leaveStaffId) throw new Error("اختر الموظف");
      if (!leaveStart || !leaveEnd) throw new Error("اختر تاريخي البداية والنهاية");
      await apiFetch("/hr/leaves", {
        method: "POST",
        body: JSON.stringify({
          staff_id: Number(leaveStaffId),
          leave_type: leaveType,
          start_date: leaveStart,
          end_date: leaveEnd,
          reason: leaveReason || null,
        }),
      });
      setLeaveStart("");
      setLeaveEnd("");
      setLeaveReason("");
      await loadLeaves();
      setMessage("تم إرسال طلب الإجازة للموافقة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إرسال طلب الإجازة");
    } finally {
      setBusy(false);
    }
  };

  const decideLeave = async (leave: StaffLeave, status: "approved" | "rejected") => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/hr/leaves/${leave.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await loadLeaves();
      setMessage(status === "approved" ? "تمت الموافقة على الإجازة" : "تم رفض طلب الإجازة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر قرار طلب الإجازة");
    } finally {
      setBusy(false);
    }
  };

  const createRun = async () => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await apiFetch<PayrollRunOut>("/hr/payroll-runs", {
        method: "POST",
        body: JSON.stringify({ month: payrollMonth, apply_attendance: applyAttendance }),
      });
      setActiveRun(created);
      setPayrollDetails(true);
      await loadRuns(1);
      setMessage(`تم إنشاء مسير رواتب ${payrollMonth}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إنشاء مسير الرواتب");
    } finally {
      setBusy(false);
    }
  };

  const editItem = async (
    runId: number,
    itemId: number,
    base_salary: number,
    bonuses: number,
    deductions: number,
  ) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/hr/payroll-runs/${runId}/items/${itemId}`, {
        method: "PATCH",
        body: JSON.stringify({ base_salary, bonuses, deductions }),
      });
      if (activeRun) await loadRun(activeRun.id);
      await loadRuns(runsPage);
      setMessage("تم تحديث سطر الراتب");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحديث سطر الراتب");
    } finally {
      setBusy(false);
    }
  };

  const approveRun = async (runId: number) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const approved = await apiFetch<PayrollRunOut>(`/hr/payroll-runs/${runId}/approve`, {
        method: "POST",
      });
      setActiveRun(approved);
      setPayrollDetails(true);
      await loadRuns(runsPage);
      setMessage(
        `تمت الموافقة على المسير وإنشاء القيد المحاسبي ${approved.journal_entry_id ?? "—"}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر الموافقة على المسير");
    } finally {
      setBusy(false);
    }
  };

  const deleteRun = async (runId: number) => {
    if (!window.confirm("حذف مسير الرواتب غير المعتمد؟")) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/hr/payroll-runs/${runId}`, { method: "DELETE" });
      setActiveRun(null);
      setPayrollDetails(false);
      await loadRuns(runsPage);
      setMessage("تم حذف مسير الرواتب");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حذف مسير الرواتب");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>إدارة الموظفين</h2>
          <p className="muted">حضور الموظفين، طلبات الإجازات، ومسير الرواتب.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>حضور الموظفين</h3>
        {canManageStaff ? (
          <form className="form-grid" onSubmit={(event) => void saveAttendance(event)}>
            <label className="field">
              <span>التاريخ</span>
              <input
                type="date"
                value={attendanceDate}
                max={new Date().toISOString().slice(0, 10)}
                onChange={(event) => setAttendanceDate(event.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                حفظ الحضور
              </button>
            </div>
          </form>
        ) : (
          <p className="muted">تعديل الحضور يحتاج صلاحية إدارة الموظفين.</p>
        )}

        {attendance ? (
          attendance.items.length === 0 ? (
            <div className="muted">لا يوجد موظفون نشطون.</div>
          ) : (
            <div className="table-card">
              <table className="table">
                <thead>
                  <tr>
                    <th>رقم الموظف</th>
                    <th>الاسم</th>
                    <th>المسمى</th>
                    <th>الحالة</th>
                    <th>ملاحظات</th>
                  </tr>
                </thead>
                <tbody>
                  {attendance.items.map((row) => (
                    <tr key={row.staff_id}>
                      <td>{row.employee_no ?? "—"}</td>
                      <td>{row.full_name}</td>
                      <td>{row.job_title ?? "—"}</td>
                      <td>
                        <select
                          disabled={!canManageStaff}
                          value={row.status ?? ""}
                          onChange={(event) =>
                            setAttendance({
                              ...attendance,
                              items: attendance.items.map((item) =>
                                item.staff_id === row.staff_id
                                  ? {
                                      ...item,
                                      status:
                                        event.target.value === ""
                                          ? null
                                          : (event.target.value as
                                              "present" | "absent" | "late" | "excused"),
                                      notes: event.target.value === "" ? null : item.notes,
                                    }
                                  : item,
                              ),
                            })
                          }
                        >
                          <option value="">—</option>
                          {Object.entries(STATUS_LABELS).map(([value, label]) => (
                            <option key={value} value={value}>
                              {label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td>
                        <input
                          disabled={!canManageStaff}
                          value={row.notes ?? ""}
                          placeholder="ملاحظة"
                          onChange={(event) =>
                            setAttendance({
                              ...attendance,
                              items: attendance.items.map((item) =>
                                item.staff_id === row.staff_id
                                  ? { ...item, notes: event.target.value }
                                  : item,
                              ),
                            })
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : (
          <div className="muted">جارٍ التحميل...</div>
        )}
      </section>

      <section className="card">
        <h3>طلبات الإجازة</h3>
        {canManageStaff && (
          <form className="form-grid" onSubmit={(event) => void createLeave(event)}>
            <label className="field">
              <span>الموظف</span>
              <select
                value={leaveStaffId}
                onChange={(event) => setLeaveStaffId(event.target.value)}
                required
              >
                <option value="">اختر الموظف</option>
                {staff.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.full_name} ({member.employee_no ?? "—"})
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>نوع الإجازة</span>
              <select value={leaveType} onChange={(event) => setLeaveType(event.target.value)}>
                {Object.entries(LEAVE_TYPE_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>من تاريخ</span>
              <input
                type="date"
                value={leaveStart}
                onChange={(event) => setLeaveStart(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>إلى تاريخ</span>
              <input
                type="date"
                value={leaveEnd}
                onChange={(event) => setLeaveEnd(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>السبب (اختياري)</span>
              <input value={leaveReason} onChange={(event) => setLeaveReason(event.target.value)} />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إرسال الطلب
              </button>
            </div>
          </form>
        )}

        {leaves.length === 0 ? (
          <div className="muted">لا توجد طلبات إجازة.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>الموظف</th>
                  <th>النوع</th>
                  <th>من</th>
                  <th>إلى</th>
                  <th>السبب</th>
                  <th>الحالة</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {leaves.map((leave) => (
                  <tr key={leave.id}>
                    <td>{leave.staff_name ?? `موظف #${leave.staff_id}`}</td>
                    <td>{LEAVE_TYPE_LABELS[leave.leave_type] ?? leave.leave_type}</td>
                    <td>{leave.start_date}</td>
                    <td>{leave.end_date}</td>
                    <td>{leave.reason ?? "—"}</td>
                    <td>
                      <span className={`badge badge-${leave.status}`}>
                        {LEAVE_STATUS_LABELS[leave.status] ?? leave.status}
                      </span>
                    </td>
                    <td>
                      {leave.status === "pending" && canManageStaff && (
                        <div className="form-actions">
                          <button
                            className="btn btn-small btn-primary"
                            disabled={busy}
                            onClick={() => void decideLeave(leave, "approved")}
                          >
                            موافقة
                          </button>
                          <button
                            className="btn btn-small btn-danger"
                            disabled={busy}
                            onClick={() => void decideLeave(leave, "rejected")}
                          >
                            رفض
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h3>مسير الرواتب</h3>
        {canViewPayroll && (
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              void createRun();
            }}
          >
            <label className="field">
              <span>الشهر</span>
              <input
                type="month"
                value={payrollMonth}
                onChange={(event) => setPayrollMonth(event.target.value)}
                required
              />
            </label>
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={applyAttendance}
                onChange={(event) => setApplyAttendance(event.target.checked)}
              />
              <span>خصم غياب الموظفين تلقائيًا</span>
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إنشاء مسير
              </button>
            </div>
          </form>
        )}

        {canViewPayroll && runs.length > 0 && (
          <>
            <div className="table-card" style={{ marginTop: 12 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>الشهر</th>
                    <th>الحالة</th>
                    <th>السطور</th>
                    <th>الصافي</th>
                    <th>قيد محاسبي</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td>{run.month}</td>
                      <td>
                        <span className={`badge badge-${run.status}`}>
                          {run.status === "approved" ? "معتمد" : "مسودة"}
                        </span>
                      </td>
                      <td>{run.items_count}</td>
                      <td>{money(run.total_net)}</td>
                      <td>{run.journal_entry_id ?? "—"}</td>
                      <td>
                        <div className="form-actions">
                          <button
                            className="btn btn-small"
                            disabled={busy}
                            onClick={() => {
                              setPayrollDetails((value) => !value);
                              void loadRun(run.id);
                            }}
                          >
                            {payrollDetails && activeRun?.id === run.id ? "إخفاء" : "تفاصيل"}
                          </button>
                          {run.status === "draft" && canApprovePayroll && (
                            <button
                              className="btn btn-small btn-primary"
                              disabled={busy}
                              onClick={() => void approveRun(run.id)}
                            >
                              موافقة
                            </button>
                          )}
                          {run.status === "draft" && canManageStaff && (
                            <button
                              className="btn btn-small btn-danger"
                              disabled={busy}
                              onClick={() => void deleteRun(run.id)}
                            >
                              حذف
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={runsPage}
              pageSize={RUNS_PAGE_SIZE}
              total={runsTotal}
              onPageChange={setRunsPage}
            />
          </>
        )}

        {payrollDetails && activeRun && (
          <div style={{ marginTop: 14 }}>
            <table className="table">
              <thead>
                <tr>
                  <th>الموظف</th>
                  <th>الأساسي</th>
                  <th>المكافآت</th>
                  <th>الخصومات</th>
                  <th>الصافي</th>
                  <th>ملاحظات</th>
                </tr>
              </thead>
              <tbody>
                {activeRun.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      {item.staff_name ?? `موظف #${item.staff_id}`}
                      <div className="muted" style={{ fontSize: 12 }}>
                        {item.employee_no ?? "—"}
                      </div>
                    </td>
                    <td>
                      {activeRun.status === "draft" && canManageStaff ? (
                        <input
                          type="number"
                          min="0"
                          step="0.01"
                          defaultValue={Number(item.base_salary)}
                          style={{ width: 110 }}
                          onBlur={(event) =>
                            void editItem(
                              activeRun.id,
                              item.id,
                              Number(event.target.value),
                              Number(item.bonuses),
                              Number(item.deductions),
                            )
                          }
                        />
                      ) : (
                        money(item.base_salary)
                      )}
                    </td>
                    <td>
                      {activeRun.status === "draft" && canManageStaff ? (
                        <input
                          type="number"
                          min="0"
                          step="0.01"
                          defaultValue={Number(item.bonuses)}
                          style={{ width: 110 }}
                          onBlur={(event) =>
                            void editItem(
                              activeRun.id,
                              item.id,
                              Number(item.base_salary),
                              Number(event.target.value),
                              Number(item.deductions),
                            )
                          }
                        />
                      ) : (
                        money(item.bonuses)
                      )}
                    </td>
                    <td>
                      {activeRun.status === "draft" && canManageStaff ? (
                        <input
                          type="number"
                          min="0"
                          step="0.01"
                          defaultValue={Number(item.deductions)}
                          style={{ width: 110 }}
                          onBlur={(event) =>
                            void editItem(
                              activeRun.id,
                              item.id,
                              Number(item.base_salary),
                              Number(item.bonuses),
                              Number(event.target.value),
                            )
                          }
                        />
                      ) : (
                        money(item.deductions)
                      )}
                    </td>
                    <td>{money(item.net)}</td>
                    <td>{item.notes ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted" style={{ marginTop: 8 }}>
              إجمالي الصافي: {money(activeRun.total_net)} — عند الموافقة يُنشأ قيد محاسبي متوازن
              (مصروف رواتب / صندوق).
            </p>
          </div>
        )}
      </section>
    </div>
  );
}

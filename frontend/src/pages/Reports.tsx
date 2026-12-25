import { useEffect, useState } from "react";

import { apiDownload, apiFetch } from "../api/client";
import type { ApiPage, Student } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type Dashboard = {
  students_total: number;
  students_active: number;
  staff_total: number;
  sections_total: number;
  active_year: string | null;
  attendance_today: {
    present: number;
    absent: number;
    late: number;
    excused: number;
    total: number;
  };
  fees: {
    invoiced: number;
    collected: number;
    outstanding: number;
    overdue_invoices: number;
  };
};

type AttendanceRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  present: number;
  absent: number;
  late: number;
  excused: number;
  total: number;
};

type FeeRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  invoiced: number;
  paid: number;
  outstanding: number;
  overdue: boolean;
};

type FeeTotals = {
  invoiced: number;
  collected: number;
  outstanding: number;
  overdue_invoices: number;
};

type FeeReport = {
  academic_year_id: number;
  rows: FeeRow[];
  totals: FeeTotals;
};

type ResultRow = {
  student_id: number;
  student_no: string;
  full_name: string;
  subject_id: number;
  subject_name: string;
  weighted_score: number | null;
  letter: string | null;
  is_pass: boolean | null;
};

type SubjectSummary = {
  subject_id: number;
  subject_name: string;
  students: number;
  pass_count: number;
  fail_count: number;
  average: number | null;
};

type ResultReport = {
  term_id: number;
  rows: ResultRow[];
  subjects: SubjectSummary[];
};

type Term = { id: number; name: string };

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Reports() {
  const { can } = useAuth();
  const canViewReports = can("reports.view");

  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [years, setYears] = useState<{ id: number; name: string }[]>([]);
  const [terms, setTerms] = useState<Term[]>([]);
  const [yearId, setYearId] = useState("");
  const [termId, setTermId] = useState("");
  const [fromDate, setFromDate] = useState(() => {
    const today = new Date();
    return today.toISOString().slice(0, 10);
  });
  const [toDate, setToDate] = useState(() => {
    const today = new Date();
    return today.toISOString().slice(0, 10);
  });

  const [feesReport, setFeesReport] = useState<FeeReport | null>(null);
  const [attendanceRows, setAttendanceRows] = useState<AttendanceRow[]>([]);
  const [resultReport, setResultReport] = useState<ResultReport | null>(null);
  const [cardStudents, setCardStudents] = useState<Student[]>([]);
  const [cardStudentId, setCardStudentId] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const download = async (path: string, fallbackName: string) => {
    setError(null);
    try {
      await apiDownload(path, fallbackName);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تنزيل الملف");
    }
  };

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [data, yearList] = await Promise.all([
          apiFetch<Dashboard>("/reports/dashboard"),
          apiFetch<{ id: number; name: string }[]>("/academic-years"),
        ]);
        if (!active) return;
        setDashboard(data);
        setYears(yearList);
        const activeYear = yearList[0];
        if (activeYear) setYearId(String(activeYear.id));
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!yearId) return;
    void apiFetch<Term[]>(`/academic-years/${yearId}/terms`)
      .then((list) => {
        setTerms(list);
        if (list.length > 0) setTermId(String(list[0].id));
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "تعذر تحميل الفصول"));
  }, [yearId]);

  useEffect(() => {
    if (!yearId) return;
    setLoading(true);
    setError(null);
    (async () => {
      try {
        const [fees, attendance] = await Promise.all([
          apiFetch<FeeReport>(`/reports/fees?academic_year_id=${yearId}`),
          apiFetch<AttendanceRow[]>(`/reports/attendance?from_date=${fromDate}&to_date=${toDate}`),
        ]);
        setFeesReport(fees);
        setAttendanceRows(attendance);
      } catch (err) {
        setError(err instanceof Error ? err.message : "تعذر تحميل التقارير");
      } finally {
        setLoading(false);
      }
    })();
  }, [yearId, fromDate, toDate]);

  useEffect(() => {
    if (!termId) {
      setResultReport(null);
      return;
    }
    void apiFetch<ResultReport>(`/reports/results?term_id=${termId}`)
      .then(setResultReport)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "تعذر تحميل نتائج الفصل"),
      );
  }, [termId]);

  useEffect(() => {
    let active = true;
    apiFetch<ApiPage<Student>>("/students?page_size=100")
      .then((page) => {
        if (!active) return;
        setCardStudents(page.items);
        setCardStudentId((current) => current || (page.items[0] ? String(page.items[0].id) : ""));
      })
      .catch(() => {
        // قد لا يملك المستخدم صلاحية عرض الطلاب؛ تبقى بطاقة التقرير معطلة.
      });
    return () => {
      active = false;
    };
  }, []);

  if (!canViewReports) {
    return (
      <div className="card">
        <p className="muted">الاطلاع على التقارير يحتاج صلاحية «عرض التقارير واللوحة».</p>
      </div>
    );
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>التقارير</h2>
          <p className="muted">لوحة الملخص، حضور الطلاب، الرسوم، ونتائج الفصول.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {loading && <div className="muted">جارٍ التحميل...</div>}

      {dashboard && (
        <section className="stat-grid">
          <div className="stat-card">
            <span className="stat-value">{dashboard.students_total}</span>
            <span className="stat-label">طلاب (النشطون: {dashboard.students_active})</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{dashboard.staff_total}</span>
            <span className="stat-label">موظفون نشطون</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{dashboard.sections_total}</span>
            <span className="stat-label">أقسام</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{dashboard.attendance_today.present}</span>
            <span className="stat-label">حضور اليوم (من {dashboard.attendance_today.total})</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{money(dashboard.fees.outstanding)}</span>
            <span className="stat-label">الرصيد المستحق للرسوم</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{dashboard.fees.overdue_invoices}</span>
            <span className="stat-label">فواتير مستحقة متأخرة</span>
          </div>
        </section>
      )}

      <section className="card">
        <h3>تقرير الحضور والرسوم والنتائج</h3>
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
          <label className="field">
            <span>من تاريخ</span>
            <input
              type="date"
              value={fromDate}
              onChange={(event) => setFromDate(event.target.value)}
            />
          </label>
          <label className="field">
            <span>إلى تاريخ</span>
            <input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} />
          </label>
          <div className="form-actions">
            <button
              className="btn btn-primary"
              type="button"
              disabled={!yearId}
              onClick={() =>
                void download(
                  `/reports/attendance/export?from_date=${fromDate}&to_date=${toDate}`,
                  `attendance-${fromDate}-${toDate}.csv`,
                )
              }
            >
              تنزيل حضور CSV
            </button>
            <button
              className="btn btn-primary"
              type="button"
              disabled={!yearId}
              onClick={() =>
                void download(
                  `/reports/fees/export?academic_year_id=${yearId}`,
                  `fees-${yearId}.csv`,
                )
              }
            >
              تنزيل الرسوم CSV
            </button>
            {termId && (
              <button
                className="btn btn-primary"
                type="button"
                onClick={() =>
                  void download(
                    `/reports/results/export?term_id=${termId}`,
                    `results-${termId}.csv`,
                  )
                }
              >
                تنزيل النتائج CSV
              </button>
            )}
            {yearId && (
              <>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(
                      `/reports/fees/excel?academic_year_id=${yearId}`,
                      `fees-${yearId}.xlsx`,
                    )
                  }
                >
                  Excel رسوم
                </button>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(
                      `/reports/fees/pdf?academic_year_id=${yearId}`,
                      `fees-${yearId}.pdf`,
                    )
                  }
                >
                  PDF رسوم
                </button>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(
                      `/reports/attendance/excel?from_date=${fromDate}&to_date=${toDate}`,
                      `attendance-${fromDate}-${toDate}.xlsx`,
                    )
                  }
                >
                  Excel حضور
                </button>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(
                      `/reports/attendance/pdf?from_date=${fromDate}&to_date=${toDate}`,
                      `attendance-${fromDate}-${toDate}.pdf`,
                    )
                  }
                >
                  PDF حضور
                </button>
              </>
            )}
            {termId && (
              <>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(
                      `/reports/results/excel?term_id=${termId}`,
                      `results-${termId}.xlsx`,
                    )
                  }
                >
                  Excel نتائج
                </button>
                <button
                  className="btn"
                  type="button"
                  onClick={() =>
                    void download(`/reports/results/pdf?term_id=${termId}`, `results-${termId}.pdf`)
                  }
                >
                  PDF نتائج
                </button>
                <label className="field" style={{ margin: 0 }}>
                  <span>طالب بطاقة التقرير</span>
                  <select
                    value={cardStudentId}
                    onChange={(event) => setCardStudentId(event.target.value)}
                  >
                    {cardStudents.length === 0 && <option value="">لا يوجد طلاب متاحون</option>}
                    {cardStudents.map((student) => (
                      <option key={student.id} value={student.id}>
                        {student.full_name} ({student.student_no})
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="btn"
                  type="button"
                  disabled={!cardStudentId}
                  onClick={() =>
                    void download(
                      `/reports/report-card/pdf?student_id=${cardStudentId}&term_id=${termId}`,
                      `report-card-${cardStudentId}-${termId}.pdf`,
                    )
                  }
                >
                  PDF بطاقة تقرير الطالب
                </button>
              </>
            )}
          </div>
        </div>
      </section>

      <section className="card">
        <h3>الرسوم — السنة {feesReport?.academic_year_id ?? yearId}</h3>
        {feesReport && (
          <>
            <div className="stat-grid" style={{ marginBottom: 12 }}>
              <div className="stat-card">
                <span className="stat-value">{money(feesReport.totals.invoiced)}</span>
                <span className="stat-label">الإجمالي المُصدر</span>
              </div>
              <div className="stat-card">
                <span className="stat-value">{money(feesReport.totals.collected)}</span>
                <span className="stat-label">المدفوع</span>
              </div>
              <div className="stat-card">
                <span className="stat-value">{money(feesReport.totals.outstanding)}</span>
                <span className="stat-label">المستحق</span>
              </div>
              <div className="stat-card">
                <span className="stat-value">{feesReport.totals.overdue_invoices}</span>
                <span className="stat-label">متأخر</span>
              </div>
            </div>
            <div className="table-card">
              <table className="table">
                <thead>
                  <tr>
                    <th>الطالب</th>
                    <th>الإجمالي</th>
                    <th>المدفوع</th>
                    <th>المستحق</th>
                    <th>متأخر</th>
                  </tr>
                </thead>
                <tbody>
                  {feesReport.rows.length === 0 ? (
                    <tr>
                      <td className="empty-cell" colSpan={5}>
                        لا توجد بيانات.
                      </td>
                    </tr>
                  ) : (
                    feesReport.rows.map((row) => (
                      <tr key={row.student_id}>
                        <td>
                          {row.student_no} — {row.full_name}
                        </td>
                        <td>{money(row.invoiced)}</td>
                        <td>{money(row.paid)}</td>
                        <td>{money(row.outstanding)}</td>
                        <td>{row.overdue ? "نعم" : "لا"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="card">
        <h3>النتائج — الفصل {termId}</h3>
        {resultReport && (
          <>
            <div className="table-card">
              <table className="table">
                <thead>
                  <tr>
                    <th>المادة</th>
                    <th>الطلبة</th>
                    <th>ناجحين</th>
                    <th>راسبين</th>
                    <th>المتوسط</th>
                  </tr>
                </thead>
                <tbody>
                  {resultReport.subjects.length === 0 ? (
                    <tr>
                      <td className="empty-cell" colSpan={5}>
                        لا توجد نتائج لهذا الفصل.
                      </td>
                    </tr>
                  ) : (
                    resultReport.subjects.map((subject) => (
                      <tr key={subject.subject_id}>
                        <td>{subject.subject_name}</td>
                        <td>{subject.students}</td>
                        <td>{subject.pass_count}</td>
                        <td>{subject.fail_count}</td>
                        <td>{subject.average === null ? "—" : money(subject.average)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className="table-card" style={{ marginTop: 12 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>الطالب</th>
                    <th>المادة</th>
                    <th>الدرجة</th>
                    <th>الحرف</th>
                    <th>ناجح</th>
                  </tr>
                </thead>
                <tbody>
                  {resultReport.rows.length === 0 ? (
                    <tr>
                      <td className="empty-cell" colSpan={5}>
                        لا توجد نتائج.
                      </td>
                    </tr>
                  ) : (
                    resultReport.rows.map((row, index) => (
                      <tr key={`${row.student_id}-${row.subject_id}-${index}`}>
                        <td>
                          {row.student_no} — {row.full_name}
                        </td>
                        <td>{row.subject_name}</td>
                        <td>
                          {row.weighted_score === null
                            ? "—"
                            : Number(row.weighted_score).toFixed(2)}
                        </td>
                        <td>{row.letter ?? "—"}</td>
                        <td>{row.is_pass === null ? "—" : row.is_pass ? "نعم" : "لا"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="card">
        <h3>
          حضور الطلاب ({fromDate} → {toDate}) — {attendanceRows.length} سجل
        </h3>
        <div className="table-card">
          <table className="table">
            <thead>
              <tr>
                <th>الطالب</th>
                <th>حاضر</th>
                <th>غائب</th>
                <th>متأخر</th>
                <th>بإذن</th>
                <th>الإجمالي</th>
              </tr>
            </thead>
            <tbody>
              {attendanceRows.length === 0 ? (
                <tr>
                  <td className="empty-cell" colSpan={6}>
                    لا توجد سجلات في هذا الفاصل.
                  </td>
                </tr>
              ) : (
                attendanceRows.map((row) => (
                  <tr key={row.student_id}>
                    <td>
                      {row.student_no} — {row.full_name}
                    </td>
                    <td>{row.present}</td>
                    <td>{row.absent}</td>
                    <td>{row.late}</td>
                    <td>{row.excused}</td>
                    <td>{row.total}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

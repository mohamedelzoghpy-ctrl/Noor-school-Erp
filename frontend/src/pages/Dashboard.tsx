import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch } from "../api/client";
import type { AcademicYear, ApiPage, Section, Student, Subject } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type DashboardAlert = {
  kind: string;
  severity: "danger" | "warning" | "info" | string;
  message: string;
  link: string | null;
  count: number;
  amount: number | string | null;
};

type ReportsDashboard = {
  students_total: number;
  students_active: number;
  staff_total: number;
  sections_total: number;
  active_year: string | null;
  attendance_today: {
    date: string;
    present: number;
    absent: number;
    late: number;
    excused: number;
    total: number;
  };
  fees: {
    invoiced: number | string;
    collected: number | string;
    outstanding: number | string;
    overdue_invoices: number;
    overdue_amount?: number | string;
    open_invoices?: number;
    collection_rate?: number;
  };
  alerts?: DashboardAlert[];
};

type LegacySummary = {
  students: number | null;
  sections: number | null;
  subjects: number | null;
  years: number | null;
  activeYear: string | null;
};

const SEVERITY_LABELS: Record<string, string> = {
  danger: "عاجل",
  warning: "تنبيه",
  info: "معلومة",
};

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

const percent = (part: number, whole: number) => {
  if (!whole || whole <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((part / whole) * 100)));
};

export default function Dashboard() {
  const { can, me } = useAuth();
  const canViewReports = can("reports.view");
  const canViewFees = can("fees.view");
  const canViewAttendance = can("attendance.view");
  const [reports, setReports] = useState<ReportsDashboard | null>(null);
  const [legacy, setLegacy] = useState<LegacySummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        if (canViewReports) {
          const data = await apiFetch<ReportsDashboard>("/reports/dashboard");
          if (active) setReports(data);
          return;
        }
        const canStudents = can("students.view");
        const canAcademic = can("academic.view");
        const [students, sections, subjects, years] = await Promise.all([
          canStudents ? apiFetch<ApiPage<Student>>("/students?page_size=1") : Promise.resolve(null),
          canAcademic ? apiFetch<Section[]>("/sections") : Promise.resolve(null),
          canAcademic ? apiFetch<Subject[]>("/subjects") : Promise.resolve(null),
          canAcademic ? apiFetch<AcademicYear[]>("/academic-years") : Promise.resolve(null),
        ]);
        if (!active) return;
        setLegacy({
          students: students ? students.total : null,
          sections: sections ? sections.length : null,
          subjects: subjects ? subjects.length : null,
          years: years ? years.length : null,
          activeYear: years?.find((year) => year.is_active)?.name ?? null,
        });
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [can, canViewReports]);

  if (error) {
    return <div className="error-box">{error}</div>;
  }

  if (loading || (!reports && !legacy)) {
    return <div className="muted">جارٍ التحميل...</div>;
  }

  const activeYear = reports?.active_year ?? legacy?.activeYear ?? null;
  const attendance = reports?.attendance_today;
  const fees = reports?.fees;
  const alerts = reports?.alerts ?? [];
  const attendanceRate = attendance ? percent(attendance.present, attendance.total) : 0;
  const collectionRate =
    fees?.collection_rate ?? percent(Number(fees?.collected ?? 0), Number(fees?.invoiced ?? 0));
  const attendanceLink = canViewAttendance ? "/attendance" : "/reports";
  const feesLink = canViewFees ? "/fees" : "/reports";

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>لوحة التحكم</h2>
          <p className="muted">
            {me?.school.name ?? "المدرسة"}
            {activeYear ? ` — السنة الدراسية ${activeYear}` : " — لا توجد سنة دراسية نشطة"}
            {attendance?.date ? ` — ${attendance.date}` : ""}
          </p>
        </div>
        {reports && (
          <Link className="btn" to="/reports">
            التقارير التفصيلية
          </Link>
        )}
      </div>

      {reports && (
        <>
          <section className="stat-grid" aria-label="أرقام عامة">
            <Link to="/students" className="stat-card">
              <span className="stat-value">{reports.students_active}</span>
              <span className="stat-label">طالب نشط من أصل {reports.students_total}</span>
            </Link>
            <Link to="/hr" className="stat-card">
              <span className="stat-value">{reports.staff_total}</span>
              <span className="stat-label">الموظفون النشطون</span>
            </Link>
            <Link to="/academic" className="stat-card">
              <span className="stat-value">{reports.sections_total}</span>
              <span className="stat-label">الأقسام</span>
            </Link>
          </section>

          <div className="dashboard-columns">
            {fees && (
              <section className="card">
                <div className="card-head">
                  <h3>التحصيل</h3>
                  <Link to={feesLink} className="muted">
                    إدارة الرسوم
                  </Link>
                </div>
                <div className="metric-row">
                  <div>
                    <span className="metric-value">{money(fees.collected)}</span>
                    <span className="metric-label">المحصّل من أصل {money(fees.invoiced)}</span>
                  </div>
                  <div className="metric-side">
                    <span className="metric-value-sm">{collectionRate}%</span>
                    <span className="metric-label">نسبة التحصيل</span>
                  </div>
                </div>
                <div
                  className="progress"
                  role="progressbar"
                  aria-label="نسبة التحصيل"
                  aria-valuenow={collectionRate}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <span style={{ width: `${collectionRate}%` }} />
                </div>
                <dl className="kv-list">
                  <div>
                    <dt>المتبقي على الطلاب</dt>
                    <dd>{money(fees.outstanding)}</dd>
                  </div>
                  <div>
                    <dt>فواتير متأخرة السداد</dt>
                    <dd className={fees.overdue_invoices > 0 ? "text-danger" : undefined}>
                      {fees.overdue_invoices} فاتورة
                      {fees.overdue_amount !== undefined
                        ? ` (${money(fees.overdue_amount)} متأخر)`
                        : ""}
                    </dd>
                  </div>
                </dl>
              </section>
            )}

            {attendance && (
              <section className="card">
                <div className="card-head">
                  <h3>الحضور اليوم</h3>
                  <Link to={attendanceLink} className="muted">
                    سجل الحضور
                  </Link>
                </div>
                <div className="metric-row">
                  <div>
                    <span className="metric-value">
                      {attendance.present} / {attendance.total}
                    </span>
                    <span className="metric-label">حاضر اليوم</span>
                  </div>
                  <div className="metric-side">
                    <span className="metric-value-sm">{attendanceRate}%</span>
                    <span className="metric-label">نسبة الحضور</span>
                  </div>
                </div>
                <div
                  className={`progress ${attendance.total === 0 ? "muted" : attendanceRate < 75 ? "warn" : ""}`}
                  role="progressbar"
                  aria-label="نسبة الحضور"
                  aria-valuenow={attendanceRate}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <span style={{ width: `${attendanceRate}%` }} />
                </div>
                {attendance.total === 0 ? (
                  <p className="muted" style={{ margin: "10px 0 0" }}>
                    لم يُسجَّل حضور اليوم بعد.
                  </p>
                ) : (
                  <dl className="kv-list four">
                    <div>
                      <dt>حاضر</dt>
                      <dd>{attendance.present}</dd>
                    </div>
                    <div>
                      <dt>غائب</dt>
                      <dd className={attendance.absent > 0 ? "text-danger" : undefined}>
                        {attendance.absent}
                      </dd>
                    </div>
                    <div>
                      <dt>متأخر</dt>
                      <dd>{attendance.late}</dd>
                    </div>
                    <div>
                      <dt>بإذن</dt>
                      <dd>{attendance.excused}</dd>
                    </div>
                  </dl>
                )}
              </section>
            )}
          </div>

          <section className="card" aria-label="تنبيهات تحتاج متابعة">
            <h3>تنبيهات تحتاج متابعة</h3>
            {alerts.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>
                لا توجد تنبيهات عاجلة اليوم.
              </p>
            ) : (
              <ul className="alert-list">
                {alerts.map((alert) => (
                  <li
                    key={`${alert.kind}-${alert.message}`}
                    className={`alert-item ${alert.severity}`}
                  >
                    <span className="alert-dot" aria-hidden="true" />
                    <span className="alert-severity">
                      {SEVERITY_LABELS[alert.severity] ?? "تنبيه"}
                    </span>
                    <span className="alert-message">{alert.message}</span>
                    {alert.link && (
                      <Link to={alert.link} className="alert-link">
                        متابعة
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}

      {legacy && (
        <>
          <section className="stat-grid" aria-label="نظرة عامة">
            {legacy.students !== null && (
              <Link to="/students" className="stat-card">
                <span className="stat-value">{legacy.students}</span>
                <span className="stat-label">الطلاب</span>
              </Link>
            )}
            {legacy.sections !== null && (
              <Link to="/academic" className="stat-card">
                <span className="stat-value">{legacy.sections}</span>
                <span className="stat-label">الأقسام</span>
              </Link>
            )}
            {legacy.subjects !== null && (
              <Link to="/academic" className="stat-card">
                <span className="stat-value">{legacy.subjects}</span>
                <span className="stat-label">المواد</span>
              </Link>
            )}
            {legacy.years !== null && (
              <Link to="/academic" className="stat-card">
                <span className="stat-value">{legacy.years}</span>
                <span className="stat-label">السنوات الدراسية</span>
              </Link>
            )}
          </section>
          <section className="card">
            <p className="muted" style={{ margin: 0 }}>
              ملخص التحصيل والحضور والتنبيهات متاح لمن يملك صلاحية «عرض التقارير واللوحة».
            </p>
          </section>
        </>
      )}
    </div>
  );
}

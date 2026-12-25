import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch } from "../api/client";
import type { AcademicYear, ApiPage, Section, Student, Subject } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type ReportsDashboard = {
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

type LegacySummary = {
  students: number | null;
  sections: number | null;
  subjects: number | null;
  years: number | null;
  activeYear: string | null;
};

const QUICK_LINKS: { to: string; label: string; icon: string; permission?: string }[] = [
  { to: "/students", label: "الطلاب", icon: "🎓", permission: "students.view" },
  { to: "/academic", label: "الأكاديمي", icon: "📚", permission: "academic.view" },
  { to: "/timetable", label: "الجدول", icon: "🗓️", permission: "timetable.view" },
  { to: "/attendance", label: "الحضور", icon: "✅", permission: "attendance.view" },
  { to: "/grades", label: "الدرجات", icon: "📝", permission: "grades.view" },
  { to: "/fees", label: "الرسوم", icon: "💰", permission: "fees.view" },
  { to: "/accounting", label: "المحاسبة والمصروفات", icon: "🧾", permission: "accounting.view" },
  { to: "/hr", label: "الموظفون والرواتب", icon: "👥", permission: "staff.view" },
  { to: "/transport", label: "النقل", icon: "🚌", permission: "transport.view" },
  { to: "/inventory", label: "المخزون", icon: "📦", permission: "inventory.view" },
  { to: "/reports", label: "التقارير", icon: "📊", permission: "reports.view" },
  { to: "/notifications", label: "الإشعارات", icon: "🔔", permission: "notifications.manage" },
  { to: "/portal", label: "بوابة الطالب", icon: "👨‍👩‍👧", permission: "portal.access" },
];

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Dashboard() {
  const { can } = useAuth();
  const canViewReports = can("reports.view");
  const [reports, setReports] = useState<ReportsDashboard | null>(null);
  const [legacy, setLegacy] = useState<LegacySummary | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  if (!reports && !legacy) {
    return <div className="muted">جارٍ التحميل...</div>;
  }

  const activeYear = reports?.active_year ?? legacy?.activeYear ?? null;
  const links = QUICK_LINKS.filter((item) => !item.permission || can(item.permission));

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>لوحة التحكم</h2>
          <p className="muted">نظرة سريعة على المدرسة والاختصارات المتاحة لك</p>
        </div>
      </div>
      <div className="welcome-banner">
        <span className="wb-icon">🎓</span>
        <div>
          <h2>مرحباً بك في نظام المدرسة</h2>
          <p>
            {activeYear
              ? `السنة الدراسية النشطة: ${activeYear}`
              : "لا توجد سنة دراسية نشطة بعد — ابدأ بإعداد الأكاديميات"}
          </p>
        </div>
      </div>

      {reports && (
        <>
          <section className="stat-grid">
            <Link to="/students" className="stat-card">
              <span className="stat-icon">🎓</span>
              <span className="stat-value">{reports.students_total}</span>
              <span className="stat-label">الطلاب (النشطون: {reports.students_active})</span>
            </Link>
            <div className="stat-card">
              <span className="stat-icon">🧑‍🏫</span>
              <span className="stat-value">{reports.staff_total}</span>
              <span className="stat-label">الموظفون النشطون</span>
            </div>
            <Link to="/academic" className="stat-card">
              <span className="stat-icon">🏫</span>
              <span className="stat-value">{reports.sections_total}</span>
              <span className="stat-label">الأقسام</span>
            </Link>
            <Link to="/attendance" className="stat-card">
              <span className="stat-icon">✅</span>
              <span className="stat-value">
                {reports.attendance_today.present} / {reports.attendance_today.total}
              </span>
              <span className="stat-label">
                حضور اليوم (غائب: {reports.attendance_today.absent} · متأخر:{" "}
                {reports.attendance_today.late})
              </span>
            </Link>
          </section>
          <section className="stat-grid" style={{ marginTop: 14 }}>
            <div className="stat-card">
              <span className="stat-icon">💰</span>
              <span className="stat-value">{money(reports.fees.outstanding)}</span>
              <span className="stat-label">الرصيد المستحق للرسوم</span>
            </div>
            <div className="stat-card">
              <span className="stat-icon">💳</span>
              <span className="stat-value">{money(reports.fees.collected)}</span>
              <span className="stat-label">المحصّل من الرسوم</span>
            </div>
            <div className="stat-card">
              <span className="stat-icon">⏰</span>
              <span className="stat-value">{reports.fees.overdue_invoices}</span>
              <span className="stat-label">فواتير متأخرة السداد</span>
            </div>
            <Link to="/reports" className="stat-card">
              <span className="stat-icon">📊</span>
              <span className="stat-value">{money(reports.fees.invoiced)}</span>
              <span className="stat-label">إجمالي الرسوم المُصدَرة</span>
            </Link>
          </section>
        </>
      )}

      {legacy && (
        <section className="stat-grid">
          {legacy.students !== null && (
            <Link to="/students" className="stat-card">
              <span className="stat-icon">🎓</span>
              <span className="stat-value">{legacy.students}</span>
              <span className="stat-label">الطلاب</span>
            </Link>
          )}
          {legacy.sections !== null && (
            <Link to="/academic" className="stat-card">
              <span className="stat-icon">🏫</span>
              <span className="stat-value">{legacy.sections}</span>
              <span className="stat-label">الأقسام</span>
            </Link>
          )}
          {legacy.subjects !== null && (
            <Link to="/academic" className="stat-card">
              <span className="stat-icon">📚</span>
              <span className="stat-value">{legacy.subjects}</span>
              <span className="stat-label">المواد</span>
            </Link>
          )}
          {legacy.years !== null && (
            <Link to="/academic" className="stat-card">
              <span className="stat-icon">📅</span>
              <span className="stat-value">{legacy.years}</span>
              <span className="stat-label">السنوات الدراسية</span>
            </Link>
          )}
        </section>
      )}

      {links.length > 0 && (
        <section className="card">
          <h3>روابط سريعة</h3>
          <ul className="hint-list">
            {links.map((item) => (
              <li key={item.to}>
                <Link to={item.to}>
                  {item.icon} {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

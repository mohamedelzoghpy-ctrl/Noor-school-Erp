import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch } from "../api/client";
import type { AcademicYear, ApiPage, Section, Student, Subject } from "../api/types";

type Summary = {
  students: number;
  sections: number;
  subjects: number;
  years: number;
  activeYear: string | null;
};

export default function Dashboard() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [students, sections, subjects, years] = await Promise.all([
          apiFetch<ApiPage<Student>>("/students?page_size=1"),
          apiFetch<Section[]>("/sections"),
          apiFetch<Subject[]>("/subjects"),
          apiFetch<AcademicYear[]>("/academic-years"),
        ]);
        if (!active) return;
        setSummary({
          students: students.total,
          sections: sections.length,
          subjects: subjects.length,
          years: years.length,
          activeYear: years.find((year) => year.is_active)?.name ?? null,
        });
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل البيانات");
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return <div className="error-box">{error}</div>;
  }

  if (!summary) {
    return <div className="muted">جارٍ التحميل...</div>;
  }

  const cards = [
    { label: "الطلاب", value: summary.students, to: "/students", icon: "🎓" },
    { label: "الأقسام", value: summary.sections, to: "/academic", icon: "🏫" },
    { label: "المواد", value: summary.subjects, to: "/academic", icon: "📚" },
    { label: "السنوات الدراسية", value: summary.years, to: "/academic", icon: "📅" },
  ];

  return (
    <div>
      <div className="welcome-banner">
        <span className="wb-icon">🎓</span>
        <div>
          <h2>مرحباً بك في نظام المدرسة</h2>
          <p>
            {summary.activeYear
              ? `السنة الدراسية النشطة: ${summary.activeYear}`
              : "لا توجد سنة دراسية نشطة بعد — ابدأ بإعداد الأكاديميات"}
          </p>
        </div>
      </div>

      <section className="stat-grid">
        {cards.map((card) => (
          <Link key={card.label} to={card.to} className="stat-card">
            <span className="stat-icon">{card.icon}</span>
            <span className="stat-value">{card.value}</span>
            <span className="stat-label">{card.label}</span>
          </Link>
        ))}
      </section>

      <section className="card">
        <h3>الخطوات التالية</h3>
        <ul className="hint-list">
          <li>أضف السنة الدراسية والفصول والصفوف والأقسام والمواد من صفحة «الأكاديمي».</li>
          <li>أضف الطلاب من صفحة «الطلاب».</li>
          <li>الوحدات التالية قادمة: الجدول، الحضور، الدرجات، الرسوم.</li>
        </ul>
      </section>
    </div>
  );
}

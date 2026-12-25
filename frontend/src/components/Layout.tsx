import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import PrintPreviewButton from "./PrintPreviewButton";

type NavItem = {
  to: string;
  label: string;
  icon: string;
  permission?: string;
};

import { useState } from "react";

export default function Layout() {
  const { me, logout, can } = useAuth();
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const items: NavItem[] = [
    { to: "/", label: "لوحة التحكم", icon: "🏠" },
    { to: "/students", label: "الطلاب", icon: "🎓" },
    { to: "/academic", label: "الأكاديمي", icon: "📚" },
    { to: "/timetable", label: "الجدول", icon: "🗓️" },
    { to: "/attendance", label: "الحضور", icon: "✅" },
    { to: "/grades", label: "الدرجات", icon: "📝" },
    { to: "/fees", label: "الرسوم", icon: "💰" },
    { to: "/hr", label: "الموظفون والرواتب", icon: "👥", permission: "staff.view" },
    { to: "/transport", label: "النقل", icon: "🚌", permission: "transport.view" },
    { to: "/inventory", label: "المخزون", icon: "📦", permission: "inventory.view" },
    { to: "/reports", label: "التقارير", icon: "📊", permission: "reports.view" },
    { to: "/audit", label: "سجل التدقيق", icon: "🛡️", permission: "reports.view" },
    { to: "/notifications", label: "الإشعارات", icon: "🔔", permission: "notifications.manage" },
    { to: "/portal", label: "بوابة الطالب", icon: "👨‍👩‍👧", permission: "portal.access" },
    { to: "/users", label: "المستخدمون", icon: "👤", permission: "users.view" },
  ];

  const visible = items.filter((item) => !item.permission || can(item.permission));

  const initials = (me?.full_name ?? "")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2);

  return (
    <div className="shell">
      <button
        className="menu-toggle btn"
        type="button"
        onClick={() => setMenuOpen((v) => !v)}
        aria-label="القائمة"
      >
        {menuOpen ? "✕" : "☰"}
      </button>
      {menuOpen && <div className="backdrop" onClick={() => setMenuOpen(false)} />}
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <div className="brand">
          <span className="brand-logo">🎓</span>
          <div className="brand-text">
            <strong>نظام المدرسة</strong>
            <span>{me?.school.name ?? "إدارة المدرسة"}</span>
          </div>
        </div>
        <nav className="nav">
          {visible.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setMenuOpen(false)}
            >
              <span>{item.icon}</span>
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="content">
        <header className="topbar">
          <div className="user-chip">
            <span className="avatar">{initials || "•"}</span>
            <div>
              <strong>{me?.full_name}</strong>
              <span className="muted"> · {me?.role_name ?? "بلا دور"}</span>
            </div>
          </div>
          <PrintPreviewButton className="btn btn-ghost" label="🖨️ طباعة" title="طباعة" />
          <button className="btn btn-ghost" type="button" onClick={() => void handleLogout()}>
            تسجيل الخروج
          </button>
        </header>
        <main className="page">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
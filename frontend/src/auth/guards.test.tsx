import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider } from "./AuthContext";
import { RequirePasswordChanged, RequirePermission } from "./guards";

function meResponse(mustChangePassword: boolean, permissions: string[] = ["grades.view"]) {
  return new Response(
    JSON.stringify({
      id: 7,
      school_id: 1,
      username: "teacher1",
      full_name: "معلم تجريبي",
      email: null,
      phone: null,
      role_id: 2,
      role_code: "teacher",
      role_name: "معلم",
      is_active: true,
      must_change_password: mustChangePassword,
      permissions,
      school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
    }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

describe("RequirePasswordChanged", () => {
  it("redirects to change-password while the flag is set", async () => {
    localStorage.setItem("school_erp_access", "access");
    localStorage.setItem("school_erp_refresh", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => meResponse(true)),
    );

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <Routes>
            <Route path="/change-password" element={<div>شاشة تغيير كلمة المرور</div>} />
            <Route
              path="/"
              element={
                <RequirePasswordChanged>
                  <div>لوحة التحكم</div>
                </RequirePasswordChanged>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("شاشة تغيير كلمة المرور")).toBeInTheDocument();
    expect(screen.queryByText("لوحة التحكم")).not.toBeInTheDocument();
  });

  it("renders children once the user changed the password", async () => {
    localStorage.setItem("school_erp_access", "access");
    localStorage.setItem("school_erp_refresh", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => meResponse(false)),
    );

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <Routes>
            <Route
              path="/"
              element={
                <RequirePasswordChanged>
                  <div>لوحة التحكم</div>
                </RequirePasswordChanged>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText("لوحة التحكم")).toBeInTheDocument());
  });
});

describe("RequirePermission", () => {
  it("redirects home when the user lacks the permission", async () => {
    localStorage.setItem("school_erp_access", "access");
    localStorage.setItem("school_erp_refresh", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => meResponse(false, ["grades.view"])),
    );

    render(
      <MemoryRouter initialEntries={["/reports"]}>
        <AuthProvider>
          <Routes>
            <Route path="/" element={<div>الرئيسية</div>} />
            <Route
              path="/reports"
              element={
                <RequirePermission permission="reports.view">
                  <div>صفحة التقارير</div>
                </RequirePermission>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("الرئيسية")).toBeInTheDocument();
    expect(screen.queryByText("صفحة التقارير")).not.toBeInTheDocument();
  });

  it("renders the page when the user holds the permission", async () => {
    localStorage.setItem("school_erp_access", "access");
    localStorage.setItem("school_erp_refresh", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => meResponse(false, ["reports.view"])),
    );

    render(
      <MemoryRouter initialEntries={["/reports"]}>
        <AuthProvider>
          <Routes>
            <Route path="/" element={<div>الرئيسية</div>} />
            <Route
              path="/reports"
              element={
                <RequirePermission permission="reports.view">
                  <div>صفحة التقارير</div>
                </RequirePermission>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("صفحة التقارير")).toBeInTheDocument();
  });
});

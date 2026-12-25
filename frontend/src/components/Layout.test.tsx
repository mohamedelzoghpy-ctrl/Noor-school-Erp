import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";
import Layout from "./Layout";

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Layout", () => {
  it("shows notifications and password links to every authenticated user", async () => {
    localStorage.setItem("school_erp_access", "access");
    localStorage.setItem("school_erp_refresh", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({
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
          must_change_password: false,
          permissions: ["grades.view"],
          school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
        }),
      ),
    );

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <Routes>
            <Route path="/" element={<Layout />}>
              <Route index element={<div>محتوى الصفحة</div>} />
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText("معلم تجريبي")).toBeInTheDocument();
    const navigation = screen.getByRole("navigation", { name: "القائمة الرئيسية" });
    expect(navigation).toHaveTextContent("الإشعارات");
    expect(navigation).not.toHaveTextContent("المستخدمون");
    expect(screen.getByRole("link", { name: /تغيير كلمة المرور/ })).toHaveAttribute(
      "href",
      "/change-password",
    );
    expect(screen.getByRole("link", { name: "تخطَّ إلى المحتوى" })).toHaveAttribute(
      "href",
      "#main-content",
    );
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByText("محتوى الصفحة")).toBeInTheDocument();
  });
});

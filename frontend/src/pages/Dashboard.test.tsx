import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";
import Dashboard from "./Dashboard";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function meResponse(permissions: string[]) {
  return jsonResponse({
    id: 1,
    school_id: 1,
    username: "admin",
    full_name: "مدير المدرسة",
    email: null,
    phone: null,
    role_id: 1,
    role_code: "admin",
    role_name: "مدير المدرسة",
    is_active: true,
    must_change_password: false,
    permissions,
    school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
  });
}

const REPORTS_DASHBOARD = {
  students_total: 120,
  students_active: 110,
  staff_total: 15,
  sections_total: 6,
  active_year: "2026-2027",
  attendance_today: {
    date: "2026-12-26",
    present: 90,
    absent: 10,
    late: 4,
    excused: 1,
    total: 105,
  },
  fees: {
    invoiced: "100000.00",
    collected: "65000.00",
    outstanding: "35000.00",
    overdue_invoices: 7,
    overdue_amount: "12000.00",
    open_invoices: 30,
    collection_rate: 65,
  },
  alerts: [
    {
      kind: "fees",
      severity: "danger",
      message: "7 فاتورة متأخرة السداد بإجمالي 12000.00 متأخر",
      link: "/fees",
      count: 7,
      amount: "12000.00",
    },
    {
      kind: "attendance",
      severity: "warning",
      message: "غياب اليوم: 10 من 105 طالبًا",
      link: "/attendance",
      count: 10,
      amount: null,
    },
  ],
};

function setup(permissions: string[], dashboard: unknown = REPORTS_DASHBOARD) {
  localStorage.setItem("school_erp_session", "1");
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/v1/auth/me") return meResponse(permissions);
    if (url === "/api/v1/reports/dashboard") return jsonResponse(dashboard);
    if (url.startsWith("/api/v1/students?")) {
      return jsonResponse({ items: [], total: 12, page: 1, page_size: 1 });
    }
    if (url === "/api/v1/sections") return jsonResponse([]);
    if (url === "/api/v1/subjects") return jsonResponse([{ id: 1 }, { id: 2 }]);
    if (url === "/api/v1/academic-years") {
      return jsonResponse([{ id: 1, name: "2026-2027", is_active: true }]);
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <MemoryRouter>
      <AuthProvider>
        <Dashboard />
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("Dashboard", () => {
  it("shows collection, attendance and alerts for a principal", async () => {
    setup(["reports.view", "fees.view", "attendance.view"]);

    expect(await screen.findByText("التحصيل")).toBeInTheDocument();
    expect(screen.getByText("65000.00")).toBeInTheDocument();
    expect(screen.getByText("65%")).toBeInTheDocument();
    expect(screen.getByText("90 / 105")).toBeInTheDocument();
    expect(screen.getByText("86%")).toBeInTheDocument();
    expect(screen.getByText("7 فاتورة متأخرة السداد بإجمالي 12000.00 متأخر")).toBeInTheDocument();
    expect(screen.getByText("غياب اليوم: 10 من 105 طالبًا")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "متابعة" })).toHaveLength(2);
    expect(screen.getByText(/السنة الدراسية 2026-2027/)).toBeInTheDocument();
    expect(screen.getByText(/طالب نشط من أصل 120/)).toBeInTheDocument();
    // The old quick links duplicated the sidebar.
    expect(screen.queryByText("روابط سريعة")).not.toBeInTheDocument();
  });

  it("says there are no urgent alerts when the list is empty", async () => {
    setup(["reports.view"], {
      ...REPORTS_DASHBOARD,
      alerts: [],
      attendance_today: {
        date: "2026-12-26",
        present: 0,
        absent: 0,
        late: 0,
        excused: 0,
        total: 0,
      },
    });

    expect(await screen.findByText("لا توجد تنبيهات عاجلة اليوم.")).toBeInTheDocument();
    expect(screen.getByText("لم يُسجَّل حضور اليوم بعد.")).toBeInTheDocument();
  });

  it("shows only allowed counts when the user cannot view reports", async () => {
    const fetchMock = setup(["students.view"]);

    expect(await screen.findByText("12")).toBeInTheDocument();
    expect(screen.getByText("الطلاب")).toBeInTheDocument();
    expect(
      screen.getByText(/ملخص التحصيل والحضور والتنبيهات متاح لمن يملك صلاحية/),
    ).toBeInTheDocument();
    expect(screen.queryByText("التحصيل")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/v1/reports/dashboard")).toBe(
      false,
    );
  });
});

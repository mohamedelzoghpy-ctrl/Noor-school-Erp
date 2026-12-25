import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";
import Accounting from "./Accounting";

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
    username: "accountant1",
    full_name: "محاسب المدرسة",
    email: null,
    phone: null,
    role_id: 4,
    role_code: "accountant",
    role_name: "محاسب",
    is_active: true,
    must_change_password: false,
    permissions,
    school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
  });
}

const TRIAL_BALANCE = {
  from_date: null,
  to_date: null,
  rows: [
    { account_code: "1000", account_name: "صندوق البنك", debit: 150, credit: 50, balance: 100 },
    { account_code: "5100", account_name: "مصروفات تشغيلية", debit: 50, credit: 0, balance: 50 },
  ],
  total_debit: 200,
  total_credit: 50,
};

function setup(permissions: string[], expenses: unknown[] = []) {
  localStorage.setItem("school_erp_access", "access");
  localStorage.setItem("school_erp_refresh", "refresh");
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url === "/api/v1/auth/me") return meResponse(permissions);
    if (url === "/api/v1/accounting/trial-balance") return jsonResponse(TRIAL_BALANCE);
    if (url.startsWith("/api/v1/expenses?")) {
      return jsonResponse(expenses, 200, {
        "X-Total-Count": String(expenses.length),
        "X-Page": "1",
        "X-Page-Size": "20",
      });
    }
    if (url === "/api/v1/expenses" && init?.method === "POST") {
      const body = JSON.parse(String(init.body));
      expect(body.category).toBe("نظافة");
      expect(body.amount).toBe(120);
      return jsonResponse(
        {
          id: 9,
          expense_date: body.expense_date,
          category: body.category,
          description: body.description,
          amount: "120.00",
          payment_method: "cash",
          beneficiary: null,
          reference: null,
          journal_entry_id: 3,
        },
        201,
      );
    }
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <AuthProvider>
      <Accounting />
    </AuthProvider>,
  );
  return fetchMock;
}

describe("Accounting", () => {
  it("shows the trial balance totals", async () => {
    setup(["accounting.view"]);
    expect(await screen.findByText("ميزان المراجعة")).toBeInTheDocument();
    expect((await screen.findAllByText("صندوق البنك")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("200.00").length).toBeGreaterThan(0);
    expect(screen.getByText("غير متوازن")).toBeInTheDocument();
  });

  it("creates an expense and reloads the list", async () => {
    const fetchMock = setup(["accounting.view", "accounting.manage"]);
    await screen.findByText("ميزان المراجعة");

    fireEvent.change(screen.getByPlaceholderText("نظافة، كهرباء، صيانة..."), {
      target: { value: "نظافة" },
    });
    const inputs = screen.getAllByRole("textbox");
    // The description field follows category in the expense form.
    fireEvent.change(inputs[1], { target: { value: "مواد تنظيف" } });
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "120" } });
    fireEvent.click(screen.getByRole("button", { name: "تسجيل المصروف" }));

    expect(await screen.findByText("تم تسجيل المصروف وإنشاء القيد المحاسبي")).toBeInTheDocument();
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) => String(url) === "/api/v1/expenses" && init?.method === "POST",
        ),
      ).toBe(true),
    );
  });

  it("shows a message when the user lacks accounting.view", async () => {
    setup([]);
    expect(await screen.findByText("لا تملك صلاحية عرض المحاسبة.")).toBeInTheDocument();
  });
});

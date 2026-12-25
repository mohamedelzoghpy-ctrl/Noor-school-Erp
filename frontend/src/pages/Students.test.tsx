import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthContext";
import Students from "./Students";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function meResponse(permissions: string[]) {
  return jsonResponse({
    id: 7,
    school_id: 1,
    username: "registrar1",
    full_name: "موظف شؤون الطلاب",
    email: null,
    phone: null,
    role_id: 2,
    role_code: "registrar",
    role_name: "شؤون الطلاب",
    is_active: true,
    must_change_password: false,
    permissions,
    school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
  });
}

const PAGE = {
  items: [
    {
      id: 1,
      student_no: "S001",
      full_name: "أحمد محمد",
      birth_date: null,
      gender: "male",
      national_id: null,
      status: "active",
      admission_date: null,
      notes: null,
    },
  ],
  total: 1,
  page: 1,
  page_size: 10,
};

function setup(permissions: string[]) {
  localStorage.setItem("school_erp_access", "access");
  localStorage.setItem("school_erp_refresh", "refresh");
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/v1/auth/me") return meResponse(permissions);
    if (url.startsWith("/api/v1/students?")) return jsonResponse(PAGE);
    throw new Error(`unexpected fetch ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(
    <MemoryRouter>
      <AuthProvider>
        <Students />
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("Students", () => {
  it("renders the student list and allows adding when permitted", async () => {
    setup(["students.view", "students.manage"]);
    expect(await screen.findByText("أحمد محمد")).toBeInTheDocument();
    expect(screen.getByText("الإجمالي: 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "إضافة طالب" })).toBeInTheDocument();
  });

  it("hides management actions for read-only users", async () => {
    setup(["students.view"]);
    expect(await screen.findByText("أحمد محمد")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "إضافة طالب" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "استيراد Excel" })).not.toBeInTheDocument();
  });

  it("sends the search text to the API", async () => {
    const fetchMock = setup(["students.view"]);
    await screen.findByText("أحمد محمد");
    fireEvent.change(screen.getByPlaceholderText(/بحث/), { target: { value: "سارة" } });
    fireEvent.click(screen.getByRole("button", { name: "بحث" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) =>
          String(url).includes("search=%D8%B3%D8%A7%D8%B1%D8%A9"),
        ),
      ).toBe(true),
    );
  });
});

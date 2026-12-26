import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { tokenStore } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import Login from "./Login";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const PROFILE = {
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
  permissions: ["students.view"],
  school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
};

function renderLogin() {
  render(
    <MemoryRouter initialEntries={["/login"]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/" element={<div>الرئيسية</div>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("Login", () => {
  beforeEach(() => {
    tokenStore.clear();
  });

  it("logs in, starts the session, and goes to the dashboard", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/auth/bootstrap/status") {
        return jsonResponse({ needs_setup: false });
      }
      if (url === "/api/v1/auth/login") {
        expect(JSON.parse(String(init?.body))).toEqual({
          username: "admin",
          password: "admin123",
          school_code: "NOOR",
        });
        return jsonResponse({
          access_token: "access-1",
          refresh_token: "refresh-1",
          user: PROFILE,
        });
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderLogin();

    fireEvent.change(await screen.findByLabelText(/رمز المدرسة/), { target: { value: "NOOR" } });
    fireEvent.change(screen.getByLabelText("اسم المستخدم"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("كلمة المرور"), { target: { value: "admin123" } });
    fireEvent.click(screen.getByRole("button", { name: "تسجيل الدخول" }));

    expect(await screen.findByText("الرئيسية")).toBeInTheDocument();
    await waitFor(() => expect(tokenStore.hasSession).toBe(true));
  });

  it("shows the server error when the credentials are wrong", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/v1/auth/bootstrap/status") {
        return jsonResponse({ needs_setup: false });
      }
      if (url === "/api/v1/auth/login") {
        return jsonResponse({ detail: "اسم المستخدم أو كلمة المرور غير صحيحة" }, 401);
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    renderLogin();

    fireEvent.change(await screen.findByLabelText("اسم المستخدم"), { target: { value: "admin" } });
    fireEvent.change(screen.getByLabelText("كلمة المرور"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "تسجيل الدخول" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "اسم المستخدم أو كلمة المرور غير صحيحة",
    );
    expect(tokenStore.hasSession).toBe(false);
  });
});

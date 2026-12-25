import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { tokenStore } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import ChangePassword from "./ChangePassword";

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const PROFILE = {
  id: 5,
  school_id: 1,
  username: "newuser",
  full_name: "مستخدم جديد",
  email: null,
  phone: null,
  role_id: 2,
  role_code: "teacher",
  role_name: "معلم",
  is_active: true,
  must_change_password: false,
  permissions: ["grades.view"],
  school: { id: 1, name: "مدرسة النور", code: "NOOR", timezone: "Africa/Cairo" },
};

describe("ChangePassword", () => {
  it("blocks mismatched passwords on the client", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/change-password"]}>
        <AuthProvider>
          <Routes>
            <Route path="/change-password" element={<ChangePassword />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText("كلمة المرور الحالية"), {
      target: { value: "admin123" },
    });
    fireEvent.change(screen.getByLabelText("كلمة المرور الجديدة"), {
      target: { value: "NewPass123" },
    });
    fireEvent.change(screen.getByLabelText("تأكيد كلمة المرور الجديدة"), {
      target: { value: "Different123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "حفظ كلمة المرور" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("غير متطابقتين");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("submits the change, stores the new tokens and refreshes the profile", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/auth/change-password") {
        expect(JSON.parse(String(init?.body))).toEqual({
          current_password: "OldPass123",
          new_password: "NewPass123",
        });
        return jsonResponse({ access_token: "new-access", refresh_token: "new-refresh" });
      }
      if (url === "/api/v1/auth/me") {
        return jsonResponse(PROFILE);
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/change-password"]}>
        <AuthProvider>
          <Routes>
            <Route path="/change-password" element={<ChangePassword />} />
            <Route path="/" element={<div>لوحة التحكم</div>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText("كلمة المرور الحالية"), {
      target: { value: "OldPass123" },
    });
    fireEvent.change(screen.getByLabelText("كلمة المرور الجديدة"), {
      target: { value: "NewPass123" },
    });
    fireEvent.change(screen.getByLabelText("تأكيد كلمة المرور الجديدة"), {
      target: { value: "NewPass123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "حفظ كلمة المرور" }));

    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("تم تغيير كلمة المرور"),
    );
    expect(tokenStore.access).toBe("new-access");
    expect(tokenStore.refresh).toBe("new-refresh");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { studentLabel, type StudentOption } from "../api/pickerOptions";
import SearchPicker from "./SearchPicker";

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("SearchPicker", () => {
  it("searches the server and selects an option beyond the first page", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.startsWith("/api/v1/students?")) {
        return jsonResponse({
          items: [{ id: 250, student_no: "S250", full_name: "طالب بعيد" }],
          total: 1,
          page: 1,
          page_size: 20,
        });
      }
      throw new Error(`unexpected fetch ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const onChange = vi.fn();

    render(
      <SearchPicker<StudentOption>
        label="الطالب"
        value=""
        onChange={onChange}
        endpoint="/students"
        toLabel={studentLabel}
      />,
    );

    const input = screen.getByRole("combobox", { name: "الطالب" });
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "بعيد" } });

    const option = await screen.findByRole("option", { name: "S250 — طالب بعيد" });
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("search=%D8%A8%D8%B9%D9%8A%D8%AF")),
    ).toBe(true);

    fireEvent.click(option);
    expect(onChange).toHaveBeenCalledWith("250");
    expect(input).toHaveValue("S250 — طالب بعيد");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("clears an optional selection", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse({ items: [], total: 0, page: 1, page_size: 20 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const onChange = vi.fn();

    render(
      <SearchPicker<StudentOption>
        label="الطالب"
        value="7"
        onChange={onChange}
        endpoint="/students"
        toLabel={studentLabel}
        clearLabel="بدون طالب"
      />,
    );

    const input = screen.getByRole("combobox", { name: "الطالب" });
    fireEvent.focus(input);
    const clearOption = await screen.findByRole("option", { name: "بدون طالب" });
    fireEvent.click(clearOption);
    expect(onChange).toHaveBeenCalledWith("");
  });

  it("selects with the keyboard without submitting the form", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({
          items: [
            { id: 1, student_no: "S1", full_name: "سارة" },
            { id: 2, student_no: "S2", full_name: "سالم" },
          ],
          total: 2,
          page: 1,
          page_size: 20,
        }),
      ),
    );
    const onChange = vi.fn();
    const onSubmit = vi.fn();

    render(
      <form onSubmit={onSubmit}>
        <SearchPicker<StudentOption>
          label="الطالب"
          value=""
          onChange={onChange}
          endpoint="/students"
          toLabel={studentLabel}
        />
      </form>,
    );

    const input = screen.getByRole("combobox", { name: "الطالب" });
    fireEvent.focus(input);
    await screen.findByRole("option", { name: "S1 — سارة" });

    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "ArrowUp" });
    fireEvent.keyDown(input, { key: "Enter" });

    expect(onChange).toHaveBeenCalledWith("1");
    expect(input).toHaveValue("S1 — سارة");
    expect(onSubmit).not.toHaveBeenCalled();
  });
});

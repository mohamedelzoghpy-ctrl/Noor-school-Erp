import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import Pagination from "./Pagination";

describe("Pagination", () => {
  it("does not render when everything fits on one page", () => {
    const { container } = render(
      <Pagination page={1} pageSize={20} total={20} onPageChange={() => undefined} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("shows page metadata and calls onPageChange", () => {
    const onPageChange = vi.fn();
    render(<Pagination page={2} pageSize={20} total={45} onPageChange={onPageChange} />);

    expect(screen.getByText("صفحة 2 من 3 — 45 سجل")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "السابق" }));
    fireEvent.click(screen.getByRole("button", { name: "التالي" }));
    expect(onPageChange).toHaveBeenNthCalledWith(1, 1);
    expect(onPageChange).toHaveBeenNthCalledWith(2, 3);
  });

  it("disables edge buttons", () => {
    const { rerender } = render(
      <Pagination page={1} pageSize={10} total={30} onPageChange={() => undefined} />,
    );
    expect(screen.getByRole("button", { name: "السابق" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "التالي" })).toBeEnabled();

    rerender(<Pagination page={3} pageSize={10} total={30} onPageChange={() => undefined} />);
    expect(screen.getByRole("button", { name: "التالي" })).toBeDisabled();
  });
});

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import PrintPreviewButton from "./PrintPreviewButton";

describe("PrintPreviewButton", () => {
  it("opens the preview modal with the page content and closes it", () => {
    render(
      <div>
        <div className="page">
          <h2>تقارير المدرسة</h2>
        </div>
        <PrintPreviewButton />
      </div>,
    );

    expect(screen.queryByRole("heading", { name: "معاينة الطباعة" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "🖨️ طباعة" }));

    expect(screen.getByRole("heading", { name: "معاينة الطباعة" })).toBeInTheDocument();
    expect(screen.getAllByText("تقارير المدرسة").length).toBeGreaterThan(1);
    expect(screen.getByRole("button", { name: "🖨️ اطبع الآن" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "✕ إغلاق" }));
    expect(screen.queryByRole("heading", { name: "معاينة الطباعة" })).not.toBeInTheDocument();
  });

  it("triggers printing from the preview modal without errors", () => {
    render(
      <div>
        <div className="page">محتوى للطباعة</div>
        <PrintPreviewButton />
      </div>,
    );
    fireEvent.click(screen.getByRole("button", { name: "🖨️ طباعة" }));
    fireEvent.click(screen.getByRole("button", { name: "🖨️ اطبع الآن" }));
    expect(screen.getByRole("heading", { name: "معاينة الطباعة" })).toBeInTheDocument();
  });
});

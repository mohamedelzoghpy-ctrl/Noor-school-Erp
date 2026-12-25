import { useState } from "react";

type Props = {
  className?: string;
  label?: string;
  title?: string;
};

export default function PrintPreviewButton({
  className = "btn",
  label = "🖨️ طباعة",
  title = "طباعة",
}: Props) {
  const [preview, setPreview] = useState<string | null>(null);

  const open = () => {
    const page = document.querySelector(".page");
    setPreview(page ? page.innerHTML : "");
  };

  const printNow = (html: string) => {
    const frame = document.createElement("iframe");
    frame.style.cssText = "position:fixed;right:0;bottom:0;border:0;width:0;height:0;";
    document.body.appendChild(frame);
    const win = frame.contentWindow;
    if (!win) {
      setPreview(null);
      return;
    }
    const css = Array.from(document.querySelectorAll('link[rel="stylesheet"]'))
      .map((link) => (link as HTMLLinkElement).href)
      .filter(Boolean)
      .map((href) => `<link rel="stylesheet" href="${href}">`)
      .join("");
    win.document.open();
    win.document.write(
      `<!doctype html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><title>طباعة</title>` +
        css +
        `<style>@page{size:A4;margin:10mm}body{margin:0;background:#fff;padding:14px}.page{padding:0;max-width:none}</style></head><body><div class="page">` +
        html +
        `</div></body></html>`,
    );
    win.document.close();
    win.focus();
    setTimeout(() => {
      try {
        win.print();
      } catch {
        /* ignore */
      }
    }, 400);
    win.addEventListener("afterprint", () => setTimeout(() => frame.remove(), 500));
    setTimeout(() => frame.remove(), 120000);
  };

  return (
    <>
      <button className={className} type="button" onClick={open} title={title}>
        {label}
      </button>
      {preview !== null && (
        <div className="modal-backdrop" onClick={() => setPreview(null)}>
          <div
            className="modal-card"
            onClick={(event) => event.stopPropagation()}
            style={{ maxWidth: 960, width: "95%" }}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginBottom: 12,
                gap: 8,
              }}
            >
              <h3 style={{ margin: 0 }}>معاينة الطباعة</h3>
              <button className="btn" type="button" onClick={() => setPreview(null)}>
                ✕ إغلاق
              </button>
            </div>
            <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
              <button className="btn btn-primary" type="button" onClick={() => printNow(preview)}>
                🖨️ اطبع الآن
              </button>
            </div>
            <div
              style={{
                maxHeight: "65vh",
                overflow: "auto",
                border: "1px solid var(--border)",
                borderRadius: 10,
                padding: 12,
                background: "#fff",
              }}
              dangerouslySetInnerHTML={{ __html: preview }}
            />
          </div>
        </div>
      )}
    </>
  );
}

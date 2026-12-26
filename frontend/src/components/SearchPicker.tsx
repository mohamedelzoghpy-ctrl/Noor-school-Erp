import { useEffect, useId, useState } from "react";

import { apiFetch } from "../api/client";

type Props<T extends { id: number }> = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** List endpoint that supports `?search=` and returns `{ items }`. */
  endpoint: string;
  toLabel: (item: T) => string;
  placeholder?: string;
  /** Text of a clear option; shown only when the value is optional. */
  clearLabel?: string;
  onError?: (message: string | null) => void;
};

const PAGE_SIZE = 20;
const DEBOUNCE_MS = 250;

/**
 * Search-as-you-type picker backed by the server (`?search=`) so it finds any
 * record, not only the first page of 100.
 */
export default function SearchPicker<T extends { id: number }>({
  label,
  value,
  onChange,
  endpoint,
  toLabel,
  placeholder = "اكتب للبحث…",
  clearLabel,
  onError,
}: Props<T>) {
  const listId = useId();
  const [text, setText] = useState("");
  const [selectedLabel, setSelectedLabel] = useState("");
  const [items, setItems] = useState<T[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);

  // Reset the shown text when the parent clears the selection after a submit.
  useEffect(() => {
    if (value === "") {
      setSelectedLabel("");
      setText("");
    }
  }, [value]);

  const term = value !== "" && text === selectedLabel ? "" : text.trim();

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ page_size: String(PAGE_SIZE) });
      if (term) params.set("search", term);
      setLoading(true);
      apiFetch<{ items: T[] }>(`${endpoint}?${params.toString()}`)
        .then((data) => {
          if (cancelled) return;
          setItems(data.items);
          setFailed(false);
          onError?.(null);
        })
        .catch(() => {
          if (cancelled) return;
          setItems([]);
          setFailed(true);
          onError?.("تعذر تحميل القائمة");
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, DEBOUNCE_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [open, term, endpoint, onError]);

  const select = (item: T) => {
    const nextLabel = toLabel(item);
    setSelectedLabel(nextLabel);
    setText(nextLabel);
    onChange(String(item.id));
    setOpen(false);
  };

  const clear = () => {
    setSelectedLabel("");
    setText("");
    onChange("");
    setOpen(false);
  };

  const handleInput = (next: string) => {
    setText(next);
    setOpen(true);
    if (value !== "" && next !== selectedLabel) {
      setSelectedLabel("");
      onChange("");
    }
  };

  return (
    <div className="field search-picker">
      <span>{label}</span>
      <div className="search-picker-control">
        <input
          type="search"
          role="combobox"
          aria-label={label}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          autoComplete="off"
          value={text}
          placeholder={placeholder}
          onChange={(event) => handleInput(event.target.value)}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={(event) => {
            if (event.key === "Escape") setOpen(false);
          }}
        />
        {open && (
          <ul className="search-picker-list" id={listId} role="listbox" aria-label={label}>
            {clearLabel && (
              <li
                role="option"
                aria-selected={value === ""}
                className="search-picker-option"
                onMouseDown={(event) => event.preventDefault()}
                onClick={clear}
              >
                {clearLabel}
              </li>
            )}
            {loading && <li className="muted search-picker-empty">جارٍ البحث…</li>}
            {!loading && failed && (
              <li className="muted search-picker-empty">تعذر تحميل القائمة</li>
            )}
            {!loading && !failed && items.length === 0 && (
              <li className="muted search-picker-empty">لا نتائج</li>
            )}
            {items.map((item) => (
              <li
                key={item.id}
                role="option"
                aria-selected={String(item.id) === value}
                className="search-picker-option"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => select(item)}
              >
                {toLabel(item)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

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
const CLEAR_KEY = "__clear__";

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
  // Keep the latest onError in a ref so an inline callback does not refetch.
  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  const [text, setText] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [selectedLabel, setSelectedLabel] = useState("");
  const [items, setItems] = useState<T[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  // Keep in sync when the parent clears or changes the value from outside.
  useEffect(() => {
    if (value === "") {
      setSelectedId("");
      setSelectedLabel("");
      setText("");
    } else if (value !== selectedId) {
      setSelectedId(value);
      setSelectedLabel("");
      setText("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only react to parent changes
  }, [value]);

  const term = value !== "" && text === selectedLabel ? "" : text.trim();

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setItems([]);
    setFailed(false);
    setActiveIndex(-1);
    setLoading(true);
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ page_size: String(PAGE_SIZE) });
      if (term) params.set("search", term);
      apiFetch<{ items: T[] }>(`${endpoint}?${params.toString()}`)
        .then((data) => {
          if (cancelled) return;
          setItems(Array.isArray(data?.items) ? data.items : []);
          onErrorRef.current?.(null);
        })
        .catch(() => {
          if (cancelled) return;
          setItems([]);
          setFailed(true);
          onErrorRef.current?.("تعذر تحميل القائمة");
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, DEBOUNCE_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      setLoading(false);
    };
  }, [open, term, endpoint]);

  const select = (item: T) => {
    const nextLabel = toLabel(item);
    setSelectedId(String(item.id));
    setSelectedLabel(nextLabel);
    setText(nextLabel);
    onChange(String(item.id));
    setOpen(false);
  };

  const clear = () => {
    setSelectedId("");
    setSelectedLabel("");
    setText("");
    onChange("");
    setOpen(false);
  };

  const choices: { key: string; label: string; selected: boolean; pick: () => void }[] = [
    ...(clearLabel
      ? [{ key: CLEAR_KEY, label: clearLabel, selected: value === "", pick: clear }]
      : []),
    ...items.map((item) => ({
      key: String(item.id),
      label: toLabel(item),
      selected: String(item.id) === value,
      pick: () => select(item),
    })),
  ];

  const handleInput = (next: string) => {
    setText(next);
    setOpen(true);
    setActiveIndex(-1);
    if (value !== "" && next !== selectedLabel) {
      setSelectedId("");
      setSelectedLabel("");
      onChange("");
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape") {
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      if (choices.length === 0) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      setActiveIndex((current) => {
        const next = current + step;
        if (next < 0) return choices.length - 1;
        if (next >= choices.length) return 0;
        return next;
      });
      return;
    }
    if (event.key === "Enter" && open && activeIndex >= 0 && choices[activeIndex]) {
      event.preventDefault();
      choices[activeIndex].pick();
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
          aria-activedescendant={
            open && activeIndex >= 0 ? `${listId}-option-${activeIndex}` : undefined
          }
          autoComplete="off"
          value={text}
          placeholder={placeholder}
          onChange={(event) => handleInput(event.target.value)}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={handleKeyDown}
        />
        {open && (
          <ul className="search-picker-list" id={listId} role="listbox" aria-label={label}>
            {choices.map((choice, index) => (
              <li
                key={choice.key}
                id={`${listId}-option-${index}`}
                role="option"
                aria-selected={choice.selected}
                className="search-picker-option"
                data-active={index === activeIndex ? "true" : undefined}
                onMouseDown={(event) => event.preventDefault()}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={choice.pick}
              >
                {choice.label}
              </li>
            ))}
            {loading && <li className="muted search-picker-empty">جارٍ البحث…</li>}
            {!loading && failed && (
              <li className="muted search-picker-empty">تعذر تحميل القائمة</li>
            )}
            {!loading && !failed && items.length === 0 && (
              <li className="muted search-picker-empty">لا نتائج</li>
            )}
          </ul>
        )}
      </div>
    </div>
  );
}

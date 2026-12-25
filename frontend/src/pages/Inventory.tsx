import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch, apiFetchPage } from "../api/client";
import Pagination from "../components/Pagination";
import { useAuth } from "../auth/AuthContext";
import AttachmentsPanel from "../components/AttachmentsPanel";
import type { InventoryItem, Movement } from "../api/transportInventoryTypes";

type Student = { id: number; student_no: string; full_name: string };

const CATEGORY_LABELS: Record<string, string> = {
  book: "كتاب",
  uniform: "مدرسة/ملابس",
  other: "أخرى",
};

const TYPE_LABELS: Record<string, string> = {
  in: "استلام",
  out: "صرف",
};

const MOVEMENTS_PAGE_SIZE = 20;

const money = (value: number | string | null | undefined) => `${Number(value ?? 0).toFixed(2)}`;

export default function Inventory() {
  const { can } = useAuth();
  const canManageInventory = can("inventory.manage");

  const [items, setItems] = useState<InventoryItem[]>([]);
  const [movements, setMovements] = useState<Movement[]>([]);
  const [movementPage, setMovementPage] = useState(1);
  const [movementTotal, setMovementTotal] = useState(0);
  const [students, setStudents] = useState<Student[]>([]);
  const [filterItem, setFilterItem] = useState("");

  const [itemName, setItemName] = useState("");
  const [itemCategory, setItemCategory] = useState("book");
  const [itemSku, setItemSku] = useState("");
  const [itemUnit, setItemUnit] = useState("قطعة");
  const [itemPrice, setItemPrice] = useState("0");
  const [itemReorder, setItemReorder] = useState("0");

  const [movementItemId, setMovementItemId] = useState("");
  const [movementType, setMovementType] = useState<"in" | "out">("in");
  const [movementQty, setMovementQty] = useState("1");
  const [movementPrice, setMovementPrice] = useState("");
  const [movementReason, setMovementReason] = useState("");
  const [movementStudentId, setMovementStudentId] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [attachmentsItem, setAttachmentsItem] = useState<InventoryItem | null>(null);

  const loadItems = useCallback(async () => {
    setItems(await apiFetch<InventoryItem[]>("/inventory/items?page_size=500"));
  }, []);

  const loadMovements = useCallback(async (page = 1, itemId?: string) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(MOVEMENTS_PAGE_SIZE),
    });
    if (itemId) params.set("item_id", itemId);
    const result = await apiFetchPage<Movement[]>(`/inventory/movements?${params.toString()}`);
    setMovements(result.data);
    setMovementTotal(result.total);
    setMovementPage(result.page);
  }, []);

  const loadStudents = useCallback(async () => {
    const data = await apiFetch<{ items: Student[] }>("/students?page_size=100");
    setStudents(data.items);
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await Promise.all([loadItems(), loadStudents()]);
        if (!active) return;
        if (items.length > 0) setMovementItemId(String(items[0].id));
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل المخزون");
      }
    })();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadItems, loadStudents]);

  useEffect(() => {
    void loadMovements(movementPage, filterItem || undefined).catch((err: unknown) =>
      setError(err instanceof Error ? err.message : "تعذر تحميل الحركات"),
    );
  }, [filterItem, movementPage, loadMovements]);

  const createItem = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/inventory/items", {
        method: "POST",
        body: JSON.stringify({
          name: itemName,
          category: itemCategory,
          sku: itemSku || null,
          unit: itemUnit || "قطعة",
          unit_price: Number(itemPrice) || 0,
          reorder_level: Number(itemReorder) || 0,
        }),
      });
      setItemName("");
      setItemSku("");
      setItemPrice("0");
      setItemReorder("0");
      await loadItems();
      setMessage("تمت إضافة الصنف");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إضافة الصنف");
    } finally {
      setBusy(false);
    }
  };

  const createMovement = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!movementItemId) throw new Error("اختر الصنف");
      await apiFetch("/inventory/movements", {
        method: "POST",
        body: JSON.stringify({
          item_id: Number(movementItemId),
          movement_type: movementType,
          quantity: Number(movementQty) || 1,
          unit_price: movementPrice ? Number(movementPrice) : null,
          reason: movementReason || null,
          student_id: movementStudentId ? Number(movementStudentId) : null,
        }),
      });
      setMovementQty("1");
      setMovementPrice("");
      setMovementReason("");
      setMovementStudentId("");
      await loadItems();
      await loadMovements(movementPage, filterItem || undefined);
      setMessage("تم تسجيل الحركة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الحركة");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>المخزون</h2>
          <p className="muted">أصناف المدرسة والحركات: استلام يزيد الرصيد، صرف يقلصه.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>أصناف جديدة</h3>
        {canManageInventory ? (
          <form className="form-grid" onSubmit={(event) => void createItem(event)}>
            <label className="field">
              <span>اسم الصنف</span>
              <input
                value={itemName}
                onChange={(event) => setItemName(event.target.value)}
                required
                minLength={2}
              />
            </label>
            <label className="field">
              <span>الفئة</span>
              <select
                value={itemCategory}
                onChange={(event) => setItemCategory(event.target.value)}
              >
                {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>رمز الصنف (SKU)</span>
              <input value={itemSku} onChange={(event) => setItemSku(event.target.value)} />
            </label>
            <label className="field">
              <span>الوحدة</span>
              <input value={itemUnit} onChange={(event) => setItemUnit(event.target.value)} />
            </label>
            <label className="field">
              <span>سعر الوحدة</span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={itemPrice}
                onChange={(event) => setItemPrice(event.target.value)}
              />
            </label>
            <label className="field">
              <span>حد إعادة الطلب</span>
              <input
                type="number"
                min="0"
                value={itemReorder}
                onChange={(event) => setItemReorder(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إضافة صنف
              </button>
            </div>
          </form>
        ) : (
          <p className="muted">إضافة أصناف تحتاج صلاحية إدارة المخزون.</p>
        )}

        <div className="table-card" style={{ marginTop: 12 }}>
          <table className="table">
            <thead>
              <tr>
                <th>الصنف</th>
                <th>الفئة</th>
                <th>SKU</th>
                <th>الرصيد</th>
                <th>حد إعادة الطلب</th>
                <th>السعر</th>
                <th>الحالة</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 ? (
                <tr>
                  <td className="empty-cell" colSpan={8}>
                    لا توجد أصناف.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr
                    key={item.id}
                    style={
                      item.stock_qty <= item.reorder_level && item.is_active
                        ? { background: "#fff7ed" }
                        : undefined
                    }
                  >
                    <td>{item.name}</td>
                    <td>{CATEGORY_LABELS[item.category] ?? item.category}</td>
                    <td>{item.sku ?? "—"}</td>
                    <td>
                      {item.stock_qty} {item.unit}
                    </td>
                    <td>{item.reorder_level}</td>
                    <td>{money(item.unit_price)}</td>
                    <td>
                      <span className={`badge ${item.is_active ? "badge-active" : ""}`}>
                        {item.is_active ? "فعّال" : "موقوف"}
                      </span>
                    </td>
                    <td>
                      {can("attachments.view") && (
                        <button
                          className="btn btn-small"
                          type="button"
                          onClick={() => setAttachmentsItem(item)}
                        >
                          مرفقات
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {items.some((item) => item.stock_qty <= item.reorder_level && item.is_active) && (
          <p className="muted" style={{ marginTop: 8 }}>
            الأصناف المظللة شبه منتهية أو منتهية (الرصيد عند حد إعادة الطلب أو أقل).
          </p>
        )}
      </section>

      <section className="card">
        <h3>حركة مخزون جديدة</h3>
        {canManageInventory ? (
          <form className="form-grid" onSubmit={(event) => void createMovement(event)}>
            <label className="field">
              <span>الصنف</span>
              <select
                value={movementItemId}
                onChange={(event) => setMovementItemId(event.target.value)}
                required
              >
                <option value="">اختر الصنف</option>
                {items
                  .filter((item) => item.is_active)
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} (الرصيد: {item.stock_qty})
                    </option>
                  ))}
              </select>
            </label>
            <label className="field">
              <span>النوع</span>
              <select
                value={movementType}
                onChange={(event) => setMovementType(event.target.value as "in" | "out")}
              >
                <option value="in">استلام</option>
                <option value="out">صرف / بيع</option>
              </select>
            </label>
            <label className="field">
              <span>الكمية</span>
              <input
                type="number"
                min="1"
                value={movementQty}
                onChange={(event) => setMovementQty(event.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>سعر الوحدة (اختياري)</span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={movementPrice}
                onChange={(event) => setMovementPrice(event.target.value)}
              />
            </label>
            <label className="field">
              <span>الطالب (للصرف النصلي)</span>
              <select
                value={movementStudentId}
                onChange={(event) => setMovementStudentId(event.target.value)}
              >
                <option value="">بدون طالب</option>
                {students.map((student) => (
                  <option key={student.id} value={student.id}>
                    {student.student_no} — {student.full_name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>السبب / المرجع</span>
              <input
                value={movementReason}
                onChange={(event) => setMovementReason(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                تسجيل الحركة
              </button>
            </div>
          </form>
        ) : (
          <p className="muted">تسجيل الحركات يحتاج صلاحية إدارة المخزون.</p>
        )}
      </section>

      <section className="card">
        <h3>الحركات</h3>
        <div className="search-row">
          <select
            value={filterItem}
            onChange={(event) => {
              setFilterItem(event.target.value);
              setMovementPage(1);
            }}
          >
            <option value="">كل الأصناف</option>
            {items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </div>
        {movements.length === 0 ? (
          <div className="muted">لا توجد حركات.</div>
        ) : (
          <div className="table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>التاريخ</th>
                  <th>الصنف</th>
                  <th>النوع</th>
                  <th>الكمية</th>
                  <th>السعر</th>
                  <th>الرصيد بعد</th>
                  <th>الطالب</th>
                  <th>السبب</th>
                </tr>
              </thead>
              <tbody>
                {movements.map((movement) => (
                  <tr key={movement.id}>
                    <td>{movement.created_at ? movement.created_at.slice(0, 10) : "—"}</td>
                    <td>{movement.item_name}</td>
                    <td>{TYPE_LABELS[movement.movement_type] ?? movement.movement_type}</td>
                    <td>{movement.quantity}</td>
                    <td>{money(movement.unit_price)}</td>
                    <td>{movement.stock_qty}</td>
                    <td>
                      {movement.student_id
                        ? (students.find((student) => student.id === movement.student_id)
                            ?.student_no ?? movement.student_id)
                        : "—"}
                    </td>
                    <td>{movement.reason ?? movement.reference ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={movementPage}
              pageSize={MOVEMENTS_PAGE_SIZE}
              total={movementTotal}
              onPageChange={setMovementPage}
            />
          </div>
        )}
      </section>

      {attachmentsItem && (
        <div className="modal-backdrop" onClick={() => setAttachmentsItem(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="page-head">
              <h3 style={{ margin: 0 }}>مرفقات: {attachmentsItem.name}</h3>
              <button className="btn" type="button" onClick={() => setAttachmentsItem(null)}>
                إغلاق
              </button>
            </div>
            <AttachmentsPanel entityType="inventory_item" entityId={attachmentsItem.id} />
          </div>
        </div>
      )}
    </div>
  );
}

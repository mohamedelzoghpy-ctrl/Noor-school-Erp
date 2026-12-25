import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import type { ApiPage } from "../api/types";
import { useAuth } from "../auth/AuthContext";

type UserRow = {
  id: number;
  username: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  role_id: number | null;
  role_code: string | null;
  role_name: string | null;
  is_active: boolean;
  must_change_password: boolean;
};

type Role = {
  id: number;
  code: string;
  name: string;
  description: string | null;
  is_system: boolean;
};

type Permission = { code: string; module: string; name_ar: string | null };

const PAGE_SIZE = 20;

const EMPTY_FORM = {
  username: "",
  password: "",
  full_name: "",
  email: "",
  phone: "",
  role_id: "",
  is_active: true,
};

export default function Users() {
  const { can, me } = useAuth();
  const canView = can("users.view");
  const canManage = can("users.manage");
  const ownRoleId = me?.role_id ?? null;

  const [data, setData] = useState<ApiPage<UserRow> | null>(null);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [roles, setRoles] = useState<Role[]>([]);
  const [permissions, setPermissions] = useState<Permission[]>([]);

  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);

  const [permRoleId, setPermRoleId] = useState<number | null>(null);
  const [rolePerms, setRolePerms] = useState<Set<string>>(new Set());
  const [permBusy, setPermBusy] = useState(false);

  const fetchUsers = useCallback(async (targetPage: number, targetSearch: string) => {
    setError(null);
    const params = new URLSearchParams({ page: String(targetPage), page_size: String(PAGE_SIZE) });
    if (targetSearch) params.set("search", targetSearch);
    try {
      const result = await apiFetch<ApiPage<UserRow>>(`/users?${params.toString()}`);
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل المستخدمين");
    }
  }, []);

  const fetchRoles = useCallback(async () => {
    try {
      const list = await apiFetch<Role[]>("/users/roles");
      setRoles(list);
      setPermRoleId((prev) => {
        if (prev !== null || !list.length) return prev;
        return (list.find((r) => r.id !== ownRoleId) ?? list[0]).id;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الأدوار");
    }
  }, [ownRoleId]);

  const fetchPermissions = useCallback(async () => {
    try {
      const list = await apiFetch<Permission[]>("/users/permissions");
      setPermissions(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل الصلاحيات");
    }
  }, []);

  const fetchRolePerms = useCallback(async (roleId: number) => {
    try {
      const codes = await apiFetch<string[]>(`/users/roles/${roleId}/permissions`);
      setRolePerms(new Set(codes));
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تحميل صلاحيات الدور");
    }
  }, []);

  useEffect(() => {
    if (!canView) return;
    void fetchUsers(page, search);
  }, [canView, fetchUsers, page, search]);

  useEffect(() => {
    if (!canView) return;
    void fetchRoles();
    void fetchPermissions();
  }, [canView, fetchRoles, fetchPermissions]);

  useEffect(() => {
    if (permRoleId !== null) void fetchRolePerms(permRoleId);
  }, [permRoleId, fetchRolePerms]);

  const submitSearch = (event: FormEvent) => {
    event.preventDefault();
    setPage(1);
    setSearch(searchInput.trim());
  };

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setShowForm(true);
    setError(null);
    setMessage(null);
  };

  const openEdit = (u: UserRow) => {
    setEditingId(u.id);
    setForm({
      username: u.username,
      password: "",
      full_name: u.full_name,
      email: u.email ?? "",
      phone: u.phone ?? "",
      role_id: u.role_id ? String(u.role_id) : "",
      is_active: u.is_active,
    });
    setShowForm(true);
    setError(null);
    setMessage(null);
  };

  const submitUser = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const payload: Record<string, unknown> = {
        full_name: form.full_name,
        email: form.email || null,
        phone: form.phone || null,
        role_id: form.role_id ? Number(form.role_id) : null,
        is_active: form.is_active,
      };
      if (editingId === null) {
        await apiFetch("/users", {
          method: "POST",
          body: JSON.stringify({
            username: form.username,
            password: form.password,
            full_name: form.full_name,
            email: form.email || null,
            phone: form.phone || null,
            role_id: form.role_id ? Number(form.role_id) : null,
            is_active: form.is_active,
          }),
        });
        setMessage("تم إنشاء المستخدم");
      } else {
        if (form.password) payload.password = form.password;
        await apiFetch(`/users/${editingId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setMessage("تم تحديث المستخدم");
      }
      setShowForm(false);
      setEditingId(null);
      setForm(EMPTY_FORM);
      await fetchUsers(page, search);
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ المستخدم");
    } finally {
      setBusy(false);
    }
  };

  const editingOwnRole = permRoleId !== null && permRoleId === ownRoleId;
  const editingSelf = editingId !== null && editingId === me?.id;

  const saveRolePerms = async () => {
    if (permRoleId === null || editingOwnRole) return;
    setPermBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/users/roles/${permRoleId}/permissions`, {
        method: "PUT",
        body: JSON.stringify(Array.from(rolePerms)),
      });
      setMessage("تم حفظ صلاحيات الدور");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر حفظ الصلاحيات");
    } finally {
      setPermBusy(false);
    }
  };

  const togglePerm = (code: string) => {
    setRolePerms((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  };

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  if (!canView) {
    return <div className="card">لا تملك صلاحية عرض المستخدمين.</div>;
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>المستخدمون والصلاحيات</h2>
          <p className="muted">إدارة حسابات المستخدمين والأدوار وصلاحياتهم.</p>
        </div>
        {canManage && (
          <button className="btn btn-primary" type="button" onClick={openCreate}>
            إضافة مستخدم
          </button>
        )}
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      {showForm && canManage && (
        <form className="card form-grid" onSubmit={(event) => void submitUser(event)}>
          {editingId === null && (
            <label className="field">
              <span>اسم المستخدم</span>
              <input
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                required
                minLength={3}
              />
            </label>
          )}
          <label className="field">
            <span>الاسم الكامل</span>
            <input
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
              required
              minLength={2}
            />
          </label>
          <label className="field">
            <span>كلمة المرور {editingId !== null && "(اتركها فارغة للإبقاء)"}</span>
            <input
              type="password"
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              required={editingId === null}
              minLength={6}
            />
          </label>
          <label className="field">
            <span>البريد الإلكتروني</span>
            <input
              type="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
          </label>
          <label className="field">
            <span>الهاتف</span>
            <input
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
          </label>
          <label className="field">
            <span>الدور</span>
            <select
              value={form.role_id}
              onChange={(e) => setForm({ ...form, role_id: e.target.value })}
              disabled={editingSelf}
            >
              <option value="">— بلا دور —</option>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} ({r.code})
                </option>
              ))}
            </select>
          </label>
          <label className="checkbox-field">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
            />
            <span>نشط</span>
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "جارٍ الحفظ..." : editingId === null ? "إنشاء" : "حفظ"}
            </button>
            <button
              className="btn"
              type="button"
              onClick={() => {
                setShowForm(false);
                setEditingId(null);
                setForm(EMPTY_FORM);
              }}
            >
              إلغاء
            </button>
          </div>
        </form>
      )}

      <form className="search-row" onSubmit={submitSearch}>
        <input
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="بحث باسم المستخدم أو الاسم..."
        />
        <button className="btn" type="submit">
          بحث
        </button>
      </form>

      <div className="card table-card">
        <table className="table">
          <thead>
            <tr>
              <th>اسم المستخدم</th>
              <th>الاسم</th>
              <th>الدور</th>
              <th>البريد</th>
              <th>الحالة</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data && data.items.length > 0 ? (
              data.items.map((u) => (
                <tr key={u.id}>
                  <td>{u.username}</td>
                  <td>{u.full_name}</td>
                  <td>{u.role_name ?? "—"}</td>
                  <td>{u.email ?? "—"}</td>
                  <td>
                    <span className={`badge ${u.is_active ? "badge-active" : ""}`}>
                      {u.is_active ? "نشط" : "موقوف"}
                    </span>
                  </td>
                  <td>
                    {canManage && (
                      <button className="btn btn-small" type="button" onClick={() => openEdit(u)}>
                        تعديل
                      </button>
                    )}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={6} className="empty-cell">
                  لا يوجد مستخدمون
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="pagination">
        <button
          className="btn"
          type="button"
          disabled={page <= 1}
          onClick={() => setPage((v) => Math.max(1, v - 1))}
        >
          السابق
        </button>
        <span className="muted">
          صفحة {page} من {totalPages}
        </span>
        <button
          className="btn"
          type="button"
          disabled={page >= totalPages}
          onClick={() => setPage((v) => v + 1)}
        >
          التالي
        </button>
      </div>

      {canManage && (
        <section className="card">
          <h3>صلاحيات الأدوار</h3>
          <div className="form-grid">
            <label className="field">
              <span>الدور</span>
              <select
                value={permRoleId ?? ""}
                onChange={(e) => setPermRoleId(Number(e.target.value))}
              >
                {roles.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.code})
                  </option>
                ))}
              </select>
            </label>
          </div>
          {editingOwnRole && (
            <div className="muted" style={{ marginBottom: 12 }}>
              لا يمكنك تعديل صلاحيات دورك.
            </div>
          )}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
              gap: 8,
              maxHeight: 360,
              overflow: "auto",
              marginBottom: 12,
            }}
          >
            {permissions.map((p) => (
              <label key={p.code} className="checkbox-field" style={{ margin: 0 }}>
                <input
                  type="checkbox"
                  checked={rolePerms.has(p.code)}
                  onChange={() => togglePerm(p.code)}
                  disabled={editingOwnRole}
                />
                <span style={{ fontSize: 13 }}>
                  {p.name_ar ?? p.code} <span className="muted">({p.code})</span>
                </span>
              </label>
            ))}
          </div>
          <button
            className="btn btn-primary"
            type="button"
            onClick={() => void saveRolePerms()}
            disabled={permBusy || editingOwnRole}
          >
            {permBusy ? "جارٍ الحفظ..." : "حفظ الصلاحيات"}
          </button>
        </section>
      )}
    </div>
  );
}

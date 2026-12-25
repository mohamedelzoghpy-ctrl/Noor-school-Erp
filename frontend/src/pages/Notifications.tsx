import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";

type NotificationItem = {
  id: number;
  user_id: number;
  title: string;
  body: string | null;
  category: string;
  entity_type: string | null;
  entity_id: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string | null;
};

type UserOption = { id: number; username: string; full_name: string };
type UsersPage = { items: UserOption[] };

const CATEGORY_LABELS: Record<string, string> = {
  general: "عام",
  attendance: "حضور",
  fees: "رسوم",
  results: "نتائج",
  transport: "نقل",
  inventory: "مخزون",
};

export default function Notifications() {
  const { can } = useAuth();
  const canSend = can("notifications.manage");

  const [items, setItems] = useState<NotificationItem[]>([]);
  const [users, setUsers] = useState<UserOption[]>([]);
  const [usersMessage, setUsersMessage] = useState<string | null>(null);
  const [unread, setUnread] = useState(0);

  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [category, setCategory] = useState("general");
  const [userId, setUserId] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [list, count] = await Promise.all([
      apiFetch<NotificationItem[]>("/notifications?limit=100"),
      apiFetch<{ unread: number }>("/notifications/unread-count"),
    ]);
    setItems(list);
    setUnread(count.unread);
  }, []);

  const loadRecipients = useCallback(async () => {
    try {
      const page = await apiFetch<UsersPage>("/users?page_size=100");
      setUsers(page.items);
      setUsersMessage(null);
    } catch {
      setUsersMessage(
        "لا يمكن تحميل المستلمين. اطلب صلاحية «عرض المستخدمين» لاستخدام اختيار المستلم.",
      );
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await load();
        if (!active) return;
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "تعذر تحميل الإشعارات");
      }
      void loadRecipients();
    })();
    return () => {
      active = false;
    };
  }, [load, loadRecipients]);

  const markRead = async (id: number) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/notifications/${id}/read`, { method: "POST" });
      await load();
      setMessage("تم تعليم الإشعار كمقروء");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تعليم الإشعار");
    } finally {
      setBusy(false);
    }
  };

  const markAllRead = async () => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
      await load();
      setMessage("تم تعليم كل الإشعارات كمقروءة");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تعليم الإشعارات");
    } finally {
      setBusy(false);
    }
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      if (!title.trim()) throw new Error("اكتب عنوان الإشعار");
      if (!userId) throw new Error("اختر المستلم");
      await apiFetch("/notifications", {
        method: "POST",
        body: JSON.stringify({
          user_id: Number(userId),
          title: title.trim(),
          body: body || null,
          category,
        }),
      });
      setTitle("");
      setBody("");
      setCategory("general");
      setUserId("");
      await load();
      setMessage("تم إرسال الإشعار");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إرسال الإشعار");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>الإشعارات</h2>
          <p className="muted">إشعارات الحساب، العدّاد غير المقروء، وإرسال إشعارات جديدة.</p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}
      {message && <div className="success-box">{message}</div>}

      <section className="card">
        <h3>الإشعارات الخاصة بي</h3>
        <div className="form-actions" style={{ marginBottom: 12 }}>
          <button className="btn" type="button" onClick={() => void load()}>
            تحديث
          </button>
          <button
            className="btn"
            type="button"
            onClick={() => void markAllRead()}
            disabled={busy || unread === 0}
          >
            تعليم الكل كمقروء ({unread})
          </button>
        </div>
        {items.length === 0 ? (
          <div className="muted">لا توجد إشعارات.</div>
        ) : (
          <ul className="notification-list">
            {items.map((item) => (
              <li key={item.id} className={item.is_read ? "" : "notification-unread"}>
                <div className="form-actions" style={{ justifyContent: "space-between" }}>
                  <div>
                    <strong>{item.title}</strong>
                    <div className="muted">
                      {CATEGORY_LABELS[item.category] ?? item.category}
                      {item.created_at ? ` — ${item.created_at.slice(0, 10)}` : ""}
                      {!item.is_read && " — جديد"}
                    </div>
                    {item.body && <p>{item.body}</p>}
                  </div>
                  {!item.is_read && (
                    <button
                      className="btn btn-small"
                      disabled={busy}
                      onClick={() => void markRead(item.id)}
                    >
                      تعليم كمقروء
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canSend && (
        <section className="card">
          <h3>إرسال إشعار جديد</h3>
          <form className="form-grid" onSubmit={(event) => void send(event)}>
            <label className="field">
              <span>المستلم</span>
              <select value={userId} onChange={(event) => setUserId(event.target.value)} required>
                <option value="">اختر المستلم</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.full_name} ({user.username})
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>الفئة</span>
              <select value={category} onChange={(event) => setCategory(event.target.value)}>
                {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>العنوان</span>
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                required
                minLength={3}
                maxLength={200}
              />
            </label>
            <div className="form-actions">
              <button className="btn btn-primary" type="submit" disabled={busy}>
                إرسال
              </button>
            </div>
          </form>
          <label className="field" style={{ marginTop: 12 }}>
            <span>النص</span>
            <textarea value={body} onChange={(event) => setBody(event.target.value)} rows={3} />
          </label>
          {usersMessage && (
            <p className="muted" style={{ marginTop: 8 }}>
              {usersMessage}
            </p>
          )}
        </section>
      )}

      {!canSend && (
        <div className="card">
          <p className="muted">
            إرسال الإشعارات يحتاج صلاحية «إرسال الإشعارات». يمكنك قراءة إشعاراتك فقط.
          </p>
        </div>
      )}
    </div>
  );
}

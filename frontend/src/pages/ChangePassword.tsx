import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";

const MIN_LENGTH = 8;

export default function ChangePassword() {
  const { me, changePassword } = useAuth();
  const navigate = useNavigate();
  const forced = Boolean(me?.must_change_password);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (newPassword.length < MIN_LENGTH) {
      setError(`كلمة المرور الجديدة يجب أن تتكون من ${MIN_LENGTH} أحرف على الأقل`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("كلمتا المرور الجديدتان غير متطابقتين");
      return;
    }
    if (newPassword === currentPassword) {
      setError("كلمة المرور الجديدة يجب أن تختلف عن الحالية");
      return;
    }
    setBusy(true);
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setMessage("تم تغيير كلمة المرور وتسجيل الخروج من الجلسات الأخرى");
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تغيير كلمة المرور");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h2>تغيير كلمة المرور</h2>
          <p className="muted">
            {forced
              ? "يجب تغيير كلمة المرور الافتراضية قبل متابعة استخدام النظام."
              : "استخدم كلمة مرور قوية لا تقل عن 8 أحرف."}
          </p>
        </div>
      </div>

      {forced && (
        <div className="error-box" role="alert">
          حسابك مُطالب بتغيير كلمة المرور أولًا. بقية الصفحات غير متاحة حتى إتمام التغيير.
        </div>
      )}
      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}
      {message && (
        <div className="success-box" role="status">
          {message}
        </div>
      )}

      <section className="card" style={{ maxWidth: 520 }}>
        <form className="form" onSubmit={(event) => void submit(event)}>
          <label className="field">
            <span>كلمة المرور الحالية</span>
            <input
              type="password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              required
              autoComplete="current-password"
            />
          </label>
          <label className="field">
            <span>كلمة المرور الجديدة</span>
            <input
              type="password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              required
              minLength={MIN_LENGTH}
              autoComplete="new-password"
            />
          </label>
          <label className="field">
            <span>تأكيد كلمة المرور الجديدة</span>
            <input
              type="password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              required
              minLength={MIN_LENGTH}
              autoComplete="new-password"
            />
          </label>
          <div className="form-actions">
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "جارٍ التغيير..." : "حفظ كلمة المرور"}
            </button>
            {!forced && (
              <button className="btn" type="button" onClick={() => navigate(-1)}>
                رجوع
              </button>
            )}
            {!forced && message && (
              <button className="btn" type="button" onClick={() => navigate("/")}>
                العودة إلى لوحة التحكم
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}

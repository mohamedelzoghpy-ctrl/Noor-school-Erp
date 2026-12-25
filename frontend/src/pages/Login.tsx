import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";

export default function Login() {
  const { me, login, bootstrap } = useAuth();
  const navigate = useNavigate();
  const [needsSetup, setNeedsSetup] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [schoolName, setSchoolName] = useState("");
  const [schoolCode, setSchoolCode] = useState("");
  const [adminFullName, setAdminFullName] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch<{ needs_setup: boolean }>("/auth/bootstrap/status")
      .then((data) => {
        if (active) setNeedsSetup(data.needs_setup);
      })
      .catch(() => {
        if (active) setNeedsSetup(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (me) navigate("/", { replace: true });
  }, [me, navigate]);

  const submitLogin = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login({ username, password, schoolCode: schoolCode || undefined });
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر تسجيل الدخول");
    } finally {
      setBusy(false);
    }
  };

  const submitSetup = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await bootstrap({
        schoolName,
        schoolCode,
        adminUsername: username,
        adminPassword: password,
        adminFullName,
      });
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "تعذر إعداد النظام");
    } finally {
      setBusy(false);
    }
  };

  if (needsSetup === null) {
    return <div className="center-page">جارٍ التحميل...</div>;
  }

  return (
    <div className="center-page login-page">
      <div className="auth-card">
        <h1>
          <span className="auth-logo">🎓</span>
          نظام إدارة المدرسة
        </h1>
        <p className="subtitle">
          {needsSetup ? "الإعداد الأول: أنشئ المدرسة وحساب المدير العام" : "سجّل الدخول للمتابعة"}
        </p>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        {needsSetup ? (
          <form className="form" onSubmit={(event) => void submitSetup(event)}>
            <label className="field">
              <span>اسم المدرسة</span>
              <input
                value={schoolName}
                onChange={(event) => setSchoolName(event.target.value)}
                required
                minLength={2}
                placeholder="مدرسة النور"
              />
            </label>
            <label className="field">
              <span>رمز المدرسة</span>
              <input
                value={schoolCode}
                onChange={(event) => setSchoolCode(event.target.value)}
                required
                pattern="[A-Za-z0-9_-]+"
                placeholder="NOOR"
              />
            </label>
            <label className="field">
              <span>اسم المدير الكامل</span>
              <input
                value={adminFullName}
                onChange={(event) => setAdminFullName(event.target.value)}
                required
                placeholder="أحمد محمد"
              />
            </label>
            <label className="field">
              <span>اسم المستخدم للمدير</span>
              <input
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                required
                minLength={3}
                placeholder="admin"
              />
            </label>
            <label className="field">
              <span>كلمة المرور</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                minLength={6}
                placeholder="6 أحرف على الأقل"
              />
            </label>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "جارٍ الإعداد..." : "إنشاء المدرسة والمدير"}
            </button>
          </form>
        ) : (
          <form className="form" onSubmit={(event) => void submitLogin(event)}>
            <label className="field">
              <span>رمز المدرسة (اتركه فارغًا إن كانت مدرسة واحدة)</span>
              <input
                value={schoolCode}
                onChange={(event) => setSchoolCode(event.target.value)}
                placeholder="NOOR"
              />
            </label>
            <label className="field">
              <span>اسم المستخدم</span>
              <input
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                required
                autoComplete="username"
              />
            </label>
            <label className="field">
              <span>كلمة المرور</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                autoComplete="current-password"
              />
            </label>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? "جارٍ الدخول..." : "تسجيل الدخول"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

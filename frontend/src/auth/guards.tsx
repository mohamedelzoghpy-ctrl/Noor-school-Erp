import type { ReactElement } from "react";
import { Navigate, Outlet } from "react-router-dom";

import { useAuth } from "./AuthContext";

export function RequireAuth({ children }: { children: ReactElement }) {
  const { me, loading } = useAuth();
  if (loading) {
    return (
      <div className="center-page" role="status">
        جارٍ التحميل...
      </div>
    );
  }
  if (!me) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

/** Redirects home when the current user lacks the required permission. */
export function RequirePermission({
  permission,
  children,
}: {
  permission: string;
  children: ReactElement;
}) {
  const { me, loading, can } = useAuth();
  if (loading) {
    return (
      <div className="center-page" role="status">
        جارٍ التحميل...
      </div>
    );
  }
  if (!me || !can(permission)) {
    return <Navigate to="/" replace />;
  }
  return children;
}

/** Redirects to the change-password screen while must_change_password is set. */
export function RequirePasswordChanged({ children }: { children: ReactElement }) {
  const { me } = useAuth();
  if (me?.must_change_password) {
    return <Navigate to="/change-password" replace />;
  }
  return children;
}

export function PasswordChangedOutlet() {
  return (
    <RequirePasswordChanged>
      <Outlet />
    </RequirePasswordChanged>
  );
}

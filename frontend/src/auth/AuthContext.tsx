import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { apiFetch, tokenStore } from "../api/client";
import type { AuthResponse, Me } from "../api/types";

type LoginInput = {
  username: string;
  password: string;
  schoolCode?: string;
};

type BootstrapInput = {
  schoolName: string;
  schoolCode: string;
  adminUsername: string;
  adminPassword: string;
  adminFullName: string;
};

type AuthState = {
  me: Me | null;
  loading: boolean;
  login: (input: LoginInput) => Promise<void>;
  bootstrap: (input: BootstrapInput) => Promise<void>;
  logout: () => Promise<void>;
  can: (permission: string) => boolean;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      if (!tokenStore.access) {
        setLoading(false);
        return;
      }
      try {
        const data = await apiFetch<Me>("/auth/me");
        if (active) setMe(data);
      } catch {
        tokenStore.clear();
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, []);

  const applyAuth = useCallback((data: AuthResponse) => {
    tokenStore.set(data.access_token, data.refresh_token);
    setMe(data.user);
  }, []);

  const login = useCallback(
    async (input: LoginInput) => {
      const data = await apiFetch<AuthResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: input.username,
          password: input.password,
          school_code: input.schoolCode || null,
        }),
      });
      applyAuth(data);
    },
    [applyAuth],
  );

  const bootstrap = useCallback(
    async (input: BootstrapInput) => {
      const data = await apiFetch<AuthResponse>("/auth/bootstrap", {
        method: "POST",
        body: JSON.stringify({
          school_name: input.schoolName,
          school_code: input.schoolCode,
          admin_username: input.adminUsername,
          admin_password: input.adminPassword,
          admin_full_name: input.adminFullName,
        }),
      });
      applyAuth(data);
    },
    [applyAuth],
  );

  const logout = useCallback(async () => {
    const refresh = tokenStore.refresh;
    try {
      if (refresh) {
        await apiFetch("/auth/logout", {
          method: "POST",
          body: JSON.stringify({ refresh_token: refresh }),
        });
      }
    } catch {
      // الخروج المحلي يكفي
    }
    tokenStore.clear();
    setMe(null);
  }, []);

  const can = useCallback(
    (permission: string) => me?.permissions.includes(permission) ?? false,
    [me],
  );

  const value = useMemo<AuthState>(
    () => ({ me, loading, login, bootstrap, logout, can }),
    [me, loading, login, bootstrap, logout, can],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}

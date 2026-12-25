const ACCESS_KEY = "school_erp_access";
const REFRESH_KEY = "school_erp_refresh";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const tokenStore = {
  get access(): string | null {
    return localStorage.getItem(ACCESS_KEY);
  },
  get refresh(): string | null {
    return localStorage.getItem(REFRESH_KEY);
  },
  set(access: string, refresh: string): void {
    localStorage.setItem(ACCESS_KEY, access);
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear(): void {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

async function refreshTokens(): Promise<boolean> {
  const refresh = tokenStore.refresh;
  if (!refresh) return false;
  try {
    const response = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!response.ok) {
      tokenStore.clear();
      return false;
    }
    const data = (await response.json()) as { access_token: string; refresh_token: string };
    tokenStore.set(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

async function authFetch(path: string, options: RequestInit, retry: boolean): Promise<Response> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const access = tokenStore.access;
  if (access) {
    headers.set("Authorization", `Bearer ${access}`);
  }

  const response = await fetch(`/api/v1${path}`, { ...options, headers });

  if (response.status === 401 && retry && tokenStore.refresh) {
    const refreshed = await refreshTokens();
    if (refreshed) {
      return authFetch(path, options, false);
    }
  }

  if (!response.ok) {
    let detail = `خطأ في الخادم (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data.detail)) {
        detail = data.detail
          .map((item: { msg?: string }) => item.msg ?? "")
          .filter(Boolean)
          .join("، ");
      }
    } catch {
      // نبقي الرسالة الافتراضية
    }
    throw new ApiError(response.status, detail);
  }

  return response;
}

export async function apiFetch<T>(path: string, options: RequestInit = {}, retry = true): Promise<T> {
  const response = await authFetch(path, options, retry);
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export type PageData<T> = {
  data: T;
  total: number;
  page: number;
  pageSize: number;
};

/** Fetch a list endpoint that exposes pagination via X-Total-Count/X-Page/X-Page-Size. */
export async function apiFetchPage<T>(path: string, options: RequestInit = {}): Promise<PageData<T>> {
  const response = await authFetch(path, options, true);
  const data = (await response.json()) as T;
  const numberHeader = (name: string, fallback: number) => {
    const raw = response.headers.get(name);
    if (raw === null) return fallback;
    const value = Number(raw);
    return Number.isFinite(value) ? value : fallback;
  };
  const fallbackLength = Array.isArray(data) ? data.length : 0;
  return {
    data,
    total: numberHeader("X-Total-Count", fallbackLength),
    page: numberHeader("X-Page", 1),
    pageSize: numberHeader("X-Page-Size", fallbackLength),
  };
}

const ACCESS_KEY = "school_erp_access";
const REFRESH_KEY = "school_erp_refresh";

export const AUTH_EXPIRED_EVENT = "school-erp:auth-expired";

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

async function doRefresh(): Promise<boolean> {
  const refresh = tokenStore.refresh;
  if (!refresh) return false;
  let response: Response;
  try {
    response = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
  } catch {
    return false;
  }
  if (!response.ok) {
    tokenStore.clear();
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    return false;
  }
  try {
    const data = (await response.json()) as { access_token: string; refresh_token: string };
    tokenStore.set(data.access_token, data.refresh_token);
    return true;
  } catch {
    return false;
  }
}

let refreshInFlight: Promise<boolean> | null = null;

/** All 401 handlers share one refresh request so rotated refresh tokens are not reused. */
export function refreshTokens(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = doRefresh().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

async function readErrorDetail(response: Response): Promise<string> {
  const fallback = `خطأ في الخادم (${response.status})`;
  try {
    const text = await response.text();
    if (!text) return fallback;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") return data.detail;
      if (Array.isArray(data.detail)) {
        return (
          data.detail
            .map((item: { msg?: string }) => item.msg ?? "")
            .filter(Boolean)
            .join("، ") || fallback
        );
      }
    } catch {
      if (response.headers.get("Content-Type")?.includes("application/json")) {
        return fallback;
      }
    }
  } catch {
    return fallback;
  }
  return fallback;
}

async function authFetch(path: string, options: RequestInit, retry: boolean): Promise<Response> {
  const headers = new Headers(options.headers);
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (options.body && !isFormData && !headers.has("Content-Type")) {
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
    throw new ApiError(response.status, await readErrorDetail(response));
  }

  return response;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retry = true,
): Promise<T> {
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
export async function apiFetchPage<T>(
  path: string,
  options: RequestInit = {},
): Promise<PageData<T>> {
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

export function filenameFromDisposition(header: string): string | null {
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch {
      // ignore malformed percent-encoding and fall back to filename=
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : null;
}

/**
 * Download a file with the Authorization header (and single-flight token refresh),
 * then trigger a browser save using the server's filename when present.
 */
export async function apiDownload(path: string, fallbackName: string): Promise<string> {
  const response = await authFetch(path, {}, true);
  const blob = await response.blob();
  const filename =
    filenameFromDisposition(response.headers.get("Content-Disposition") ?? "") ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.style.display = "none";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
  return filename;
}

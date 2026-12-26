const SESSION_HINT_KEY = "school_erp_session";
const LEGACY_TOKEN_KEYS = ["school_erp_access", "school_erp_refresh"];
const CSRF_COOKIE = "school_erp_csrf";
const CSRF_HEADER = "X-CSRF-Token";
const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export const AUTH_EXPIRED_EVENT = "school-erp:auth-expired";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * Session tokens live in HttpOnly cookies set by the API, so scripts cannot read
 * them. Only a non-secret hint stays in localStorage so a first visit does not
 * call /auth/me before the user logs in.
 */
export const tokenStore = {
  get hasSession(): boolean {
    try {
      return localStorage.getItem(SESSION_HINT_KEY) === "1";
    } catch {
      return false;
    }
  },
  set(): void {
    try {
      localStorage.setItem(SESSION_HINT_KEY, "1");
    } catch {
      // Storage may be blocked; the cookie session still works.
    }
  },
  clear(): void {
    try {
      localStorage.removeItem(SESSION_HINT_KEY);
      // Remove tokens left in localStorage by older versions.
      for (const key of LEGACY_TOKEN_KEYS) localStorage.removeItem(key);
    } catch {
      // ignore
    }
  },
};

function readCsrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const match = new RegExp(`(?:^|;\\s*)${CSRF_COOKIE}=([^;]*)`).exec(document.cookie);
  return match ? decodeURIComponent(match[1]) : null;
}

/** Cookie-authenticated writes must repeat the CSRF cookie in a header. */
function addCsrfHeader(method: string, headers: Headers): void {
  if (!UNSAFE_METHODS.has(method.toUpperCase())) return;
  const token = readCsrfToken();
  if (token) headers.set(CSRF_HEADER, token);
}

async function doRefresh(): Promise<boolean> {
  const headers = new Headers({ "Content-Type": "application/json" });
  addCsrfHeader("POST", headers);
  let response: Response;
  try {
    // The API reads the refresh token from its HttpOnly cookie and rotates it.
    response = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers,
      body: "{}",
      credentials: "same-origin",
    });
  } catch {
    return false;
  }
  if (!response.ok) {
    tokenStore.clear();
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
    return false;
  }
  return true;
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
  addCsrfHeader(options.method ?? "GET", headers);

  const response = await fetch(`/api/v1${path}`, {
    ...options,
    headers,
    credentials: "same-origin",
  });

  if (response.status === 401 && retry) {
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
 * Download a file with the session cookie (and single-flight token refresh),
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

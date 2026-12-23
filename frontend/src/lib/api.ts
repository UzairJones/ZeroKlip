// Small fetch wrapper: same-origin cookie session + CSRF header on every change.

let csrfToken = "";
export function setCsrf(token: string) {
  csrfToken = token;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

type Listener = (error: ApiError) => void;
const authListeners = new Set<Listener>();
export function onAuthProblem(listener: Listener) {
  authListeners.add(listener);
  return () => {
    authListeners.delete(listener);
  };
}

async function request<T>(method: string, path: string, body?: unknown, raw?: Blob | ArrayBuffer): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken;
  let payload: BodyInit | undefined;
  if (raw !== undefined) {
    headers["Content-Type"] = "application/octet-stream";
    payload = raw;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const response = await fetch(`/api/v1${path}`, { method, headers, body: payload, credentials: "same-origin" });
  if (response.status === 204) return undefined as T;
  const isJson = response.headers.get("content-type")?.includes("application/json");
  const data = isJson ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = isJson ? data?.detail : data;
    const message = typeof detail === "string" ? detail : detail?.message || `Request failed (${response.status})`;
    const error = new ApiError(message, response.status, typeof detail === "object" ? detail?.code : undefined);
    if ((response.status === 401 && !path.startsWith("/auth/login")) || error.code) {
      authListeners.forEach((listener) => listener(error));
    }
    throw error;
  }
  return data as T;
}

export const api = {
  get: <T = any>(path: string) => request<T>("GET", path),
  post: <T = any>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T = any>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T = any>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  del: <T = any>(path: string) => request<T>("DELETE", path),
  upload: <T = any>(path: string, file: Blob) => request<T>("POST", path, undefined, file),
};

/** Query string from an object, skipping empty values. */
export function qs(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  });
  const text = search.toString();
  return text ? `?${text}` : "";
}

// Present only in the desktop app (backend/zeroklip/desktop.py).
declare global {
  interface Window { pywebview?: { api?: { open_file?: (path: string) => void } } }
}

/** Open a PDF (or other GET download) in a new tab; the session cookie goes along. The desktop app has no
 *  tabs, and a link would go to the default browser, which is not signed in: it opens its own window. */
export function openFile(path: string) {
  if (window.pywebview?.api?.open_file) {
    window.pywebview.api.open_file(`/api/v1${path}`);
    return;
  }
  window.open(`/api/v1${path}`, "_blank", "noopener");
}

export function downloadFile(path: string) {
  const link = document.createElement("a");
  link.href = `/api/v1${path}`;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

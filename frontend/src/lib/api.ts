import type { components } from "@/lib/api-types";
import { getAccessToken } from "@/lib/supabase";

export type Schemas = components["schemas"];

export type ApiError = Error & { status: number; detail: unknown };

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export function isApiError(error: unknown): error is ApiError {
  return error instanceof Error && "status" in error;
}

function detailMessage(detail: unknown, status: number): string {
  // FastAPI sends a string for HTTPException and a list for validation errors.
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    // Pydantic prefixes custom validator messages with "Value error, ".
    return detail
      .map((item) => String(item?.msg ?? item).replace(/^Value error, /, ""))
      .join("; ");
  }
  return `Request failed (${status})`;
}

export function apiUrl(path: string): string {
  return `${API_URL}${path}`;
}

export async function authHeaders(init?: HeadersInit): Promise<Headers> {
  const headers = new Headers(init);
  const token = await getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return headers;
}

export async function errorFrom(resp: Response): Promise<ApiError> {
  const body = await resp.json().catch(() => null);
  const detail = body?.detail ?? null;
  return Object.assign(new Error(detailMessage(detail, resp.status)), {
    status: resp.status,
    detail,
  });
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = await authHeaders(init.headers);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");

  const resp = await fetch(apiUrl(path), { ...init, headers });
  if (!resp.ok) throw await errorFrom(resp);
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

export function jsonBody(value: unknown): Pick<RequestInit, "body"> {
  return { body: JSON.stringify(value) };
}

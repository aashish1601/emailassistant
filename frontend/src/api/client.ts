import type {
  AskResponse,
  EmailsResponse,
  SearchResponse,
  SyncExcelResponse,
} from "../types";

const API_BASE = (import.meta.env.VITE_BACKEND_URL || "").replace(/\/$/, "");

async function requestJson<T>(
  path: string,
  apiKey: string,
  options: RequestInit = {},
): Promise<T> {
  const key = apiKey.trim();
  if (!key) {
    throw new Error("Enter APP_API_KEY in the top bar and click Connect.");
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": key,
      ...(options.headers || {}),
    },
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : `Request failed (${res.status})`,
    );
  }
  return data as T;
}

export function fetchEmails(apiKey: string): Promise<EmailsResponse> {
  return requestJson<EmailsResponse>("/emails", apiKey);
}

export function syncExcel(apiKey: string): Promise<SyncExcelResponse> {
  return requestJson<SyncExcelResponse>("/sync-excel", apiKey, {
    method: "POST",
  });
}

export function askEmails(
  apiKey: string,
  question: string,
  topK: number,
): Promise<AskResponse> {
  return requestJson<AskResponse>("/ask", apiKey, {
    method: "POST",
    body: JSON.stringify({ question, top_k: topK }),
  });
}

export function searchEmails(
  apiKey: string,
  query: string,
  topK: number,
): Promise<SearchResponse> {
  return requestJson<SearchResponse>("/search", apiKey, {
    method: "POST",
    body: JSON.stringify({ query, top_k: topK }),
  });
}

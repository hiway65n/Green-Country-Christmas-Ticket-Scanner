import type {
  AppSettings,
  HealthInfo,
  HeardEvent,
  ListenerStatus,
  LookupResponse,
  OcrScanResponse,
  StationInfo,
  TicketItem,
  WinnersResponse,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        message = body.detail;
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthInfo>("/api/health"),

  listTickets: (q = "", winnersOnly = false) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (winnersOnly) params.set("winners_only", "true");
    return request<{
      items: TicketItem[];
      count: number;
      tickets_count: number;
      winning_count: number;
      matched_count: number;
    }>(`/api/tickets?${params.toString()}`);
  },

  addTicket: (payload: {
    number: string;
    store?: string;
    note?: string;
    source?: string;
    pad_six_digits?: boolean;
  }) =>
    request<{ item: TicketItem; created: boolean }>("/api/tickets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  addTicketsBulk: (payload: {
    entries?: Array<{ number: string; store?: string; note?: string; source?: string }>;
    raw_text?: string;
    default_store?: string;
    default_note?: string;
    default_source?: string;
  }) =>
    request<{
      added: TicketItem[];
      added_count: number;
      duplicates: string[];
      duplicate_count: number;
      invalid: string[];
      invalid_count: number;
    }>("/api/tickets/bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  addTicketRange: (payload: {
    start_number: string;
    end_number: string;
    store?: string;
    note?: string;
  }) =>
    request<{
      added: TicketItem[];
      added_count: number;
      duplicates: string[];
      duplicate_count: number;
      invalid: string[];
      invalid_count: number;
    }>("/api/tickets/range", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  updateTicket: (id: number, payload: { number?: string; store?: string; note?: string }) =>
    request<{ item: TicketItem }>(`/api/tickets/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteTicket: (id: number) =>
    request<{ deleted: boolean; id: number }>(`/api/tickets/${id}`, {
      method: "DELETE",
    }),

  lookupTicket: (q: string) => {
    const params = new URLSearchParams({ q });
    return request<LookupResponse>(`/api/tickets/lookup?${params.toString()}`);
  },

  scanOcrImage: (file: File, fast = false) => {
    const form = new FormData();
    form.append("file", file);
    const qs = fast ? "?fast=true" : "";
    return request<OcrScanResponse>(`/api/ocr/scan${qs}`, {
      method: "POST",
      body: form,
    });
  },

  scanWebsite: (url?: string) =>
    request<WinnersResponse & { total_found: number; new_found: number; matched_owned: number }>(
      "/api/scraper/scan",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(url ? { url } : {}),
      }
    ),

  getWinners: () => request<WinnersResponse>("/api/scraper/winners"),

  getStations: () => request<{ stations: StationInfo[] }>("/api/stations"),

  getListenStatus: () => request<ListenerStatus>("/api/listen/status"),

  startLivestream: (station: string, custom_url = "") =>
    request<ListenerStatus>("/api/listen/livestream/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ station, custom_url }),
    }),

  stopLivestream: () =>
    request<ListenerStatus>("/api/listen/livestream/stop", {
      method: "POST",
    }),

  submitTranscript: (text: string, source = "microphone", station = "MIC") =>
    request<{ detected: HeardEvent[]; alerts: HeardEvent[] }>("/api/listen/transcript", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, source, station }),
    }),

  submitMicChunk: (blob: Blob, station = "MIC") => {
    const form = new FormData();
    form.append("file", blob, "mic_chunk.webm");
    return request<{ text: string; detected: HeardEvent[]; alerts: HeardEvent[] }>(
      `/api/listen/mic-chunk?station=${encodeURIComponent(station)}`,
      { method: "POST", body: form }
    );
  },

  simulateAnnouncement: (payload: { text?: string; number?: string }) =>
    request<{ detected: HeardEvent[]; alerts: HeardEvent[] }>("/api/listen/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getListenHistory: () => request<{ events: HeardEvent[] }>("/api/listen/history"),

  clearListenHistory: () =>
    request<{ deleted: number }>("/api/listen/history", { method: "DELETE" }),

  getSettings: () => request<AppSettings>("/api/settings"),

  updateSettings: (payload: Partial<AppSettings>) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};

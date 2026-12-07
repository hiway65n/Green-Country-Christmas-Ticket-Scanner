export type TabId = "tickets" | "scan" | "winners" | "listen";

export interface WinningRecord {
  id: number;
  digits: string;
  formatted: string;
  drawing_label: string;
  prize: string;
  sponsor: string;
  claim_deadline: string;
  raw_text: string;
  source_url: string;
  is_active_on_site: number;
  first_seen_at: string;
  last_seen_at: string;
  is_owned?: boolean;
  owned_ticket_id?: number | null;
  owned_store?: string | null;
  owned_note?: string | null;
}

export interface TicketItem {
  id: number;
  digits: string;
  formatted: string;
  store: string;
  note: string;
  source: string;
  created_at: string;
  wins: WinningRecord[];
  is_winner: boolean;
}

export interface LookupResponse {
  query: string;
  digits: string;
  formatted: string;
  exact_owned: TicketItem[];
  partial_owned: TicketItem[];
  close_owned: TicketItem[];
  winning_matches: WinningRecord[];
}

export interface OcrCandidate {
  digits: string;
  formatted: string;
  confidence: number;
  bbox: number[];
  crop_base64: string;
  raw_line: string;
  already_owned: boolean;
}

export interface OcrScanResponse {
  candidates: OcrCandidate[];
  count: number;
  processing_ms: number;
  skipped_reason?: string | null;
}

export interface ScrapeRun {
  id: number;
  url: string;
  status: string;
  total_found: number;
  new_found: number;
  matched_owned: number;
  error_message: string;
  checked_at: string;
}

export interface WinnersResponse {
  winners: WinningRecord[];
  matched_user_winners: WinningRecord[];
  last_run: ScrapeRun | null;
}

export interface StationInfo {
  id: string;
  name: string;
  subtitle: string;
  call: string;
  stream_url: string;
  player_url: string;
}

export interface ListenerStatus {
  active: boolean;
  station: string;
  stream_url: string;
  started_at: string;
  last_transcript: string;
  last_error: string;
  chunks_processed: number;
  whisper_available: boolean;
  whisper_model: string;
}

export interface HeardEvent {
  id: number;
  source: string;
  station: string;
  raw_transcript: string;
  detected_digits: string;
  detected_formatted: string;
  match_type: "exact" | "close" | "none";
  matched_ticket_id: number | null;
  heard_at: string;
  digits?: string;
  formatted?: string;
  matched_ticket?: TicketItem | null;
  alert?: boolean;
  studio_phone?: string;
  studio_address?: string;
}

export interface AppSettings {
  reference_url: string;
  auto_scrape_minutes: number;
  default_station: string;
  custom_stream_url: string;
  alert_sound: boolean;
  close_match_alerts: boolean;
}

export interface HealthInfo {
  status: string;
  ocr_available: boolean;
  whisper_available: boolean;
  whisper_model: string;
  livestream_active: boolean;
  cert_host_ip: string;
  http_port: number;
  https_port: number;
  studio_phone: string;
  studio_address: string;
  tickets_count: number;
  winning_count: number;
  matched_count: number;
}

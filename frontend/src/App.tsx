import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Radio, Ticket, Trees, Trophy } from "lucide-react";
import { api } from "./api";
import { ListenerTab } from "./components/ListenerTab";
import { QuickLookupBar } from "./components/QuickLookupBar";
import { ScannerTab } from "./components/ScannerTab";
import { TicketsTab } from "./components/TicketsTab";
import { WinnerAlertModal } from "./components/WinnerAlertModal";
import { WinnersTab } from "./components/WinnersTab";
import type {
  AppSettings,
  HealthInfo,
  HeardEvent,
  ListenerStatus,
  StationInfo,
  TabId,
  TicketItem,
  WinnersResponse,
} from "./types";
import { playWinnerChime } from "./utils/sound";

const DEFAULT_SETTINGS: AppSettings = {
  reference_url: "https://www.bartlesvilleradio.com/site/green_country_christmas.html",
  auto_scrape_minutes: 0,
  default_station: "KWON",
  custom_stream_url: "",
  alert_sound: true,
  close_match_alerts: true,
};

const DEFAULT_STATUS: ListenerStatus = {
  active: false,
  station: "",
  stream_url: "",
  started_at: "",
  last_transcript: "",
  last_error: "",
  chunks_processed: 0,
  whisper_available: false,
  whisper_model: "tiny.en",
};

export function App() {
  const [tab, setTab] = useState<TabId>("tickets");
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [tickets, setTickets] = useState<TicketItem[]>([]);
  const [winnersData, setWinnersData] = useState<WinnersResponse>({
    winners: [],
    matched_user_winners: [],
    last_run: null,
  });
  const [stations, setStations] = useState<StationInfo[]>([]);
  const [listenStatus, setListenStatus] = useState<ListenerStatus>(DEFAULT_STATUS);
  const [history, setHistory] = useState<HeardEvent[]>([]);
  const [liveTranscripts, setLiveTranscripts] = useState<
    Array<{ source: string; station: string; text: string; heard_at: string }>
  >([]);
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);
  const [activeAlert, setActiveAlert] = useState<HeardEvent | null>(null);

  const settingsRef = useRef(settings);
  settingsRef.current = settings;

  const refreshAll = useCallback(async () => {
    try {
      const [h, t, w, st, ls, hist, cfg] = await Promise.all([
        api.health(),
        api.listTickets(),
        api.getWinners(),
        api.getStations(),
        api.getListenStatus(),
        api.getListenHistory(),
        api.getSettings(),
      ]);
      setHealth(h);
      setTickets(t.items);
      setWinnersData(w);
      setStations(st.stations);
      setListenStatus(ls);
      setHistory(hist.events);
      setSettings(cfg);
    } catch {
      // ignore transient reload errors
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let closedByEffect = false;

    const connect = () => {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${window.location.host}/ws/live`);

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data as string) as { type: string; payload: unknown };
          if (msg.type === "status") {
            setListenStatus(msg.payload as ListenerStatus);
          } else if (msg.type === "transcript") {
            const p = msg.payload as {
              source: string;
              station: string;
              text: string;
              heard_at: string;
            };
            setLiveTranscripts((prev) => [p, ...prev].slice(0, 40));
          } else if (msg.type === "number_detected") {
            void api.getListenHistory().then((res) => setHistory(res.events));
          } else if (msg.type === "winner_alert") {
            const alertPayload = msg.payload as HeardEvent;
            setActiveAlert(alertPayload);
            if (settingsRef.current.alert_sound) {
              playWinnerChime(alertPayload.match_type === "exact");
            }
          }
        } catch {
          // ignore malformed WS frames
        }
      };

      ws.onclose = () => {
        if (!closedByEffect) {
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };
    };

    connect();

    return () => {
      closedByEffect = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (ws) ws.close();
    };
  }, []);

  const navItems: Array<{ id: TabId; label: string; icon: typeof Ticket; badge?: number }> = [
    { id: "tickets", label: "My Tickets", icon: Ticket, badge: tickets.length },
    { id: "scan", label: "Scan", icon: Camera },
    {
      id: "winners",
      label: "Winners",
      icon: Trophy,
      badge: winnersData.matched_user_winners.length || undefined,
    },
    { id: "listen", label: "Listen", icon: Radio },
  ];

  return (
    <div className="min-h-screen bg-[#071712] pb-24 text-emerald-50 sm:pb-10">
      {/* Top Sticky Header */}
      <header className="sticky top-0 z-30 border-b border-emerald-500/20 bg-[#071712]/90 backdrop-blur-md">
        <div className="mx-auto max-w-5xl px-4 py-3 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500 to-emerald-700 text-pine-950 shadow-lg">
                <Trees className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-base font-extrabold tracking-tight text-white sm:text-lg">
                  Green Country Christmas
                </h1>
                <p className="text-[11px] text-emerald-200/70">
                  Bartlesville Radio Ticket Tracker
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-bold">
              <span className="rounded-full border border-emerald-500/30 bg-[#0f241c] px-2.5 py-1 text-emerald-100">
                {tickets.length} Ticket{tickets.length === 1 ? "" : "s"}
              </span>
              <span className="rounded-full border border-emerald-500/30 bg-[#0f241c] px-2.5 py-1 text-emerald-200">
                {winnersData.winners.length} Posted
              </span>
              {winnersData.matched_user_winners.length > 0 && (
                <span className="rounded-full bg-amber-400 px-2.5 py-1 text-pine-950">
                  {winnersData.matched_user_winners.length} Won!
                </span>
              )}
              {listenStatus.active && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2.5 py-1 text-emerald-300 ring-1 ring-emerald-400/40">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
                  {listenStatus.station}
                </span>
              )}
            </div>
          </div>

          <QuickLookupBar />

          {/* Desktop Navigation */}
          <nav className="hidden gap-2 sm:flex">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-bold transition ${
                    active
                      ? "bg-emerald-500 text-pine-950 shadow-md"
                      : "border border-emerald-500/20 bg-[#0f241c] text-emerald-100 hover:border-emerald-400/50"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                  {item.badge !== undefined && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                        active ? "bg-pine-950/20 text-pine-950" : "bg-emerald-500/20 text-emerald-200"
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-5xl px-4 py-5">
        {tab === "tickets" && (
          <TicketsTab
            tickets={tickets}
            onRefresh={refreshAll}
            onOpenScanner={() => setTab("scan")}
          />
        )}
        {tab === "scan" && (
          <ScannerTab
            ocrAvailable={health?.ocr_available ?? true}
            httpsPort={health?.https_port ?? 8443}
            onTicketsAdded={refreshAll}
          />
        )}
        {tab === "winners" && (
          <WinnersTab
            winnersData={winnersData}
            settings={settings}
            studioPhone={health?.studio_phone ?? "918-336-1001"}
            studioAddress={
              health?.studio_address ?? "1200 SE Frank Phillips Blvd., Bartlesville, OK 74003"
            }
            onRefreshed={refreshAll}
          />
        )}
        {tab === "listen" && (
          <ListenerTab
            stations={stations}
            status={listenStatus}
            history={history}
            liveTranscripts={liveTranscripts}
            settings={settings}
            httpsPort={health?.https_port ?? 8443}
            onRefresh={refreshAll}
          />
        )}
      </main>

      {/* Mobile Bottom Tab Bar */}
      <nav className="fixed bottom-0 left-0 right-0 z-30 grid grid-cols-4 border-t border-emerald-500/25 bg-[#091c15]/95 backdrop-blur-md sm:hidden">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`relative flex flex-col items-center justify-center gap-1 py-2.5 text-[11px] font-bold ${
                active ? "text-emerald-400" : "text-emerald-200/60"
              }`}
            >
              <Icon className="h-5 w-5" />
              <span>{item.label}</span>
              {item.badge !== undefined && item.badge > 0 && (
                <span className="absolute right-4 top-1.5 rounded-full bg-amber-400 px-1.5 text-[9px] font-extrabold text-pine-950">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <WinnerAlertModal alert={activeAlert} onDismiss={() => setActiveAlert(null)} />
    </div>
  );
}

export default App;

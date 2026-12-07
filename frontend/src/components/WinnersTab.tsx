import { useMemo, useState } from "react";
import { ExternalLink, Globe, Loader2, Phone, RefreshCw, Trophy } from "lucide-react";
import { api } from "../api";
import type { AppSettings, WinnersResponse, WinningRecord } from "../types";
import { formatUtcTimestamp } from "../utils/ticketFormat";

interface WinnersTabProps {
  winnersData: WinnersResponse;
  settings: AppSettings;
  studioPhone: string;
  studioAddress: string;
  onRefreshed: () => Promise<void>;
}

export function WinnersTab({
  winnersData,
  settings,
  studioPhone,
  studioAddress,
  onRefreshed,
}: WinnersTabProps) {
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [urlInput, setUrlInput] = useState(settings.reference_url);

  async function handleScanSite() {
    setScanning(true);
    setError(null);
    setScanResult(null);
    try {
      if (urlInput.trim() && urlInput.trim() !== settings.reference_url) {
        await api.updateSettings({ reference_url: urlInput.trim() });
      }
      const res = await api.scanWebsite(urlInput.trim() || undefined);
      setScanResult(
        `Scanned ${res.total_found} winning numbers (${res.new_found} new) — ${res.matched_owned} matched your tickets.`
      );
      await onRefreshed();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setScanning(false);
    }
  }

  async function handleIntervalChange(minutes: number) {
    try {
      await api.updateSettings({ auto_scrape_minutes: minutes });
      await onRefreshed();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const grouped = useMemo(() => {
    const q = filter.trim().toLowerCase();
    const qDigits = q.replace(/\D/g, "");
    const groups = new Map<string, WinningRecord[]>();

    for (const w of winnersData.winners) {
      if (q) {
        const hit =
          (qDigits && w.digits.includes(qDigits)) ||
          w.formatted.toLowerCase().includes(q) ||
          w.prize.toLowerCase().includes(q) ||
          w.sponsor.toLowerCase().includes(q) ||
          w.drawing_label.toLowerCase().includes(q);
        if (!hit) continue;
      }
      const label = w.drawing_label || "Daily Prize Drawing";
      const arr = groups.get(label) || [];
      arr.push(w);
      groups.set(label, arr);
    }
    return Array.from(groups.entries());
  }, [winnersData.winners, filter]);

  return (
    <div className="space-y-4">
      {/* Control Card */}
      <div className="rounded-2xl border border-emerald-500/25 bg-[#0f241c] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-white">
              <Globe className="h-4 w-4 text-emerald-400" />
              Bartlesville Radio Reference Check
            </h2>
            <p className="text-xs text-emerald-200/70">
              Last checked: {formatUtcTimestamp(winnersData.last_run?.checked_at)}
              {winnersData.last_run?.status === "error" && (
                <span className="ml-2 text-rose-300">({winnersData.last_run.error_message})</span>
              )}
            </p>
          </div>

          <button
            type="button"
            disabled={scanning}
            onClick={handleScanSite}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-bold text-pine-950 shadow-md hover:bg-emerald-400 disabled:opacity-60"
          >
            {scanning ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <RefreshCw className="h-4 w-4" />
            )}
            Scan Bartlesville Radio Now
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-[11px] font-medium text-emerald-200/70">
              Reference Page URL
            </label>
            <div className="flex items-center gap-2">
              <input
                type="url"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                className="w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-xs text-emerald-100 focus:border-emerald-400 focus:outline-none"
              />
              <a
                href={urlInput}
                target="_blank"
                rel="noreferrer"
                className="rounded-xl border border-emerald-500/30 p-2 text-emerald-200 hover:bg-emerald-500/10"
                title="Open original page"
              >
                <ExternalLink className="h-4 w-4" />
              </a>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-medium text-emerald-200/70">
              Background Auto-Check
            </label>
            <select
              value={settings.auto_scrape_minutes}
              onChange={(e) => void handleIntervalChange(Number(e.target.value))}
              className="w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-xs text-emerald-100 focus:border-emerald-400 focus:outline-none"
            >
              <option value={0}>On-demand only</option>
              <option value={5}>Every 5 minutes</option>
              <option value={15}>Every 15 minutes</option>
              <option value={60}>Every 60 minutes</option>
            </select>
          </div>
        </div>

        {scanResult && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs text-emerald-100">
            {scanResult}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs text-rose-100">
            {error}
          </div>
        )}
      </div>

      {/* Matched User Winners Hero */}
      {winnersData.matched_user_winners.length > 0 && (
        <div className="rounded-2xl border-2 border-amber-400 bg-gradient-to-br from-amber-500/20 to-[#112619] p-4 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-base font-extrabold text-amber-300">
              <Trophy className="h-5 w-5" />
              You Have {winnersData.matched_user_winners.length} Winning Ticket(s)!
            </h3>
            <a
              href={`tel:${studioPhone.replace(/\D/g, "")}`}
              className="inline-flex items-center gap-1.5 rounded-xl bg-amber-400 px-3 py-1.5 text-xs font-extrabold text-pine-950 hover:bg-amber-300"
            >
              <Phone className="h-3.5 w-3.5" /> {studioPhone}
            </a>
          </div>
          <p className="mt-1 text-xs text-amber-100/80">
            Claim in person at {studioAddress} within 3 business days before new numbers are drawn.
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {winnersData.matched_user_winners.map((w) => (
              <div
                key={w.id}
                className="rounded-xl border border-amber-300/40 bg-black/30 p-3 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="ticket-font text-lg font-extrabold text-amber-300">
                    {w.formatted}
                  </span>
                  <span className="text-[11px] text-amber-200/80">
                    {w.owned_store || w.owned_note || "Your ticket"}
                  </span>
                </div>
                <p className="mt-1 font-semibold text-white">
                  {w.prize} {w.sponsor ? `from ${w.sponsor}` : ""}
                </p>
                <p className="mt-0.5 text-[11px] text-amber-100/75">{w.drawing_label}</p>
                {w.claim_deadline && (
                  <p className="mt-1 text-[11px] text-amber-200/90">{w.claim_deadline}</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Search Posted Numbers */}
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Search posted winning numbers, prizes, or sponsors..."
          className="w-full rounded-xl border border-emerald-500/25 bg-[#0f241c] px-3.5 py-2 text-sm text-white placeholder-emerald-200/40 focus:border-emerald-400 focus:outline-none"
        />
      </div>

      {/* Grouped Winners */}
      {grouped.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-emerald-500/25 bg-[#0c2119]/60 p-8 text-center text-sm text-emerald-200/75">
          No winning numbers cached yet. Click "Scan Bartlesville Radio Now" above to fetch the latest numbers.
        </div>
      ) : (
        <div className="space-y-4">
          {grouped.map(([label, items]) => (
            <div
              key={label}
              className="rounded-2xl border border-emerald-500/20 bg-[#0f241c] p-4 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-emerald-500/15 pb-2">
                <h3 className="text-sm font-bold text-emerald-200">{label}</h3>
                <span className="text-[11px] text-emerald-200/60">{items.length} numbers</span>
              </div>

              <div className="space-y-1.5">
                {items.map((w) => (
                  <div
                    key={w.id}
                    className={`flex flex-col justify-between gap-1 rounded-xl border px-3 py-2 sm:flex-row sm:items-center ${
                      w.is_owned
                        ? "border-amber-400/70 bg-amber-500/15"
                        : "border-emerald-500/15 bg-[#081913]"
                    }`}
                  >
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`ticket-font text-sm font-bold ${
                          w.is_owned ? "text-amber-300" : "text-emerald-100"
                        }`}
                      >
                        {w.formatted}
                      </span>
                      {w.is_owned && (
                        <span className="rounded-full bg-amber-400 px-2 py-0.5 text-[10px] font-extrabold text-pine-950">
                          YOU OWN THIS
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-emerald-100/90 sm:text-right">
                      <span>{w.prize || w.raw_text}</span>
                      {w.sponsor && (
                        <span className="text-emerald-300/80"> — {w.sponsor}</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {items[0]?.claim_deadline && (
                <p className="pt-1 text-[11px] text-emerald-200/60">
                  {items[0].claim_deadline}
                </p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

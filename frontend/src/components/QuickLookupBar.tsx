import { useEffect, useState } from "react";
import { Search, Sparkles, Trophy, X } from "lucide-react";
import { api } from "../api";
import type { LookupResponse } from "../types";

export function QuickLookupBar() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<LookupResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResult(null);
      return;
    }
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const res = await api.lookupTicket(trimmed);
        setResult(res);
      } catch {
        setResult(null);
      } finally {
        setLoading(false);
      }
    }, 180);

    return () => window.clearTimeout(timer);
  }, [query]);

  return (
    <div className="relative">
      <div className="relative flex items-center">
        <Search className="pointer-events-none absolute left-3.5 h-4 w-4 text-emerald-400/80" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Quick lookup: type digits (e.g. 0-32-80-46 or 8046) or store..."
          className="w-full rounded-xl border border-emerald-500/30 bg-[#0b1f18] py-2.5 pl-10 pr-10 text-sm text-emerald-50 placeholder-emerald-200/40 focus:border-emerald-400 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
        />
        {query && (
          <button
            type="button"
            onClick={() => {
              setQuery("");
              setResult(null);
            }}
            className="absolute right-3 rounded-md p-1 text-emerald-300/70 hover:bg-emerald-500/10 hover:text-emerald-100"
            aria-label="Clear lookup"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {result && query.trim() && (
        <div className="absolute left-0 right-0 top-full z-40 mt-2 max-h-96 overflow-y-auto rounded-2xl border border-emerald-500/35 bg-[#0c2119]/95 p-3 shadow-2xl backdrop-blur-md">
          {loading ? (
            <p className="text-xs text-emerald-200/70">Searching tickets and winning numbers...</p>
          ) : (
            <div className="space-y-3 text-xs">
              {result.exact_owned.length > 0 && (
                <div>
                  <div className="mb-1 flex items-center gap-1.5 font-semibold text-emerald-300">
                    <Sparkles className="h-3.5 w-3.5" /> Exact Match in Your Tickets
                  </div>
                  {result.exact_owned.map((t) => (
                    <div
                      key={t.id}
                      className={`flex items-center justify-between rounded-lg border px-3 py-2 ${
                        t.is_winner
                          ? "border-amber-400/60 bg-amber-500/15 text-amber-100"
                          : "border-emerald-500/30 bg-emerald-950/60"
                      }`}
                    >
                      <div>
                        <span className="ticket-font text-sm font-bold">{t.formatted}</span>
                        {(t.store || t.note) && (
                          <span className="ml-2 text-emerald-200/80">
                            {[t.store, t.note].filter(Boolean).join(" — ")}
                          </span>
                        )}
                      </div>
                      {t.is_winner ? (
                        <span className="rounded-full bg-amber-400 px-2 py-0.5 text-[11px] font-bold text-pine-950">
                          WINNER
                        </span>
                      ) : (
                        <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] text-emerald-200">
                          In Your List
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {result.winning_matches.length > 0 && (
                <div>
                  <div className="mb-1 flex items-center gap-1.5 font-semibold text-amber-300">
                    <Trophy className="h-3.5 w-3.5" /> Winning Numbers on Bartlesville Radio
                  </div>
                  <div className="space-y-1.5">
                    {result.winning_matches.map((w) => (
                      <div
                        key={w.id}
                        className="rounded-lg border border-amber-400/40 bg-amber-500/10 px-3 py-2"
                      >
                        <div className="flex items-center justify-between">
                          <span className="ticket-font text-sm font-bold text-amber-200">
                            {w.formatted}
                          </span>
                          <span className="text-[11px] text-amber-200/80">{w.drawing_label}</span>
                        </div>
                        <p className="mt-0.5 text-emerald-100">
                          {w.prize} {w.sponsor ? `from ${w.sponsor}` : ""}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {result.partial_owned.length > 0 && (
                <div>
                  <div className="mb-1 font-semibold text-emerald-300">
                    Matching Your Tickets ({result.partial_owned.length})
                  </div>
                  <div className="space-y-1">
                    {result.partial_owned.slice(0, 8).map((t) => (
                      <div
                        key={t.id}
                        className="flex items-center justify-between rounded-lg border border-emerald-500/20 bg-[#081913] px-3 py-1.5"
                      >
                        <span className="ticket-font font-semibold text-emerald-100">
                          {t.formatted}
                        </span>
                        <span className="truncate pl-3 text-emerald-200/70">
                          {[t.store, t.note].filter(Boolean).join(" • ") || "Saved"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {result.close_owned.length > 0 && (
                <div>
                  <div className="mb-1 font-semibold text-teal-300">
                    Close Matches (6/7 digits)
                  </div>
                  <div className="space-y-1">
                    {result.close_owned.map((t) => (
                      <div
                        key={t.id}
                        className="flex items-center justify-between rounded-lg border border-teal-500/25 bg-teal-950/30 px-3 py-1.5"
                      >
                        <span className="ticket-font font-semibold">{t.formatted}</span>
                        <span className="text-teal-200/80">{t.store || t.note || "1 digit off"}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {result.exact_owned.length === 0 &&
                result.partial_owned.length === 0 &&
                result.close_owned.length === 0 &&
                result.winning_matches.length === 0 && (
                  <p className="py-2 text-center text-emerald-200/60">
                    No matching tickets in your list or scraped winners for "{result.query}".
                  </p>
                )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

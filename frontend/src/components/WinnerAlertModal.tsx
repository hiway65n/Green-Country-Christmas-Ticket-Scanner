import { Phone, Sparkles, X } from "lucide-react";
import type { HeardEvent } from "../types";

interface WinnerAlertModalProps {
  alert: HeardEvent | null;
  onDismiss: () => void;
}

export function WinnerAlertModal({ alert, onDismiss }: WinnerAlertModalProps) {
  if (!alert) return null;

  const isExact = alert.match_type === "exact";
  const matched = alert.matched_ticket;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div
        className={`w-full max-w-md rounded-3xl border-2 p-6 shadow-2xl ${
          isExact
            ? "border-amber-400 bg-gradient-to-b from-[#1a2e16] to-[#0b1c14]"
            : "border-teal-400 bg-[#0d241c]"
        }`}
      >
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-2.5">
            <div
              className={`rounded-2xl p-2.5 ${
                isExact ? "bg-amber-400 text-pine-950" : "bg-teal-400 text-pine-950"
              }`}
            >
              <Sparkles className="h-6 w-6" />
            </div>
            <div>
              <p className="text-xs font-bold uppercase tracking-wider text-amber-300">
                {isExact ? "Exact Ticket Match Heard!" : "Close Ticket Match (6/7 Digits)"}
              </p>
              <h2 className="text-lg font-bold text-white">
                {alert.station || alert.source}
              </h2>
            </div>
          </div>
          <button
            type="button"
            onClick={onDismiss}
            className="rounded-lg p-1.5 text-emerald-200/70 hover:bg-white/10 hover:text-white"
            aria-label="Close alert"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 rounded-2xl border border-white/10 bg-black/30 p-4 text-center">
          <p className="text-xs uppercase tracking-wider text-emerald-200/70">Heard Number</p>
          <p className="ticket-font mt-1 text-3xl font-extrabold text-amber-300">
            {alert.detected_formatted || alert.formatted}
          </p>
          {matched && (
            <div className="mt-3 border-t border-white/10 pt-3 text-sm">
              <p className="text-emerald-100">
                Your Ticket: <span className="ticket-font font-bold">{matched.formatted}</span>
              </p>
              {(matched.store || matched.note) && (
                <p className="mt-0.5 text-xs text-emerald-200/80">
                  {[matched.store, matched.note].filter(Boolean).join(" — ")}
                </p>
              )}
            </div>
          )}
        </div>

        {alert.raw_transcript && (
          <p className="mt-3 rounded-xl bg-black/25 px-3 py-2 text-xs italic text-emerald-100/80">
            "{alert.raw_transcript}"
          </p>
        )}

        <div className="mt-5 flex flex-col gap-2.5 sm:flex-row">
          <a
            href="tel:9183361001"
            className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-amber-400 px-4 py-3 text-sm font-bold text-pine-950 shadow-lg hover:bg-amber-300"
          >
            <Phone className="h-4 w-4" />
            Call Studio: 918-336-1001
          </a>
          <button
            type="button"
            onClick={onDismiss}
            className="rounded-xl border border-emerald-500/40 px-4 py-3 text-sm font-semibold text-emerald-100 hover:bg-emerald-500/10"
          >
            Dismiss
          </button>
        </div>
      </div>
    </div>
  );
}

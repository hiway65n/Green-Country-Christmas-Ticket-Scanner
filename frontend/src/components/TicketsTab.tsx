import { useState } from "react";
import {
  Camera,
  Check,
  Download,
  Edit3,
  Layers,
  ListPlus,
  Plus,
  Trash2,
  Trophy,
  X,
} from "lucide-react";
import { api } from "../api";
import type { TicketItem } from "../types";
import { formatTicketInput, formatUtcTimestamp } from "../utils/ticketFormat";

interface TicketsTabProps {
  tickets: TicketItem[];
  onRefresh: () => Promise<void>;
  onOpenScanner: () => void;
}

type AddMode = "none" | "single" | "range" | "bulk";

export function TicketsTab({ tickets, onRefresh, onOpenScanner }: TicketsTabProps) {
  const [search, setSearch] = useState("");
  const [winnersOnly, setWinnersOnly] = useState(false);
  const [addMode, setAddMode] = useState<AddMode>("none");
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Single add state
  const [singleNumber, setSingleNumber] = useState("");
  const [singleStore, setSingleStore] = useState("");
  const [singleNote, setSingleNote] = useState("");

  // Range add state
  const [rangeStart, setRangeStart] = useState("");
  const [rangeEnd, setRangeEnd] = useState("");
  const [rangeStore, setRangeStore] = useState("");
  const [rangeNote, setRangeNote] = useState("");

  // Bulk paste state
  const [bulkText, setBulkText] = useState("");
  const [bulkStore, setBulkStore] = useState("");
  const [bulkNote, setBulkNote] = useState("");

  // Edit state
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editNumber, setEditNumber] = useState("");
  const [editStore, setEditStore] = useState("");
  const [editNote, setEditNote] = useState("");

  const filtered = tickets.filter((t) => {
    if (winnersOnly && !t.is_winner) return false;
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    const qDigits = q.replace(/\D/g, "");
    if (qDigits && t.digits.includes(qDigits)) return true;
    return (
      t.formatted.toLowerCase().includes(q) ||
      t.store.toLowerCase().includes(q) ||
      t.note.toLowerCase().includes(q)
    );
  });

  async function handleAddSingle(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setBanner(null);
    try {
      const res = await api.addTicket({
        number: singleNumber,
        store: singleStore,
        note: singleNote,
        source: "manual",
      });
      setBanner({
        kind: "ok",
        text: res.created
          ? `Added ticket ${res.item.formatted}.`
          : `Ticket ${res.item.formatted} is already in your list.`,
      });
      setSingleNumber("");
      setSingleNote("");
      await onRefresh();
    } catch (err) {
      setBanner({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function handleAddRange(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setBanner(null);
    try {
      const res = await api.addTicketRange({
        start_number: rangeStart,
        end_number: rangeEnd,
        store: rangeStore,
        note: rangeNote,
      });
      setBanner({
        kind: "ok",
        text: `Added ${res.added_count} ticket(s) (${res.duplicate_count} already saved).`,
      });
      setRangeStart("");
      setRangeEnd("");
      await onRefresh();
    } catch (err) {
      setBanner({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function handleAddBulk(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setBanner(null);
    try {
      const res = await api.addTicketsBulk({
        raw_text: bulkText,
        default_store: bulkStore,
        default_note: bulkNote,
      });
      setBanner({
        kind: "ok",
        text: `Added ${res.added_count}, skipped ${res.duplicate_count} duplicate(s), ${res.invalid_count} invalid.`,
      });
      setBulkText("");
      await onRefresh();
    } catch (err) {
      setBanner({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(id: number) {
    setBusy(true);
    setBanner(null);
    try {
      await api.updateTicket(id, {
        number: editNumber,
        store: editStore,
        note: editNote,
      });
      setEditingId(null);
      await onRefresh();
    } catch (err) {
      setBanner({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function removeTicket(t: TicketItem) {
    setBusy(true);
    setBanner(null);
    try {
      await api.deleteTicket(t.id);
      setBanner({ kind: "ok", text: `Removed ticket ${t.formatted}.` });
      await onRefresh();
    } catch (err) {
      setBanner({ kind: "err", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Quick Action Bar */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={onOpenScanner}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-3.5 py-2.5 text-sm font-bold text-pine-950 shadow-md hover:bg-emerald-400"
        >
          <Camera className="h-4 w-4" />
          Scan Tickets
        </button>

        <button
          type="button"
          onClick={() => setAddMode(addMode === "single" ? "none" : "single")}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-semibold transition ${
            addMode === "single"
              ? "border-emerald-400 bg-emerald-500/20 text-emerald-100"
              : "border-emerald-500/30 bg-[#0f241c] text-emerald-100 hover:border-emerald-400/60"
          }`}
        >
          <Plus className="h-4 w-4" />
          Add Ticket
        </button>

        <button
          type="button"
          onClick={() => setAddMode(addMode === "range" ? "none" : "range")}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-semibold transition ${
            addMode === "range"
              ? "border-emerald-400 bg-emerald-500/20 text-emerald-100"
              : "border-emerald-500/30 bg-[#0f241c] text-emerald-100 hover:border-emerald-400/60"
          }`}
        >
          <Layers className="h-4 w-4" />
          Add Range
        </button>

        <button
          type="button"
          onClick={() => setAddMode(addMode === "bulk" ? "none" : "bulk")}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-semibold transition ${
            addMode === "bulk"
              ? "border-emerald-400 bg-emerald-500/20 text-emerald-100"
              : "border-emerald-500/30 bg-[#0f241c] text-emerald-100 hover:border-emerald-400/60"
          }`}
        >
          <ListPlus className="h-4 w-4" />
          Bulk Paste
        </button>

        <a
          href="/api/tickets/export.csv"
          className="ml-auto inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/30 bg-[#0f241c] px-3 py-2 text-xs font-semibold text-emerald-200 hover:border-emerald-400/60"
        >
          <Download className="h-3.5 w-3.5" />
          CSV
        </a>
      </div>

      {banner && (
        <div
          className={`flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-sm ${
            banner.kind === "ok"
              ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-100"
              : "border-rose-500/40 bg-rose-500/15 text-rose-100"
          }`}
        >
          <span>{banner.text}</span>
          <button type="button" onClick={() => setBanner(null)}>
            <X className="h-4 w-4 opacity-70" />
          </button>
        </div>
      )}

      {/* Single Ticket Form */}
      {addMode === "single" && (
        <form
          onSubmit={handleAddSingle}
          className="grid gap-3 rounded-2xl border border-emerald-500/30 bg-[#0f241c] p-4 sm:grid-cols-4"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-emerald-200/80">
              Ticket Number (7 digits)
            </label>
            <input
              type="text"
              required
              value={singleNumber}
              onChange={(e) => setSingleNumber(formatTicketInput(e.target.value))}
              placeholder="0-32-80-46"
              className="ticket-font w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm font-bold text-white focus:border-emerald-400 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-emerald-200/80">
              Store (optional)
            </label>
            <input
              type="text"
              value={singleStore}
              onChange={(e) => setSingleStore(e.target.value)}
              placeholder="e.g. Hideaway Pizza"
              className="w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-emerald-200/80">
              Note (optional)
            </label>
            <input
              type="text"
              value={singleNote}
              onChange={(e) => setSingleNote(e.target.value)}
              placeholder="e.g. Blue envelope"
              className="w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-xl bg-emerald-500 px-4 py-2 text-sm font-bold text-pine-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              Save Ticket
            </button>
          </div>
        </form>
      )}

      {/* Range Form */}
      {addMode === "range" && (
        <form
          onSubmit={handleAddRange}
          className="space-y-3 rounded-2xl border border-emerald-500/30 bg-[#0f241c] p-4"
        >
          <p className="text-xs text-emerald-200/80">
            Got a sequential strip of tickets from one store? Enter the first and last number (up to 500 at once).
          </p>
          <div className="grid gap-3 sm:grid-cols-4">
            <input
              type="text"
              required
              value={rangeStart}
              onChange={(e) => setRangeStart(formatTicketInput(e.target.value))}
              placeholder="Start: 0-32-80-40"
              className="ticket-font rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm font-bold text-white focus:border-emerald-400 focus:outline-none"
            />
            <input
              type="text"
              required
              value={rangeEnd}
              onChange={(e) => setRangeEnd(formatTicketInput(e.target.value))}
              placeholder="End: 0-32-80-55"
              className="ticket-font rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm font-bold text-white focus:border-emerald-400 focus:outline-none"
            />
            <input
              type="text"
              value={rangeStore}
              onChange={(e) => setRangeStore(e.target.value)}
              placeholder="Store (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
            <input
              type="text"
              value={rangeNote}
              onChange={(e) => setRangeNote(e.target.value)}
              placeholder="Note (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-bold text-pine-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            Add Ticket Range
          </button>
        </form>
      )}

      {/* Bulk Paste Form */}
      {addMode === "bulk" && (
        <form
          onSubmit={handleAddBulk}
          className="space-y-3 rounded-2xl border border-emerald-500/30 bg-[#0f241c] p-4"
        >
          <textarea
            rows={4}
            required
            value={bulkText}
            onChange={(e) => setBulkText(e.target.value)}
            placeholder={"Paste one ticket per line or comma-separated:\n0-32-80-46\n0-64-20-01\n0113367"}
            className="ticket-font w-full rounded-xl border border-emerald-500/30 bg-[#081913] p-3 text-sm text-white focus:border-emerald-400 focus:outline-none"
          />
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              value={bulkStore}
              onChange={(e) => setBulkStore(e.target.value)}
              placeholder="Default Store (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
            <input
              type="text"
              value={bulkNote}
              onChange={(e) => setBulkNote(e.target.value)}
              placeholder="Default Note (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-bold text-pine-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              Import All
            </button>
          </div>
        </form>
      )}

      {/* Filter Row */}
      <div className="flex flex-wrap items-center gap-2.5">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter your list by number, store, or note..."
          className="min-w-[220px] flex-1 rounded-xl border border-emerald-500/25 bg-[#0f241c] px-3.5 py-2 text-sm text-white placeholder-emerald-200/40 focus:border-emerald-400 focus:outline-none"
        />
        <button
          type="button"
          onClick={() => setWinnersOnly(!winnersOnly)}
          className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-bold transition ${
            winnersOnly
              ? "border-amber-400 bg-amber-400/20 text-amber-200"
              : "border-emerald-500/25 bg-[#0f241c] text-emerald-200/80 hover:border-amber-400/50"
          }`}
        >
          <Trophy className="h-3.5 w-3.5" />
          Winners Only
        </button>
      </div>

      {/* Ticket List */}
      {filtered.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-emerald-500/25 bg-[#0c2119]/60 p-8 text-center">
          <p className="text-sm font-medium text-emerald-100">
            {tickets.length === 0
              ? "You haven't added any Green Country Christmas tickets yet."
              : "No tickets match your current filter."}
          </p>
          {tickets.length === 0 && (
            <p className="mt-1 text-xs text-emerald-200/60">
              Tap "Scan Tickets" to take a photo of your tickets or add a number/range above.
            </p>
          )}
        </div>
      ) : (
        <div className="grid gap-2.5 sm:grid-cols-2">
          {filtered.map((t) => {
            const isEditing = editingId === t.id;
            return (
              <div
                key={t.id}
                className={`rounded-2xl border p-3.5 transition ${
                  t.is_winner
                    ? "border-amber-400/70 bg-gradient-to-br from-amber-500/15 to-[#12261b]"
                    : "border-emerald-500/20 bg-[#0f241c]"
                }`}
              >
                {isEditing ? (
                  <div className="space-y-2">
                    <input
                      type="text"
                      value={editNumber}
                      onChange={(e) => setEditNumber(formatTicketInput(e.target.value))}
                      className="ticket-font w-full rounded-lg border border-emerald-400/40 bg-[#081913] px-2.5 py-1.5 text-sm font-bold text-white"
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="text"
                        value={editStore}
                        onChange={(e) => setEditStore(e.target.value)}
                        placeholder="Store"
                        className="rounded-lg border border-emerald-500/30 bg-[#081913] px-2.5 py-1.5 text-xs text-white"
                      />
                      <input
                        type="text"
                        value={editNote}
                        onChange={(e) => setEditNote(e.target.value)}
                        placeholder="Note"
                        className="rounded-lg border border-emerald-500/30 bg-[#081913] px-2.5 py-1.5 text-xs text-white"
                      />
                    </div>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg border border-emerald-500/30 px-2.5 py-1 text-xs text-emerald-200"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        onClick={() => saveEdit(t.id)}
                        disabled={busy}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500 px-2.5 py-1 text-xs font-bold text-pine-950"
                      >
                        <Check className="h-3.5 w-3.5" /> Save
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="ticket-font text-lg font-extrabold text-white">
                          {t.formatted}
                        </span>
                        {t.is_winner && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-400 px-2 py-0.5 text-[11px] font-extrabold text-pine-950">
                            <Trophy className="h-3 w-3" /> WINNER
                          </span>
                        )}
                      </div>
                      {(t.store || t.note) && (
                        <p className="mt-0.5 text-xs text-emerald-200/85">
                          {[t.store, t.note].filter(Boolean).join(" • ")}
                        </p>
                      )}
                      {t.wins.map((w) => (
                        <div
                          key={w.id}
                          className="mt-2 rounded-lg border border-amber-400/40 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-100"
                        >
                          <p className="font-semibold">
                            {w.prize} {w.sponsor ? `from ${w.sponsor}` : ""}
                          </p>
                          <p className="text-[11px] text-amber-200/80">{w.drawing_label}</p>
                        </div>
                      ))}
                      <p className="mt-1.5 text-[11px] text-emerald-200/45">
                        Added {formatUtcTimestamp(t.created_at)} via {t.source}
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(t.id);
                          setEditNumber(t.formatted);
                          setEditStore(t.store);
                          setEditNote(t.note);
                        }}
                        className="rounded-lg p-1.5 text-emerald-200/60 hover:bg-emerald-500/15 hover:text-emerald-100"
                        aria-label="Edit ticket"
                      >
                        <Edit3 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => removeTicket(t)}
                        className="rounded-lg p-1.5 text-emerald-200/60 hover:bg-rose-500/15 hover:text-rose-300"
                        aria-label="Delete ticket"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

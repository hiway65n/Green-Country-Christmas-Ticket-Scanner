import { useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  Flashlight,
  ImagePlus,
  Loader2,
  Pause,
  Play,
  ShieldAlert,
  Sparkles,
  Video,
  VideoOff,
} from "lucide-react";
import { api } from "../api";
import type { OcrCandidate } from "../types";
import { playScanBeep } from "../utils/sound";
import { formatTicketInput } from "../utils/ticketFormat";

interface ScannerTabProps {
  ocrAvailable: boolean;
  httpsPort: number;
  onTicketsAdded: () => Promise<void>;
}

interface ReviewItem extends OcrCandidate {
  idKey: string;
  selected: boolean;
  editedValue: string;
}

export function ScannerTab({ ocrAvailable, httpsPort, onTicketsAdded }: ScannerTabProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const continuousRef = useRef(false);
  const autoSaveRef = useRef(false);
  const storeRef = useRef("");
  const noteRef = useRef("");
  const recentDigitsRef = useRef<string[]>([]);
  const cooldownMapRef = useRef<Map<string, number>>(new Map());
  const queuedDigitsRef = useRef<Set<string>>(new Set());

  const [cameraActive, setCameraActive] = useState(false);
  const [continuous, setContinuous] = useState(false);
  const [autoSave, setAutoSave] = useState(false);
  const [liveHud, setLiveHud] = useState<string>("");
  const [flashLock, setFlashLock] = useState(false);

  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const [candidates, setCandidates] = useState<ReviewItem[]>([]);
  const [store, setStore] = useState("");
  const [note, setNote] = useState("");

  autoSaveRef.current = autoSave;
  storeRef.current = store;
  noteRef.current = note;
  queuedDigitsRef.current = new Set(candidates.map((c) => c.digits));

  const isSecure = window.isSecureContext;
  const httpsUrl = `https://${window.location.hostname}:${httpsPort}`;

  useEffect(() => {
    return () => {
      stopCamera();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function stopContinuous() {
    continuousRef.current = false;
    setContinuous(false);
    setLiveHud("");
    recentDigitsRef.current = [];
  }

  function stopCamera() {
    stopContinuous();
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
    setTorchOn(false);
    setTorchSupported(false);
  }

  async function startCamera() {
    setError(null);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setError("Live camera API is unavailable here. Use 'Take Photo / Upload Image' below or open HTTPS.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      const track = stream.getVideoTracks()[0];
      const caps = track?.getCapabilities?.() as MediaTrackCapabilities & { torch?: boolean };
      setTorchSupported(Boolean(caps?.torch));
      setCameraActive(true);
    } catch (err) {
      setError(
        `Could not start live camera (${(err as Error).message}). Use 'Take Photo / Upload Image' below.`
      );
    }
  }

  async function toggleTorch() {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track) return;
    const next = !torchOn;
    try {
      await track.applyConstraints({
        advanced: [{ torch: next } as MediaTrackConstraintSet],
      });
      setTorchOn(next);
    } catch {
      // ignore if unsupported by device
    }
  }

  async function captureFrameFile(croppedForLive: boolean): Promise<File | null> {
    const video = videoRef.current;
    if (!video || !video.videoWidth || !video.videoHeight) return null;

    const vw = video.videoWidth;
    const vh = video.videoHeight;

    // Crop around the viewfinder guide box in live/continuous mode to cut upload & OCR latency
    const sx = croppedForLive ? Math.round(vw * 0.04) : 0;
    const sy = croppedForLive ? Math.round(vh * 0.19) : 0;
    const sw = croppedForLive ? Math.round(vw * 0.92) : vw;
    const sh = croppedForLive ? Math.round(vh * 0.62) : vh;

    const maxOutW = croppedForLive ? 1000 : 1600;
    const scale = sw > maxOutW ? maxOutW / sw : 1;
    const dw = Math.max(1, Math.round(sw * scale));
    const dh = Math.max(1, Math.round(sh * scale));

    const canvas = document.createElement("canvas");
    canvas.width = dw;
    canvas.height = dh;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(video, sx, sy, sw, sh, 0, 0, dw, dh);

    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", croppedForLive ? 0.82 : 0.92)
    );
    if (!blob) return null;
    return new File([blob], `ticket-scan-${Date.now()}.jpg`, { type: "image/jpeg" });
  }

  function appendCandidate(cand: OcrCandidate) {
    setCandidates((prev) => {
      if (prev.some((p) => p.digits === cand.digits)) return prev;
      return [
        {
          ...cand,
          idKey: `${cand.digits}-${Math.random().toString(36).slice(2, 7)}`,
          selected: !cand.already_owned,
          editedValue: cand.formatted,
        },
        ...prev,
      ];
    });
  }

  async function runContinuousLoop() {
    while (continuousRef.current && videoRef.current) {
      const file = await captureFrameFile(true);
      if (!file || !continuousRef.current) {
        await new Promise((r) => window.setTimeout(r, 200));
        continue;
      }

      try {
        const res = await api.scanOcrImage(file, true);
        if (!continuousRef.current) break;

        if (res.skipped_reason === "no_ticket") {
          recentDigitsRef.current = [];
          setLiveHud(`Aim at green ticket • ${res.processing_ms}ms`);
        } else if (res.skipped_reason === "blurry") {
          setLiveHud(`Hold steady (blurry) • ${res.processing_ms}ms`);
        } else if (res.candidates.length > 0) {
          let lockedAny = false;
          for (const cand of res.candidates) {
            const now = Date.now();
            const lastLocked = cooldownMapRef.current.get(cand.digits) ?? 0;
            if (now - lastLocked < 3000) {
              setLiveHud(`Already scanned ${cand.formatted} • ${res.processing_ms}ms`);
              continue;
            }
            if (!autoSaveRef.current && queuedDigitsRef.current.has(cand.digits)) {
              setLiveHud(`In queue: ${cand.formatted} • ${res.processing_ms}ms`);
              continue;
            }

            const recent = [...recentDigitsRef.current, cand.digits].slice(-3);
            recentDigitsRef.current = recent;
            const matchCount = recent.filter((d) => d === cand.digits).length;
            const isLocked = cand.confidence >= 88 || matchCount >= 2;

            if (!isLocked) {
              setLiveHud(`Confirming ${cand.formatted} (1/2)... • ${res.processing_ms}ms`);
              continue;
            }

            lockedAny = true;
            cooldownMapRef.current.set(cand.digits, now);
            recentDigitsRef.current = recent.filter((d) => d !== cand.digits);
            playScanBeep();
            setFlashLock(true);
            window.setTimeout(() => setFlashLock(false), 450);

            if (autoSaveRef.current && !cand.already_owned) {
              try {
                await api.addTicket({
                  number: cand.formatted,
                  store: storeRef.current,
                  note: noteRef.current,
                  source: "ocr",
                });
                await onTicketsAdded();
                setStatusMsg(`Auto-saved ticket ${cand.formatted}.`);
                setLiveHud(`Auto-saved ${cand.formatted} • ${res.processing_ms}ms`);
              } catch (saveErr) {
                setError((saveErr as Error).message);
                appendCandidate(cand);
              }
            } else {
              appendCandidate(cand);
              setStatusMsg(`Detected ${cand.formatted} (${Math.round(cand.confidence)}% conf).`);
              setLiveHud(`Locked ${cand.formatted} (${Math.round(cand.confidence)}%) • ${res.processing_ms}ms`);
            }
          }

          if (!lockedAny && res.candidates.length === 0) {
            setLiveHud(`Scanning... • ${res.processing_ms}ms`);
          }
        } else {
          recentDigitsRef.current = [];
          setLiveHud(`Scanning... • ${res.processing_ms}ms`);
        }
      } catch (err) {
        setLiveHud(`Scan error: ${(err as Error).message}`);
      }

      if (!continuousRef.current) break;
      await new Promise((r) => window.setTimeout(r, 220));
    }
  }

  function toggleContinuous() {
    if (continuousRef.current) {
      stopContinuous();
      return;
    }
    setError(null);
    continuousRef.current = true;
    setContinuous(true);
    setLiveHud("Starting continuous scan...");
    void runContinuousLoop();
  }

  async function runOcrOnFiles(files: File[]) {
    if (files.length === 0) return;
    setScanning(true);
    setError(null);
    setStatusMsg(null);

    const collected: ReviewItem[] = [];
    let totalMs = 0;

    try {
      for (const file of files) {
        const res = await api.scanOcrImage(file, false);
        totalMs += res.processing_ms;
        for (const cand of res.candidates) {
          collected.push({
            ...cand,
            idKey: `${cand.digits}-${Math.random().toString(36).slice(2, 7)}`,
            selected: !cand.already_owned,
            editedValue: cand.formatted,
          });
        }
      }

      if (collected.length === 0) {
        setError(
          "No 7-digit ticket numbers detected. Try moving closer in bright light or holding the green ticket flatter."
        );
      } else {
        playScanBeep();
        setCandidates((prev) => {
          const seen = new Set(prev.map((p) => p.digits));
          const merged = [...prev];
          for (const item of collected) {
            if (!seen.has(item.digits)) {
              seen.add(item.digits);
              merged.push(item);
            }
          }
          return merged;
        });
        setStatusMsg(`Found ${collected.length} ticket number(s) in ${totalMs} ms.`);
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setScanning(false);
    }
  }

  async function captureFromVideo() {
    const file = await captureFrameFile(true);
    if (!file) return;
    await runOcrOnFiles([file]);
  }

  async function addSelectedCandidates() {
    const chosen = candidates.filter((c) => c.selected);
    if (chosen.length === 0) return;

    setSaving(true);
    setError(null);
    try {
      const res = await api.addTicketsBulk({
        entries: chosen.map((c) => ({
          number: c.editedValue,
          store,
          note,
          source: "ocr",
        })),
        default_store: store,
        default_note: note,
        default_source: "ocr",
      });
      setStatusMsg(
        `Saved ${res.added_count} ticket(s) to your list${
          res.duplicate_count ? ` (${res.duplicate_count} duplicate skipped)` : ""
        }${res.invalid_count ? ` (${res.invalid_count} invalid)` : ""}.`
      );
      setCandidates((prev) => prev.filter((c) => !c.selected));
      await onTicketsAdded();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      {!ocrAvailable && (
        <div className="rounded-2xl border border-amber-400/40 bg-amber-500/10 p-4 text-xs text-amber-100">
          OCR engine (Tesseract + OpenCV) is not active in this process. In the Docker container, multi-pass OCR works automatically.
        </div>
      )}

      {!isSecure && (
        <div className="flex flex-col gap-2 rounded-2xl border border-amber-400/40 bg-amber-500/10 p-4 text-xs text-amber-100 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
            <div>
              <p className="font-semibold">Live viewfinder requires HTTPS on mobile browsers.</p>
              <p className="mt-0.5 text-amber-200/80">
                You can still use "Take Photo / Upload Image" right here on HTTP, or open the HTTPS address for live camera & microphone streaming.
              </p>
            </div>
          </div>
          <a
            href={httpsUrl}
            className="shrink-0 rounded-xl bg-amber-400 px-3 py-2 text-center font-bold text-pine-950 hover:bg-amber-300"
          >
            Open HTTPS (:{httpsPort})
          </a>
        </div>
      )}

      {/* Camera & Photo Capture Card */}
      <div className="rounded-2xl border border-emerald-500/25 bg-[#0f241c] p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-white">Scan Green Country Tickets</h2>
            <p className="text-xs text-emerald-200/70">
              Snap a ticket, upload a fan of tickets, or turn on Continuous Mode to scan a stack hands-free.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {cameraActive ? (
              <>
                <button
                  type="button"
                  onClick={toggleContinuous}
                  className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold transition ${
                    continuous
                      ? "bg-amber-400 text-pine-950 shadow-md hover:bg-amber-300"
                      : "border border-emerald-400/50 bg-emerald-500/20 text-emerald-100 hover:bg-emerald-500/30"
                  }`}
                >
                  {continuous ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                  {continuous ? "Pause Auto-Scan" : "Continuous Scan"}
                </button>
                {torchSupported && (
                  <button
                    type="button"
                    onClick={toggleTorch}
                    className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold ${
                      torchOn
                        ? "border-amber-400 bg-amber-400/20 text-amber-200"
                        : "border-emerald-500/30 text-emerald-100"
                    }`}
                  >
                    <Flashlight className="h-4 w-4" />
                    Flash
                  </button>
                )}
                <button
                  type="button"
                  onClick={stopCamera}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-semibold text-rose-200"
                >
                  <VideoOff className="h-4 w-4" />
                  Stop Camera
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={startCamera}
                className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-bold text-emerald-100 hover:bg-emerald-500/25"
              >
                <Video className="h-4 w-4" />
                Start Live Camera
              </button>
            )}

            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-bold text-pine-950 shadow hover:bg-emerald-400">
              <ImagePlus className="h-4 w-4" />
              Take Photo / Upload
              <input
                type="file"
                accept="image/*"
                capture="environment"
                multiple
                className="hidden"
                onChange={(e) => {
                  const files = Array.from(e.target.files || []);
                  e.target.value = "";
                  void runOcrOnFiles(files);
                }}
              />
            </label>
          </div>
        </div>

        {cameraActive && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/20 bg-[#081913] px-3 py-2 text-xs">
            <label className="inline-flex items-center gap-2 text-emerald-100">
              <input
                type="checkbox"
                checked={autoSave}
                onChange={(e) => setAutoSave(e.target.checked)}
                className="h-4 w-4 rounded border-emerald-400 text-emerald-500"
              />
              Auto-save confirmed tickets directly to My Tickets (continuous mode)
            </label>
            {liveHud && (
              <span className="font-mono text-[11px] font-semibold text-amber-200">{liveHud}</span>
            )}
          </div>
        )}

        {/* Live Viewfinder */}
        <div
          className={
            cameraActive
              ? `relative overflow-hidden rounded-2xl border-2 bg-black transition-colors duration-200 ${
                  flashLock ? "border-amber-400 shadow-[0_0_24px_rgba(251,191,36,0.5)]" : "border-emerald-400/40"
                }`
              : "hidden"
          }
        >
          <video ref={videoRef} playsInline muted className="max-h-[380px] w-full object-cover" />
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div
              className={`relative h-36 w-[88%] max-w-md rounded-2xl border-2 border-dashed transition-colors ${
                flashLock
                  ? "border-amber-300 bg-amber-400/15"
                  : "border-emerald-400/90 bg-emerald-500/5"
              } shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]`}
            >
              <span className="block -translate-y-6 text-center text-[11px] font-bold uppercase tracking-wider text-emerald-200">
                Frame Green Ticket (Number Edge Highlighted)
              </span>
              <div className="absolute bottom-2 right-2 top-2 flex w-[23%] items-center justify-center rounded-lg border-2 border-amber-300/90 bg-amber-400/10">
                <span className="-rotate-90 whitespace-nowrap text-[10px] font-extrabold tracking-widest text-amber-200">
                  0454680
                </span>
              </div>
            </div>
          </div>
          {!continuous && (
            <div className="absolute bottom-3 left-0 right-0 flex justify-center">
              <button
                type="button"
                disabled={scanning}
                onClick={captureFromVideo}
                className="inline-flex items-center gap-2 rounded-full bg-emerald-500 px-6 py-3 text-sm font-extrabold text-pine-950 shadow-xl hover:bg-emerald-400 disabled:opacity-60"
              >
                {scanning ? <Loader2 className="h-4 w-4 animate-spin" /> : <Camera className="h-4 w-4" />}
                Capture & Scan
              </button>
            </div>
          )}
        </div>

        {scanning && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-[#081913] px-4 py-3 text-sm text-emerald-100">
            <Loader2 className="h-4 w-4 animate-spin text-emerald-400" />
            Running green-ticket OCR...
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-100">
            {error}
          </div>
        )}
        {statusMsg && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2.5 text-xs text-emerald-100">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            {statusMsg}
          </div>
        )}
      </div>

      {/* OCR Review Queue */}
      {candidates.length > 0 && (
        <div className="rounded-2xl border border-emerald-500/30 bg-[#0f241c] p-4 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-bold text-white">
              <Sparkles className="h-4 w-4 text-emerald-400" />
              Review Detected Ticket Numbers ({candidates.length})
            </h3>
            <button
              type="button"
              onClick={() => setCandidates([])}
              className="text-xs text-emerald-200/60 hover:text-emerald-100"
            >
              Clear
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {candidates.map((c) => (
              <div
                key={c.idKey}
                className={`rounded-xl border p-3 ${
                  c.selected
                    ? "border-emerald-400/60 bg-[#0a1d16]"
                    : "border-emerald-500/20 bg-[#081913]/60 opacity-75"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <label className="flex items-center gap-2 text-xs font-semibold text-emerald-100">
                    <input
                      type="checkbox"
                      checked={c.selected}
                      onChange={(e) =>
                        setCandidates((prev) =>
                          prev.map((item) =>
                            item.idKey === c.idKey ? { ...item, selected: e.target.checked } : item
                          )
                        )
                      }
                      className="h-4 w-4 rounded border-emerald-400 text-emerald-500"
                    />
                    Include
                  </label>
                  <div className="flex items-center gap-1.5">
                    {c.already_owned && (
                      <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                        Already in list
                      </span>
                    )}
                    <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-200">
                      {Math.round(c.confidence)}% conf
                    </span>
                  </div>
                </div>

                {c.crop_base64 && (
                  <img
                    src={`data:image/jpeg;base64,${c.crop_base64}`}
                    alt={`Detected ${c.formatted}`}
                    className="mt-2 h-14 w-full rounded-lg border border-white/10 bg-black object-contain"
                  />
                )}

                <input
                  type="text"
                  value={c.editedValue}
                  onChange={(e) => {
                    const val = formatTicketInput(e.target.value);
                    setCandidates((prev) =>
                      prev.map((item) =>
                        item.idKey === c.idKey ? { ...item, editedValue: val } : item
                      )
                    );
                  }}
                  className="ticket-font mt-2 w-full rounded-lg border border-emerald-500/30 bg-[#071712] px-3 py-1.5 text-base font-bold text-white focus:border-emerald-400 focus:outline-none"
                />
              </div>
            ))}
          </div>

          <div className="grid gap-3 border-t border-emerald-500/20 pt-3 sm:grid-cols-3">
            <input
              type="text"
              value={store}
              onChange={(e) => setStore(e.target.value)}
              placeholder="Store name (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Note (optional)"
              className="rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-sm text-white focus:border-emerald-400 focus:outline-none"
            />
            <button
              type="button"
              disabled={saving || candidates.every((c) => !c.selected)}
              onClick={addSelectedCandidates}
              className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-bold text-pine-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              {saving
                ? "Saving..."
                : `Add ${candidates.filter((c) => c.selected).length} Selected Ticket(s)`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

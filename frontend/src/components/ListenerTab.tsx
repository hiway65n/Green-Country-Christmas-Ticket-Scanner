import { useEffect, useRef, useState } from "react";
import {
  Activity,
  Mic,
  MicOff,
  Radio,
  Send,
  ShieldAlert,
  Square,
  Trash2,
  Volume2,
  VolumeX,
} from "lucide-react";
import { api } from "../api";
import type { AppSettings, HeardEvent, ListenerStatus, StationInfo } from "../types";
import { formatUtcTimestamp } from "../utils/ticketFormat";

interface ListenerTabProps {
  stations: StationInfo[];
  status: ListenerStatus;
  history: HeardEvent[];
  liveTranscripts: Array<{ source: string; station: string; text: string; heard_at: string }>;
  settings: AppSettings;
  httpsPort: number;
  onRefresh: () => Promise<void>;
}

type MicEngine = "speech_api" | "whisper_chunks";

interface BrowserSpeechRecognition extends EventTarget {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: SpeechRecognitionResultEvent) => void) | null;
  onerror: ((ev: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface SpeechRecognitionResultEvent {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
}

export function ListenerTab({
  stations,
  status,
  history,
  liveTranscripts,
  settings,
  httpsPort,
  onRefresh,
}: ListenerTabProps) {
  const [selectedStation, setSelectedStation] = useState(settings.default_station || "KWON");
  const [customUrl, setCustomUrl] = useState(settings.custom_stream_url || "");
  const [busyStream, setBusyStream] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Microphone state
  const [micActive, setMicActive] = useState(false);
  const [micEngine, setMicEngine] = useState<MicEngine>("speech_api");
  const [micLevel, setMicLevel] = useState(0);
  const [interimText, setInterimText] = useState("");

  // Simulator state
  const [simInput, setSimInput] = useState("");
  const [simBusy, setSimBusy] = useState(false);

  const micActiveRef = useRef(false);
  const speechRef = useRef<BrowserSpeechRecognition | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const micStreamRef = useRef<MediaStream | null>(null);
  const rafRef = useRef<number | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);

  const isSecure = window.isSecureContext;
  const httpsUrl = `https://${window.location.hostname}:${httpsPort}`;
  const SpeechCtor =
    (window as unknown as { SpeechRecognition?: new () => BrowserSpeechRecognition }).SpeechRecognition ||
    (window as unknown as { webkitSpeechRecognition?: new () => BrowserSpeechRecognition }).webkitSpeechRecognition;

  useEffect(() => {
    if (!SpeechCtor) {
      setMicEngine("whisper_chunks");
    }
    return () => {
      stopMic();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function startAudioMeter(stream: MediaStream) {
    try {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const buf = new Uint8Array(analyser.frequencyBinCount);

      const tick = () => {
        if (!micActiveRef.current) return;
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i += 1) {
          const v = (buf[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / buf.length);
        setMicLevel(Math.min(100, Math.round(rms * 350)));
        rafRef.current = window.requestAnimationFrame(tick);
      };
      tick();
    } catch {
      // ignore meter errors
    }
  }

  function stopMic() {
    micActiveRef.current = false;
    setMicActive(false);
    setMicLevel(0);
    setInterimText("");

    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close();
      audioCtxRef.current = null;
    }
    if (speechRef.current) {
      try {
        speechRef.current.onend = null;
        speechRef.current.stop();
      } catch {
        // ignore
      }
      speechRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      try {
        mediaRecorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    mediaRecorderRef.current = null;
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
  }

  async function startMic() {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone requires HTTPS (or localhost). Open the HTTPS port to enable mic listening.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      micStreamRef.current = stream;
      micActiveRef.current = true;
      setMicActive(true);
      startAudioMeter(stream);

      if (micEngine === "speech_api" && SpeechCtor) {
        const rec = new SpeechCtor();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang = "en-US";

        rec.onresult = (event) => {
          let interim = "";
          for (let i = event.resultIndex; i < event.results.length; i += 1) {
            const res = event.results[i];
            const transcript = res[0]?.transcript || "";
            if (res.isFinal && transcript.trim()) {
              void api.submitTranscript(transcript.trim(), "microphone", "MIC").then(() => onRefresh());
            } else {
              interim += transcript;
            }
          }
          setInterimText(interim);
        };

        rec.onerror = (ev) => {
          if (ev.error !== "no-speech") {
            setError(`Browser Speech error: ${ev.error}. Try switching to Server Whisper Chunks.`);
          }
        };

        rec.onend = () => {
          if (micActiveRef.current) {
            try {
              rec.start();
            } catch {
              // ignore restart race
            }
          }
        };

        speechRef.current = rec;
        rec.start();
      } else {
        // Server Whisper Chunks via MediaRecorder every ~4.5 seconds
        const startChunkRecorder = () => {
          if (!micActiveRef.current || !micStreamRef.current) return;
          const recorder = new MediaRecorder(micStreamRef.current);
          const parts: BlobPart[] = [];
          recorder.ondataavailable = (ev) => {
            if (ev.data.size > 0) parts.push(ev.data);
          };
          recorder.onstop = async () => {
            if (parts.length > 0) {
              const blob = new Blob(parts, { type: recorder.mimeType || "audio/webm" });
              try {
                const res = await api.submitMicChunk(blob, "MIC");
                if (res.text) {
                  setInterimText(res.text);
                  await onRefresh();
                }
              } catch (err) {
                setError((err as Error).message);
              }
            }
            if (micActiveRef.current) {
              startChunkRecorder();
            }
          };
          mediaRecorderRef.current = recorder;
          recorder.start();
          window.setTimeout(() => {
            if (recorder.state === "recording") {
              recorder.stop();
            }
          }, 4500);
        };
        startChunkRecorder();
      }
    } catch (err) {
      stopMic();
      setError(`Could not access microphone: ${(err as Error).message}`);
    }
  }

  async function toggleLivestream() {
    setBusyStream(true);
    setError(null);
    try {
      if (status.active) {
        await api.stopLivestream();
      } else {
        await api.updateSettings({
          default_station: selectedStation,
          custom_stream_url: customUrl,
        });
        await api.startLivestream(
          selectedStation,
          selectedStation === "CUSTOM" ? customUrl : ""
        );
      }
      await onRefresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyStream(false);
    }
  }

  async function handleSimulate(e: React.FormEvent) {
    e.preventDefault();
    if (!simInput.trim()) return;
    setSimBusy(true);
    setError(null);
    try {
      await api.simulateAnnouncement({ text: simInput.trim() });
      setSimInput("");
      await onRefresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSimBusy(false);
    }
  }

  const audioProxySrc =
    selectedStation === "CUSTOM" && customUrl.trim()
      ? `/api/stream/audio?url=${encodeURIComponent(customUrl.trim())}`
      : `/api/stream/audio?station=${encodeURIComponent(selectedStation)}`;

  return (
    <div className="space-y-4">
      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-2.5 text-xs text-rose-100">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Radio Livestream Listener Card */}
        <div className="rounded-2xl border border-emerald-500/25 bg-[#0f241c] p-4 space-y-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Radio className="h-5 w-5 text-emerald-400" />
              <div>
                <h2 className="text-sm font-bold text-white">Bartlesville Radio Livestream</h2>
                <p className="text-[11px] text-emerald-200/70">
                  Server listens continuously with Whisper ({status.whisper_model})
                </p>
              </div>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                status.active
                  ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-400/50"
                  : "bg-white/5 text-emerald-200/60"
              }`}
            >
              {status.active ? `LIVE • ${status.station}` : "IDLE"}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            {stations.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => setSelectedStation(s.id)}
                className={`rounded-xl border px-3 py-2 text-left transition ${
                  selectedStation === s.id
                    ? "border-emerald-400 bg-emerald-500/20 text-white"
                    : "border-emerald-500/20 bg-[#081913] text-emerald-100/80 hover:border-emerald-400/50"
                }`}
              >
                <p className="text-xs font-bold">{s.id}</p>
                <p className="truncate text-[11px] text-emerald-200/70">{s.subtitle}</p>
              </button>
            ))}
          </div>

          <div>
            <button
              type="button"
              onClick={() => setSelectedStation("CUSTOM")}
              className={`text-xs underline ${
                selectedStation === "CUSTOM" ? "text-emerald-300 font-semibold" : "text-emerald-200/60"
              }`}
            >
              Or use custom stream URL
            </button>
            {selectedStation === "CUSTOM" && (
              <input
                type="url"
                value={customUrl}
                onChange={(e) => setCustomUrl(e.target.value)}
                placeholder="https://stream.surfernetwork.com/..."
                className="mt-1.5 w-full rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-2 text-xs text-white"
              />
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busyStream || !status.whisper_available}
              onClick={toggleLivestream}
              className={`inline-flex flex-1 items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold transition disabled:opacity-50 ${
                status.active
                  ? "bg-rose-500 text-white hover:bg-rose-400"
                  : "bg-emerald-500 text-pine-950 hover:bg-emerald-400"
              }`}
            >
              {status.active ? <Square className="h-4 w-4" /> : <Activity className="h-4 w-4" />}
              {status.active ? "Stop Livestream Monitor" : "Start Livestream Monitor"}
            </button>
          </div>

          {!status.whisper_available && (
            <p className="text-[11px] text-amber-200/80">
              Server Whisper/ffmpeg is not installed locally; it runs inside the Docker container.
            </p>
          )}

          {status.last_error && (
            <p className="text-[11px] text-rose-300">Stream note: {status.last_error}</p>
          )}

          <div className="rounded-xl border border-emerald-500/20 bg-[#081913] p-2.5">
            <p className="mb-1 text-[11px] font-medium text-emerald-200/70">
              Listen Live in Browser ({selectedStation})
            </p>
            <audio key={audioProxySrc} controls preload="none" src={audioProxySrc} className="h-9 w-full" />
          </div>
        </div>

        {/* Microphone Listener Card */}
        <div className="rounded-2xl border border-emerald-500/25 bg-[#0f241c] p-4 space-y-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Mic className="h-5 w-5 text-emerald-400" />
              <div>
                <h2 className="text-sm font-bold text-white">Microphone Room Listener</h2>
                <p className="text-[11px] text-emerald-200/70">
                  Place near your car radio or home speaker during drawings
                </p>
              </div>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                micActive ? "bg-emerald-500/20 text-emerald-300" : "bg-white/5 text-emerald-200/60"
              }`}
            >
              {micActive ? "LISTENING" : "OFF"}
            </span>
          </div>

          {!isSecure && (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-amber-400/40 bg-amber-500/10 p-2.5 text-[11px] text-amber-100">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 shrink-0 text-amber-300" />
                <span>Microphone access requires HTTPS on LAN IPs.</span>
              </div>
              <a
                href={httpsUrl}
                className="shrink-0 rounded-lg bg-amber-400 px-2.5 py-1 font-bold text-pine-950"
              >
                HTTPS
              </a>
            </div>
          )}

          <div>
            <label className="mb-1 block text-[11px] font-medium text-emerald-200/70">
              Transcription Engine
            </label>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={!SpeechCtor || micActive}
                onClick={() => setMicEngine("speech_api")}
                className={`rounded-xl border px-3 py-2 text-xs font-semibold disabled:opacity-40 ${
                  micEngine === "speech_api"
                    ? "border-emerald-400 bg-emerald-500/20 text-white"
                    : "border-emerald-500/20 bg-[#081913] text-emerald-200/75"
                }`}
              >
                Browser Speech API
              </button>
              <button
                type="button"
                disabled={!status.whisper_available || micActive}
                onClick={() => setMicEngine("whisper_chunks")}
                className={`rounded-xl border px-3 py-2 text-xs font-semibold disabled:opacity-40 ${
                  micEngine === "whisper_chunks"
                    ? "border-emerald-400 bg-emerald-500/20 text-white"
                    : "border-emerald-500/20 bg-[#081913] text-emerald-200/75"
                }`}
              >
                Server Whisper Chunks
              </button>
            </div>
          </div>

          {/* Audio Level Bar */}
          <div>
            <div className="mb-1 flex justify-between text-[11px] text-emerald-200/70">
              <span>Mic Input Level</span>
              <span>{micLevel}%</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#081913]">
              <div
                className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-amber-400 transition-all duration-75"
                style={{ width: `${micLevel}%` }}
              />
            </div>
          </div>

          <button
            type="button"
            onClick={() => (micActive ? stopMic() : void startMic())}
            className={`inline-flex w-full items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold transition ${
              micActive
                ? "bg-rose-500 text-white hover:bg-rose-400"
                : "bg-emerald-500 text-pine-950 hover:bg-emerald-400"
            }`}
          >
            {micActive ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            {micActive ? "Stop Microphone" : "Start Microphone Listener"}
          </button>

          {interimText && (
            <p className="rounded-xl bg-[#081913] px-3 py-2 text-xs italic text-emerald-100/80">
              Hearing: "{interimText}"
            </p>
          )}
        </div>
      </div>

      {/* Alert Settings & Simulator */}
      <div className="rounded-2xl border border-emerald-500/25 bg-[#0f241c] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() =>
                void api
                  .updateSettings({ alert_sound: !settings.alert_sound })
                  .then(() => onRefresh())
              }
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/30 bg-[#081913] px-3 py-1.5 text-xs font-semibold text-emerald-100"
            >
              {settings.alert_sound ? (
                <Volume2 className="h-3.5 w-3.5 text-emerald-400" />
              ) : (
                <VolumeX className="h-3.5 w-3.5 text-rose-300" />
              )}
              Alert Sound: {settings.alert_sound ? "ON" : "OFF"}
            </button>

            <label className="inline-flex items-center gap-2 text-xs text-emerald-100">
              <input
                type="checkbox"
                checked={settings.close_match_alerts}
                onChange={(e) =>
                  void api
                    .updateSettings({ close_match_alerts: e.target.checked })
                    .then(() => onRefresh())
                }
                className="h-4 w-4 rounded border-emerald-400"
              />
              Alert on 6/7 digit close matches
            </label>
          </div>
        </div>

        <form onSubmit={handleSimulate} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={simInput}
            onChange={(e) => setSimInput(e.target.value)}
            placeholder='Test alert: type "0-32-80-46" or "zero thirty-two eighty forty-six"'
            className="flex-1 rounded-xl border border-emerald-500/30 bg-[#081913] px-3.5 py-2 text-xs text-white placeholder-emerald-200/40 focus:border-emerald-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={simBusy || !simInput.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-amber-400 px-4 py-2 text-xs font-extrabold text-pine-950 hover:bg-amber-300 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            Test Spoken Match
          </button>
        </form>
      </div>

      {/* Live Transcripts & History */}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-emerald-500/20 bg-[#0f241c] p-4">
          <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
            Live Transcript Feed
          </h3>
          {liveTranscripts.length === 0 && !status.last_transcript ? (
            <p className="text-xs text-emerald-200/60">
              Start Livestream or Microphone listening to see live transcriptions here.
            </p>
          ) : (
            <div className="max-h-64 space-y-2 overflow-y-auto pr-1">
              {liveTranscripts.map((item, idx) => (
                <div
                  key={`${item.heard_at}-${idx}`}
                  className="rounded-xl border border-emerald-500/15 bg-[#081913] px-3 py-2 text-xs"
                >
                  <div className="flex justify-between text-[10px] text-emerald-300/70">
                    <span>
                      {item.station} ({item.source})
                    </span>
                    <span>{formatUtcTimestamp(item.heard_at)}</span>
                  </div>
                  <p className="mt-0.5 text-emerald-50">{item.text}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-emerald-500/20 bg-[#0f241c] p-4">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-300">
              Detected Numbers History ({history.length})
            </h3>
            {history.length > 0 && (
              <button
                type="button"
                onClick={() => void api.clearListenHistory().then(() => onRefresh())}
                className="inline-flex items-center gap-1 text-[11px] text-emerald-200/60 hover:text-rose-300"
              >
                <Trash2 className="h-3 w-3" /> Clear
              </button>
            )}
          </div>
          {history.length === 0 ? (
            <p className="text-xs text-emerald-200/60">No ticket numbers heard yet.</p>
          ) : (
            <div className="max-h-64 space-y-2 overflow-y-auto pr-1">
              {history.map((ev) => (
                <div
                  key={ev.id}
                  className={`rounded-xl border px-3 py-2 text-xs ${
                    ev.match_type === "exact"
                      ? "border-amber-400 bg-amber-500/15"
                      : ev.match_type === "close"
                      ? "border-teal-400/50 bg-teal-500/10"
                      : "border-emerald-500/15 bg-[#081913]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="ticket-font text-sm font-bold text-white">
                      {ev.detected_formatted || "—"}
                    </span>
                    <span className="text-[10px] font-bold uppercase text-emerald-200/80">
                      {ev.match_type === "exact"
                        ? "EXACT MATCH"
                        : ev.match_type === "close"
                        ? "CLOSE (6/7)"
                        : `${ev.source} • ${ev.station}`}
                    </span>
                  </div>
                  {ev.raw_transcript && (
                    <p className="mt-0.5 truncate text-[11px] text-emerald-200/70">
                      {ev.raw_transcript}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

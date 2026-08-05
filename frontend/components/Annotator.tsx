"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { listJobs, API_BASE, type Job } from "@/lib/api";

type Syllable = {
  text: string;
};

type Line = {
  index: number;
  display_text: string;
  syllables: Syllable[];
};

export default function Annotator() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobId, setJobId] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [onsets, setOnsets] = useState<(number | null)[]>([]);
  const [cursor, setCursor] = useState(0);
  const [exported, setExported] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);

  const totalSyllables = lines.reduce((n, l) => n + l.syllables.length, 0);

  useEffect(() => {
    listJobs().then(setJobs).catch(() => {});
  }, []);

  async function loadJob() {
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/v1/jobs/${jobId}/artifacts/aligned_lyrics.json`);
      if (!res.ok) throw new Error("no aligned_lyrics.json for this job");
      const doc = await res.json();
      const lns: Line[] = doc.lines.map((l: Record<string, unknown>) => ({
        index: l.index as number,
        display_text: l.display_text as string,
        syllables: (l.syllables as Syllable[]).map((s) => ({ text: s.text })),
      }));
      const count = lns.reduce((n, l) => n + l.syllables.length, 0);
      setLines(lns);
      setOnsets(new Array(count).fill(null));
      setCursor(0);
      setAudioUrl(`${API_BASE}/v1/jobs/${jobId}/artifacts/reference_vocal.wav`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  function syllableAt(i: number): { line: Line; syllable: Syllable } | null {
    let idx = 0;
    for (const l of lines) {
      for (const s of l.syllables) {
        if (idx === i) return { line: l, syllable: s };
        idx++;
      }
    }
    return null;
  }

  function currentText() {
    return syllableAt(cursor)?.syllable.text ?? "";
  }

  useEffect(() => {
    const audio = audioRef.current;
    if (!audioUrl || !audio) return;
    const AC =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ac = new AC();
    const analyser = ac.createAnalyser();
    analyser.fftSize = 2048;
    try {
      const src = ac.createMediaElementSource(audio);
      src.connect(analyser);
      analyser.connect(ac.destination);
      analyserRef.current = analyser;
    } catch {
      analyserRef.current = analyser;
    }
    return () => {
      analyserRef.current = null;
      void ac.close();
    };
  }, [audioUrl]);

  useEffect(() => {
    const audio = audioRef.current;
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!audio || !canvas || !ctx) return;
    let raf = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const analyser = analyserRef.current;
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#171a2b";
      ctx.fillRect(0, 0, w, h);
      if (analyser) {
        const data = new Uint8Array(analyser.frequencyBinCount);
        analyser.getByteTimeDomainData(data);
        ctx.strokeStyle = "#8f7bff";
        ctx.lineWidth = 2;
        ctx.beginPath();
        for (let i = 0; i < data.length; i++) {
          const x = (i / data.length) * w;
          const y = (data[i] / 255) * h;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      const dur = audio.duration || 0;
      const playX = dur > 0 ? (audio.currentTime / dur) * w : 0;
      ctx.strokeStyle = "#00cec9";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(playX, 0);
      ctx.lineTo(playX, h);
      ctx.stroke();
      for (const o of onsets) {
        if (o != null && dur > 0) {
          const x = (o / dur) * w;
          ctx.fillStyle = "#ffd97a";
          ctx.fillRect(x - 1.5, 0, 3, h);
        }
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [audioUrl, onsets]);

  function onCanvasClick(e: React.MouseEvent<HTMLCanvasElement>) {
    const audio = audioRef.current;
    const canvas = canvasRef.current;
    if (!audio || !canvas || cursor >= totalSyllables) return;
    const rect = canvas.getBoundingClientRect();
    const frac = (e.clientX - rect.left) / rect.width;
    const t = frac * (audio.duration || 0);
    const next = onsets.slice();
    next[cursor] = t;
    setOnsets(next);
    setCursor((c) => c + 1);
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      const audio = audioRef.current;
      if (!audio) return;
      if (e.code === "Space") {
        e.preventDefault();
        if (audio.paused) void audio.play().catch(() => {});
        else audio.pause();
      } else if (e.code === "Backspace") {
        setCursor((c) => Math.max(0, c - 1));
      } else if (e.code === "Enter" || e.code === "KeyR") {
        if (cursor >= totalSyllables) return;
        const next = onsets.slice();
        next[cursor] = audio.currentTime;
        setOnsets(next);
        setCursor((c) => c + 1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onsets, cursor, totalSyllables]);

  function exportJson() {
    const flat: { index: number; text: string; onset: number | null }[] = [];
    let idx = 0;
    for (const l of lines) {
      for (const s of l.syllables) {
        flat.push({ index: idx, text: s.text, onset: onsets[idx] ?? null });
        idx++;
      }
    }
    const payload = {
      schema_version: "1.0",
      job_id: jobId,
      annotated_at: new Date().toISOString(),
      annotated_syllables: totalSyllables,
      markers: flat,
    };
    setExported(JSON.stringify(payload, null, 2));
  }

  return (
    <main className="page">
      <header className="header">
        <h1>
          Benchmark Annotator<span className="accent">.</span>
        </h1>
        <p>
          Mark the <em>onset</em> time of each syllable while listening. Click the waveform or
          press R at the right moment; Space plays/pauses; Backspace steps back. This produces the
          ground-truth for the Thai sung-lyrics benchmark.
        </p>
        <Link href="/" className="back">
          ← Home
        </Link>
      </header>

      <div className="card annotate-controls">
        <label>
          Load a processed job
          <div className="row">
            <select value={jobId} onChange={(e) => setJobId(e.target.value)}>
              <option value="">— choose job —</option>
              {jobs.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.title || j.original_filename} ({j.status})
                </option>
              ))}
            </select>
            <button type="button" onClick={loadJob} disabled={!jobId}>
              Load
            </button>
          </div>
        </label>
        {error && <p className="error">{error}</p>}
      </div>

      {audioUrl && (
        <>
          <div className="card annotator">
            <div className="annotator-top">
              <span>
                Syllable {Math.min(cursor + 1, totalSyllables)} / {totalSyllables} —{" "}
                <strong className="current-syl">{currentText()}</strong>
              </span>
              <span className="muted">Space=play/pause · R=mark onset · Backspace=undo</span>
            </div>
            <audio ref={audioRef} src={audioUrl} controls className="player" />
            <canvas
              ref={canvasRef}
              width={900}
              height={140}
              onClick={onCanvasClick}
              className="wave"
            />
          </div>

          <div className="card">
            <h2>Lyrics</h2>
            <ol className="annotator-lines">
              {lines.map((l, li) => {
                const startIdx = lines.slice(0, li).reduce((n, x) => n + x.syllables.length, 0);
                return (
                  <li key={li}>
                    <div className="line-text">{l.display_text}</div>
                    <div className="syllables">
                      {l.syllables.map((s, si) => {
                        const gi = startIdx + si;
                        const o = onsets[gi];
                        return (
                          <span
                            key={si}
                            className={`syl-chip${gi === cursor ? " active" : ""}${
                              o != null ? " marked" : ""
                            }`}
                          >
                            {s.text}
                            {o != null ? ` ${o.toFixed(2)}s` : ""}
                          </span>
                        );
                      })}
                    </div>
                  </li>
                );
              })}
            </ol>
            <div className="annotator-actions">
              <button
                type="button"
                onClick={() => setCursor((c) => Math.max(0, c - 1))}
                disabled={cursor === 0}
              >
                ← Prev
              </button>
              <button type="button" onClick={exportJson} disabled={totalSyllables === 0}>
                Export annotations.json
              </button>
            </div>
            {exported && <pre className="export">{exported}</pre>}
          </div>
        </>
      )}
    </main>
  );
}

"use client";

import { useState } from "react";
import { uploadSong, type Job } from "@/lib/api";

export default function UploadForm({
  onCreated,
}: {
  onCreated: (job: Job) => void;
}) {
  const [audio, setAudio] = useState<File | null>(null);
  const [lyrics, setLyrics] = useState("");
  const [title, setTitle] = useState("");
  const [artist, setArtist] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!audio || !lyrics.trim()) {
      setError("An audio file and lyrics are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const job = await uploadSong({ audio, lyrics, title, artist });
      onCreated(job);
      setAudio(null);
      setLyrics("");
      setTitle("");
      setArtist("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <h2>Upload a song</h2>
      <label>
        Audio file
        <input
          type="file"
          accept="audio/*,.mp3,.wav,.flac,.m4a,.aac,.ogg,.mp4"
          onChange={(e) => setAudio(e.target.files?.[0] ?? null)}
          required
        />
      </label>
      <label>
        Lyrics (Thai)
        <textarea
          value={lyrics}
          onChange={(e) => setLyrics(e.target.value)}
          rows={4}
          placeholder={"เนื้อเพลงบรรทัดแรก\nเนื้อเพลงบรรทัดที่สอง"}
          required
        />
      </label>
      <div className="row">
        <label>
          Title
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="My song"
          />
        </label>
        <label>
          Artist
          <input
            value={artist}
            onChange={(e) => setArtist(e.target.value)}
            placeholder="My artist"
          />
        </label>
      </div>
      {error && <p className="error">{error}</p>}
      <button type="submit" disabled={busy}>
        {busy ? "Uploading…" : "Upload & process"}
      </button>
    </form>
  );
}

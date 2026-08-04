export type StageStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "skipped";

export type Stage = {
  name: string;
  state: StageStatus;
  message?: string | null;
};

export type Artifact = {
  name: string;
  media_type: string;
  size_bytes: number;
};

export type Job = {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  progress: number;
  title?: string | null;
  artist?: string | null;
  original_filename: string;
  error?: string | null;
  stages: Stage[];
  artifacts: Artifact[];
};

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000";

export async function uploadSong(input: {
  audio: File;
  lyrics: string;
  title: string;
  artist: string;
}): Promise<Job> {
  const form = new FormData();
  form.append("audio", input.audio);
  form.append("lyrics", input.lyrics);
  form.append("authorization_confirmed", "true");
  form.append("title", input.title);
  form.append("artist", input.artist);

  const res = await fetch(`${API_BASE}/v1/jobs`, { method: "POST", body: form });
  if (!res.ok) {
    const detail = (await safeDetail(res)) ?? `upload failed (${res.status})`;
    throw new Error(detail);
  }
  return res.json();
}

export async function listJobs(): Promise<Job[]> {
  const res = await fetch(`${API_BASE}/v1/jobs`);
  if (!res.ok) throw new Error(`failed to list jobs (${res.status})`);
  return res.json();
}

function safeDetail(res: Response): Promise<string | null> {
  return res
    .json()
    .then((b) =>
      typeof b?.detail === "string"
        ? b.detail
        : typeof b?.detail === "object"
          ? JSON.stringify(b.detail)
          : null,
    )
    .catch(() => null);
}

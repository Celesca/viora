"use client";

import { useEffect, useState } from "react";
import { listJobs, API_BASE, type Job, type Stage } from "@/lib/api";

const STAGE_LABEL: Record<string, string> = {
  validate: "Validate",
  separate: "Separate stems",
  lyrics: "Syllabify lyrics",
  align: "Align lyrics",
  pitch: "Extract pitch",
  package: "Package",
};

function StageRow({ stage }: { stage: Stage }) {
  return (
    <li className={`stage ${stage.state}`}>
      <span className="dot" />
      <span className="stage-name">
        {STAGE_LABEL[stage.name] ?? stage.name}
      </span>
      <span className="stage-state">{stage.state}</span>
    </li>
  );
}

function JobCard({ job }: { job: Job }) {
  return (
    <div className="job">
      <div className="job-head">
        <strong>
          {job.title || job.original_filename}
          {job.artist ? ` — ${job.artist}` : ""}
        </strong>
        <span className={`badge ${job.status}`}>{job.status}</span>
        <span className="progress">{job.progress}%</span>
      </div>
      <div className="bar">
        <div className="bar-fill" style={{ width: `${job.progress}%` }} />
      </div>
      <ul className="stages">
        {job.stages.map((stage) => (
          <StageRow key={stage.name} stage={stage} />
        ))}
      </ul>
      {job.error && <p className="error">{job.error}</p>}
      {job.status === "completed" && job.artifacts.length > 0 && (
        <div className="artifacts">
          {job.artifacts.map((a) => (
            <a
              key={a.name}
              href={`${API_BASE}/v1/jobs/${job.id}/artifacts/${a.name}`}
              target="_blank"
              rel="noreferrer"
            >
              {a.name}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

export default function JobList({ refreshKey = 0 }: { refreshKey?: number }) {
  const [jobs, setJobs] = useState<Job[]>([]);

  useEffect(() => {
    let active = true;
    async function tick() {
      try {
        const next = await listJobs();
        if (!active) return;
        setJobs(next);
        if (next.some((j) => j.status === "queued" || j.status === "running")) {
          window.setTimeout(tick, 2000);
        }
      } catch {
        if (active) window.setTimeout(tick, 5000);
      }
    }
    tick();
    return () => {
      active = false;
    };
  }, [refreshKey]);

  return (
    <section className="jobs">
      <h2>Jobs</h2>
      {jobs.length === 0 ? (
        <p className="muted">No jobs yet.</p>
      ) : (
        <div className="job-list">
          {jobs.map((job) => (
            <JobCard key={job.id} job={job} />
          ))}
        </div>
      )}
    </section>
  );
}

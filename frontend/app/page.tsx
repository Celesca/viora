"use client";

import { useState } from "react";
import UploadForm from "@/components/UploadForm";
import JobList from "@/components/JobList";

export default function Home() {
  const [refreshKey, setRefreshKey] = useState(0);
  return (
    <main className="page">
      <header className="header">
        <h1>
          VIORA<span className="accent">.</span>
        </h1>
        <p>
          Upload an authorized Thai song and lyrics to prepare a local karaoke package.
        </p>
        <a className="nav-link" href="/annotate">
          Benchmark annotator →
        </a>
      </header>
      <div className="grid">
        <UploadForm onCreated={() => setRefreshKey((k) => k + 1)} />
        <JobList refreshKey={refreshKey} />
      </div>
    </main>
  );
}

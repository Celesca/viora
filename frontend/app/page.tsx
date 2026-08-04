"use client";

import { useState } from "react";
import UploadForm from "@/components/UploadForm";
import JobList from "@/components/JobList";
import styles from "./page.module.css";

export default function Home() {
  const [refreshKey, setRefreshKey] = useState(0);
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <h1>VIORA</h1>
        <p>
          Upload an authorized Thai song and lyrics to prepare a local karaoke
          package.
        </p>
      </header>
      <div className={styles.grid}>
        <UploadForm onCreated={() => setRefreshKey((k) => k + 1)} />
        <JobList refreshKey={refreshKey} />
      </div>
    </main>
  );
}

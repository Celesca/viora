from __future__ import annotations

import json
import threading
from pathlib import Path
from uuid import uuid4

from .models import JobRecord, StageName, StageRecord, utc_now


class JobNotFoundError(KeyError):
    pass


class JobStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs_root = root / "jobs"
        self.jobs_root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def create(
        self,
        *,
        original_filename: str,
        title: str | None,
        artist: str | None,
        authorization_confirmed: bool,
    ) -> JobRecord:
        job_id = uuid4().hex
        job_dir = self.job_dir(job_id)
        (job_dir / "input").mkdir(parents=True)
        (job_dir / "artifacts").mkdir()
        record = JobRecord(
            id=job_id,
            title=title,
            artist=artist,
            original_filename=original_filename,
            authorization_confirmed=authorization_confirmed,
            stages=[StageRecord(name=name) for name in StageName],
        )
        self.save(record)
        return record

    def save(self, record: JobRecord) -> None:
        with self._lock:
            record.updated_at = utc_now()
            target = self.job_dir(record.id) / "job.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".json.tmp")
            temporary.write_text(record.model_dump_json(indent=2), encoding="utf-8")
            temporary.replace(target)

    def get(self, job_id: str) -> JobRecord:
        target = self.job_dir(job_id) / "job.json"
        if not target.is_file():
            raise JobNotFoundError(job_id)
        with self._lock:
            return JobRecord.model_validate_json(target.read_text(encoding="utf-8"))

    def list(self) -> list[JobRecord]:
        records: list[JobRecord] = []
        for target in self.jobs_root.glob("*/job.json"):
            try:
                records.append(JobRecord.model_validate_json(target.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, ValueError):
                continue
        return sorted(records, key=lambda item: item.created_at, reverse=True)

    def job_dir(self, job_id: str) -> Path:
        if not job_id or any(char not in "0123456789abcdef" for char in job_id.lower()):
            raise JobNotFoundError(job_id)
        return self.jobs_root / job_id

    def input_dir(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "input"

    def artifact_dir(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "artifacts"

    def artifact_path(self, job_id: str, name: str) -> Path:
        if Path(name).name != name:
            raise ValueError("artifact name must not contain path components")
        return self.artifact_dir(job_id) / name

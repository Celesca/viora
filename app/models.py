from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class StageName(StrEnum):
    VALIDATE = "validate"
    SEPARATE = "separate"
    LYRICS = "lyrics"
    ALIGN = "align"
    PITCH = "pitch"
    PACKAGE = "package"


class StageState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class StageRecord(BaseModel):
    name: StageName
    state: StageState = StageState.PENDING
    started_at: datetime | None = None
    finished_at: datetime | None = None
    message: str | None = None
    degraded: bool = False


class Artifact(BaseModel):
    name: str
    media_type: str
    size_bytes: int
    sha256: str


class JobRecord(BaseModel):
    id: str
    status: JobStatus = JobStatus.QUEUED
    progress: int = Field(default=0, ge=0, le=100)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    title: str | None = None
    artist: str | None = None
    original_filename: str
    authorization_confirmed: bool
    stages: list[StageRecord]
    artifacts: list[Artifact] = Field(default_factory=list)
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Capability(BaseModel):
    name: str
    configured_adapter: str
    available: bool
    production: bool
    detail: str


class CapabilityResponse(BaseModel):
    ffmpeg_available: bool
    capabilities: list[Capability]


class Syllable(BaseModel):
    text: str
    normalized: str
    language: str
    start: float | None = None
    end: float | None = None
    confidence: float | None = None


class LyricLine(BaseModel):
    index: int
    display_text: str
    normalized_text: str
    syllables: list[Syllable]
    start: float | None = None
    end: float | None = None
    confidence: float | None = None


class LyricsDocument(BaseModel):
    language: str = "th"
    lines: list[LyricLine]


class PitchFrame(BaseModel):
    time: float
    frequency_hz: float | None
    midi_pitch: float | None
    voiced_probability: float


class ScoringRequest(BaseModel):
    reference: list[PitchFrame] = Field(min_length=1)
    performance: list[PitchFrame] = Field(min_length=1)
    tolerance_cents: float = Field(default=100.0, gt=0)
    maximum_time_delta: float = Field(default=0.08, gt=0, le=1)
    voicing_threshold: float = Field(default=0.5, ge=0, le=1)
    reference_key_shift_semitones: float = Field(default=0.0, ge=-24, le=24)


class ScoringResult(BaseModel):
    pitch: float = Field(ge=0, le=100)
    rhythm: float = Field(ge=0, le=100)
    coverage: float = Field(ge=0, le=100)
    overall: float = Field(ge=0, le=100)
    jointly_voiced_frames: int
    expected_voiced_frames: int
    analyzed_reference_frames: int
    mean_absolute_cents_error: float | None
    label: str = "reference_similarity"


class PackageManifest(BaseModel):
    schema_version: str = "1.0"
    job_id: str
    created_at: datetime = Field(default_factory=utc_now)
    title: str | None = None
    artist: str | None = None
    duration_seconds: float
    adapters: dict[str, str]
    degraded: bool
    warnings: list[str]
    artifacts: list[Artifact]
    metadata: dict[str, Any] = Field(default_factory=dict)

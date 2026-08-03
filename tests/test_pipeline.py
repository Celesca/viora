import asyncio
import shutil
from pathlib import Path

from app.config import Settings
from app.models import JobStatus
from app.services.audio import AudioInfo
from app.services.pipeline import PreparationPipeline
from app.storage import JobStore


class FakeAudioTools:
    def decode(self, source: Path, destination: Path) -> AudioInfo:
        shutil.copy2(source, destination)
        return AudioInfo(duration_seconds=12.0, sample_rate=44100, channels=2)


def test_stub_pipeline_creates_degraded_package(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path, allow_stub_artifacts=True)
    store = JobStore(tmp_path)
    record = store.create(
        original_filename="song.wav",
        title="Test song",
        artist="Test artist",
        authorization_confirmed=True,
    )
    (store.input_dir(record.id) / "source.wav").write_bytes(b"not-real-audio-for-fake-tools")
    (store.input_dir(record.id) / "lyrics.txt").write_text("ฉันรักเธอ\nในทุกวัน", encoding="utf-8")

    pipeline = PreparationPipeline(settings, store, audio_tools=FakeAudioTools())
    asyncio.run(pipeline.run(record.id))

    completed = store.get(record.id)
    assert completed.status == JobStatus.COMPLETED
    assert completed.progress == 100
    assert completed.warnings
    assert {artifact.name for artifact in completed.artifacts} == {
        "accompaniment.wav",
        "aligned_lyrics.json",
        "lyrics.json",
        "reference_pitch.json",
        "reference_vocal.wav",
    }
    manifest = store.artifact_path(record.id, "manifest.json")
    assert manifest.is_file()
    assert '"degraded": true' in manifest.read_text(encoding="utf-8")

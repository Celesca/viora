import io
import math
import struct
import wave

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _wav_bytes(duration_seconds: float = 0.2, sample_rate: int = 16_000) -> bytes:
    frame_count = int(duration_seconds * sample_rate)
    samples = [
        int(2_000 * math.sin(2 * math.pi * 220 * index / sample_rate))
        for index in range(frame_count)
    ]
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(sample_rate)
        stream.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))
    return output.getvalue()


def test_create_job_runs_pipeline_and_serves_manifest(tmp_path) -> None:
    app = create_app(Settings(data_dir=tmp_path, allow_stub_artifacts=True))

    with TestClient(app) as client:
        response = client.post(
            "/v1/jobs",
            files={"audio": ("test.wav", _wav_bytes(), "audio/wav")},
            data={
                "lyrics": "ฉันรักเธอ\nทุกเวลา",
                "authorization_confirmed": "true",
                "title": "เพลงทดสอบ",
                "artist": "VIORA",
            },
        )
        assert response.status_code == 202
        job_id = response.json()["id"]

        job_response = client.get(f"/v1/jobs/{job_id}")
        assert job_response.status_code == 200
        assert job_response.json()["status"] == "completed"

        manifest_response = client.get(f"/v1/jobs/{job_id}/manifest")
        assert manifest_response.status_code == 200
        manifest = manifest_response.json()
        assert manifest["job_id"] == job_id
        assert manifest["degraded"] is True
        assert manifest["metadata"]["lyrics_lines"] == 2

        artifact_response = client.get(f"/v1/jobs/{job_id}/artifacts/aligned_lyrics.json")
        assert artifact_response.status_code == 200
        assert "ฉันรักเธอ" in artifact_response.text

from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.test_suite import (
    _gpu_pipeline_smoke_command,
    _gpu_smoke_command,
)
from scripts.transcribe_media import Transcriber


@pytest.mark.parametrize("builder", [_gpu_smoke_command, _gpu_pipeline_smoke_command])
def test_gpu_smoke_rejects_non_media_inputs(tmp_path: Path, builder) -> None:
    pdf = tmp_path / "not-media.pdf"
    pdf.write_bytes(b"%PDF-1.7\n")

    with pytest.raises(ValueError, match="requires an audio/video file"):
        builder("python", str(pdf), "faster-whisper")


def test_gpu_smoke_builds_cuda_transcription_command(tmp_path: Path) -> None:
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"RIFF")

    commands = _gpu_smoke_command("python", str(audio), "faster-whisper")

    command = commands[0]
    assert "--device" in command
    assert command[command.index("--device") + 1] == "cuda"
    assert "--engine" in command
    assert command[command.index("--engine") + 1] == "faster-whisper"


def test_transcriber_reports_loaded_cuda_backend() -> None:
    transcriber = Transcriber(
        engine="faster-whisper",
        model_name="tiny",
        language=None,
        device="cuda",
    )
    transcriber._model = SimpleNamespace(
        model=SimpleNamespace(device="cuda", compute_type="float32")
    )

    assert transcriber.runtime_metadata() == ("cuda", "float32")

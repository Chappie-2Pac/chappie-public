from chappie_core.transcribe_tuner import recommend_faster_whisper_settings


def test_recommend_high_memory_profile() -> None:
    tuned = recommend_faster_whisper_settings(
        gpu_memory_gb=10,
        current_batch_size=0,
        current_beam_size=0,
        current_cpu_threads=0,
        current_compute_type="",
    )
    assert tuned["batch_size"] == 6
    assert tuned["beam_size"] == 6
    assert tuned["compute_type"] == "float16"
    assert "cpu_threads" not in tuned


def test_low_memory_profile_boosts_cpu() -> None:
    tuned = recommend_faster_whisper_settings(
        gpu_memory_gb=3,
        current_batch_size=0,
        current_beam_size=0,
        current_cpu_threads=0,
        current_compute_type="",
    )
    assert tuned["batch_size"] == 3
    assert tuned["beam_size"] == 3
    assert tuned["compute_type"] == "float32"
    assert tuned["cpu_threads"] == 4


def test_respects_existing_high_values() -> None:
    tuned = recommend_faster_whisper_settings(
        gpu_memory_gb=16,
        current_batch_size=8,
        current_beam_size=6,
        current_cpu_threads=2,
        current_compute_type="int8_float16",
    )
    assert tuned == {}

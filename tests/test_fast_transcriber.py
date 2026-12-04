from __future__ import annotations

from chappie_core.fast_transcriber import _transcript_quality


def test_transcript_quality_flags_low_confidence_decoder_output() -> None:
    report = _transcript_quality(
        [
            {
                "avg_logprob": -1.2,
                "compression_ratio": 1.1,
                "no_speech_prob": 0.1,
            }
        ]
    )

    assert report["status"] == "review"
    assert report["flags"] == ["low_avg_logprob"]
    assert report["avg_logprob"] == -1.2


def test_transcript_quality_keeps_good_decoder_signals_clear() -> None:
    report = _transcript_quality(
        [
            {
                "avg_logprob": -0.3,
                "compression_ratio": 1.2,
                "no_speech_prob": 0.05,
            }
        ]
    )

    assert report["status"] == "ok"
    assert report["flags"] == []


def test_transcript_quality_is_explicitly_unknown_without_decoder_metrics() -> None:
    report = _transcript_quality([{"text": "source text"}])

    assert report == {"status": "unknown", "flags": []}

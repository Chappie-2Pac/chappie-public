from pathlib import Path

from scripts import batch_curation


def test_stub_batch_does_not_forward_real_training_arguments(monkeypatch, tmp_path):
    captured = {}

    def fake_run(command, check):
        captured["command"] = command
        captured["check"] = check

    monkeypatch.setattr(batch_curation.subprocess, "run", fake_run)

    batch_curation._run_pipeline(
        inbox_dir=tmp_path / "inbox",
        run_id="batch-smoke",
        task="smoke",
        config_path=None,
        pipeline_full=False,
        pipeline_lite=True,
        transcribe_engine="auto",
        transcribe_model="small",
        transcribe_device="cuda",
        auto_language=False,
        ocr_engine="tesseract",
        ocr_lang="eng",
        ocr_tessdata_prefix=None,
        skip_transcribe=True,
        skip_ocr=True,
        skip_analysis=True,
        train_real=False,
        teach_llm=False,
        teach_llm_provider=None,
        teach_llm_model_path=None,
        teach_llm_model_id=None,
        teach_llm_thinking_mode="fast",
        teach_llm_languages="de,en",
        teach_llm_max_tokens=None,
        teach_llm_temperature=None,
        teach_llm_quantization="4bit",
        teach_llm_max_gpu_memory=None,
        teach_llm_boost_mode="auto",
        teach_llm_boost_use_llm=False,
        teach_llm_boost_language=None,
        use_rkc=False,
        teach_quality=False,
        curriculum=True,
        train_model_id="storage/models/not-installed",
        train_output_dir=None,
        train_script=None,
        train_args=["--curriculum-mode=topic-difficulty"],
        train_allow_download=False,
        allow_cpu=False,
        pipeline_resume=False,
        pipeline_step=None,
        pipeline_start_at=None,
        pipeline_stop_after=None,
    )

    command = captured["command"]
    assert captured["check"] is True
    assert "--pipeline-train-stub" in command
    assert "--pipeline-train-model-id" in command
    assert not any(item.startswith("--pipeline-train-arg") for item in command)

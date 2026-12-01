from scripts import run_chappie
from chappie_core.settings_store import get_pipeline_defaults
from workflows.data_curation_pipeline import PipelineSpec


def test_pipeline_defaults_select_rust_engines():
    args = run_chappie.parse_args(["run_chappie.py", "--mode", "llm-pipeline"])
    run_chappie._apply_pipeline_defaults(args, get_pipeline_defaults({}))

    assert args.pipeline_chunk_engine == "rust"
    assert args.pipeline_dedup_engine == "rust"


def test_pipeline_python_engine_override_is_preserved():
    args = run_chappie.parse_args(
        [
            "run_chappie.py",
            "--mode",
            "llm-pipeline",
            "--pipeline-chunk-engine",
            "python",
            "--pipeline-dedup-engine",
            "python",
        ]
    )
    run_chappie._apply_pipeline_defaults(args, get_pipeline_defaults({}))

    assert args.pipeline_chunk_engine == "python"
    assert args.pipeline_dedup_engine == "python"


def test_pipeline_spec_defaults_are_rust():
    spec = PipelineSpec(task="default-test")

    assert spec.chunk_engine == "rust"
    assert spec.dedup_engine == "rust"

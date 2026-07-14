from __future__ import annotations

import pytest

from chappie_core.network_policy import NetworkPolicy
from workflows.data_curation_pipeline import DataCurationPipeline, PipelineSpec


def _pipeline(tmp_path, *, policy: NetworkPolicy) -> DataCurationPipeline:
    spec = PipelineSpec(task="test", workspace_root=tmp_path, network_policy=policy)
    return DataCurationPipeline(spec)


def test_pipeline_blocks_openweb_when_https_disabled(tmp_path):
    policy = NetworkPolicy(allow_https=False, allow_http=False)
    pipeline = _pipeline(tmp_path, policy=policy)

    with pytest.raises(ValueError, match="Blocked by network policy"):
        pipeline._search_open_web(["test"])


def test_pipeline_blocks_archie_when_https_disabled(tmp_path):
    policy = NetworkPolicy(allow_https=False, allow_http=False)
    pipeline = _pipeline(tmp_path, policy=policy)
    pipeline.spec.archie_url = "https://archie.example/search?q={query}"

    with pytest.raises(ValueError, match="Blocked by network policy"):
        pipeline._search_archie(["test"])


def test_pipeline_blocks_ftp_search_when_ftp_disabled(tmp_path):
    policy = NetworkPolicy(allow_ftp=False)
    pipeline = _pipeline(tmp_path, policy=policy)
    pipeline.spec.ftp_seed_hosts = ["ftp.example.com"]

    results = pipeline._search_ftp(["keyword"])

    assert results == []


def test_pipeline_blocks_gopher_search_when_gopher_disabled(tmp_path):
    policy = NetworkPolicy(allow_gopher=False)
    pipeline = _pipeline(tmp_path, policy=policy)
    pipeline.spec.gopher_seed_hosts = ["gopher.example.com"]

    results = pipeline._search_gopher(["keyword"])

    assert results == []


def test_pipeline_blocks_veronica_search_when_gopher_disabled(tmp_path):
    policy = NetworkPolicy(allow_gopher=False)
    pipeline = _pipeline(tmp_path, policy=policy)
    pipeline.spec.veronica_seed_hosts = ["gopher.example.com"]

    results = pipeline._search_veronica(["keyword"])

    assert results == []

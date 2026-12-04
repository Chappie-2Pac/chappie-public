# Chappie 1.0
Chappie_1.0

[![CI](https://github.com/Chappie-2Pac/chappie-public/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Chappie-2Pac/chappie-public/actions/workflows/ci.yml)

Chappie is a modular orchestration system for LLM work: harvest data, curate, transcribe, build teaching units,
and keep everything traceable. It is GPU-first, layered, and non-autonomous by design. This 1.0 release contains
the complete public source tree; runtime data, model weights, caches, and
private working notes are intentionally excluded. Interfaces and pipelines
remain extensible. The supported 1.0 operating mode starts with an operator-
curated source folder: after that selection, `auto allow` may be used for the
pipeline. For a full training run, add the explicit
`--pipeline-operator-curated` approval; it records that source-folder choice
without pretending that semantic human review occurred. Chappie does not
claim automatic relevance classification or semantic perfection for arbitrary
raw corpora. This is the 1.0.0 source-only public release.

## Architecture at a glance

```mermaid
flowchart LR
    S[Operator-curated source set] --> G[Access Guard + provenance]
    G --> C[Rust chunk engine]
    C --> D[Rust dedup engine]
    D --> A[Quality and audit gates]
    A --> U[Teaching Units]
    U --> Q[Optional GPU-first QLoRA]
    G -. network actions only .-> N[Explicit connectors]
    A --> E[Evidence, lineage, and run reports]
```

The public core is deliberately explicit about boundaries: source selection is
operator-controlled, network actions pass through Access Guard, Rust is the
default chunk/dedup path, and training consumes only accepted, provenance-bound
units. Python compatibility paths remain available as explicit overrides.

![Captured Chappie tmux CLI and sidebar](docs/assets/chappie-tmux-proof.svg)

<sub>Real local capture of the supported CLI/sidecar path after the locked Rust engines were built.</sub>

### A 60-second engineering read

- **Systems:** Python orchestration with locked Rust chunking and deduplication.
- **Safety:** Access Guard, explicit GPU/CPU policy, provenance, and auditable run state.
- **Data engineering:** source intake → quality gates → teaching units → training export.
- **ML operations:** optional CUDA/Unsloth/QLoRA path with deterministic stubs for offline verification.
- **Proof:** offline tests, diagnostics, lineage reports, and reproducible release checks.

## What Chappie does

- Runs a CLI with a start menu, letter shortcuts, and a layered status UI.
- Executes the integrated LLM data pipeline (lite/full) for scan -> transcribe -> curate -> teach -> train.
- Runs YAML workflows for repeatable tasks and artifacts.
- Provides TUI builders for pipeline + workflow presets with auto-preflight.
- Runs connectors for filewatch/chatlog/webhook/web_search/torrent/email ingestion.
- Runs a hub server/client with device pairing for multi-device orchestration.
- Harvests internet sources (SearxNG / DuckDuckGo / qBittorrent / qBittorrent CLI / Archie / FTP-Auto / FTP / Veronica / Gopher) behind Access Guard.
- Summarizes runs via Dataset Explorer (coverage/quality/lineage).
- Provides a deterministic LLM interface (template-only) with optional knowledge base hits.
- LLM Front UI is currently disabled by policy (use the deterministic interface or Mistral).
- Uses a todo runner to execute multiple pipeline tasks in parallel (GPU-aware).
- Logs security + pipeline events for auditability.

## Core principles

- Non-autonomous: no external actions without user intent.
- GPU-first: no silent CPU fallback, explicit `--allow-cpu` only.
- Layered architecture: new capabilities are added as modules and UI layers.
- Security gates: Access Guard + AG-CA + network policy + module integrity.

## Quick start

Automatic setup (system deps + venv + pip):

```bash
python scripts/bootstrap_chappie.py
```

The base bootstrap installs the deterministic runtime and builds the default
Rust chunk/dedup engines. The Transformers/Qwen teaching path is an explicit
extra because it installs GPU-heavy packages:

```bash
python scripts/bootstrap_chappie.py --pip-extra llm
```

On Linux x86_64 the `llm` and `training` extras pin PyTorch to `2.9.1`, the
tested CUDA 12.8 line. This is intentional: the CTranslate2 wheel used by
the default faster-whisper path currently requires the CUDA 12 ABI. Leaving
Torch unbounded can select a CUDA 13 wheel and make a fresh GPU installation
fail at the first transcription.

Bootstrap disables pip's cache by default so a large CUDA/LLM installation
does not silently consume the filesystem twice. Before creating or modifying a
venv it checks free space on the venv and temporary filesystems: 3 GiB for the
base runtime, 10 GiB with `llm`, 12 GiB with `training`, 2 GiB with `llama`,
and 3 GiB with `speech`. Use `--pip-args "--cache-dir /path/to/cache"` only
when that storage is intentional; `--allow-low-disk` is an explicit, unsafe
override for constrained test environments.

Run diagnostics from the selected environment, for example
`.venv/bin/python scripts/diagnostics.py`. `nvidia-smi` visibility and a usable
PyTorch CUDA runtime are reported separately; a warning about visible hardware
with unavailable CUDA blocks GPU-first paths and is not treated as a silent CPU
fallback.

Manual setup:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Optional GPU training environment (CUDA/Unsloth/QLoRA):

```bash
pip install -e ".[training]"
```

The base setup stays suitable for curation, tests, and deterministic pipeline work; install the training extra only in the GPU environment that will run fine-tuning.

Optional llama.cpp backend (tested CPU bundle):

```bash
python scripts/install_llama_cpp.py --variant cpu
pip install -e ".[llama]"
```

The installer pins and verifies the tested release before placing `llama-cli`
and `llama-server` in `.venv/bin`. Use `--variant cuda` only when the host
driver/CUDA runtime is compatible; Chappie does not silently replace a
requested CUDA install with a CPU build. Ollama is not required by the 1.0
runtime and is not used by the standard pipeline.

The CLI status line reports the configured provider together with its local
runtime state. Missing optional modules or a missing `llama-cli`/model are
shown explicitly as unavailable; a configured provider is not presented as an
active model merely because a configuration file names it.

Start Chappie through the single supported runtime launcher. It creates the
two-column tmux view: the CLI is on the left and the live sidebar is on the
right. `scripts/run_chappie.py` is the internal dispatcher and is not a second
user-facing start path.

```bash
python scripts/run_chappie_tmux.py -- --mode cli
```

In CLI, type `start` for the Windows-style start menu.

The dispatcher also exposes these non-interactive modes through the same
launcher: `workflow`, `llm-pipeline`, `rkc`, `rkc-artifacts`, `artifacts`,
`memory-stats`, `memory-query`, `dataset-explorer`, `training-eval`,
`audit-bundle`, `model-registry`, `assistant-builder`, `boost`, `overview`,
`log-report`, and `access-guard-ca`. Run `--help` for the complete option
matrix.

## Main modes

All Chappie runtime modes use the same launcher:
`python scripts/run_chappie_tmux.py -- --mode <mode>`.
The standalone scripts listed below are setup, infrastructure, or internal
helper processes; they are not alternative ways to start the Chappie runtime.

- CLI (standard sidecar):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode cli
  ```
- Workflows (YAML):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode workflow
  ```
- Pipeline Builder (TUI presets + auto-preflight):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode cli
  # then choose the pipeline builder from the start menu
  ```
- Workflow Builder (TUI presets + auto-preflight):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode cli
  # then choose the workflow builder from the start menu
  ```
- Dataset Explorer (coverage/quality/lineage summary, TUI when TTY):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-run-id <run_id>
  python scripts/run_chappie_tmux.py -- --mode dataset-explorer --dataset-explorer-latest 1
  ```
- Connectors (filewatch/chatlog/webhook/web_search/torrent/email):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode cli
  # then use the connector actions from the CLI/pipeline
  ```
  `scripts/connectors.py` is the internal connector implementation. Config:
  `storage/connectors.json`.
- Hub server:
  ```bash
  python scripts/chappie_hub.py
  ```
- Hub client:
  ```bash
  python scripts/hub_client.py --action status --host <hub> --token <token> --cert <cert>
  ```
- Hub pairing (file-based):
  ```bash
  python scripts/hub_pair_device.py --action request --hub-host <hub>
  python scripts/hub_pair_device.py --action approve --request <file>
  python scripts/hub_pair_device.py --action import --cert <file> --apply-host --apply-port
  ```
- LLM Pipeline:
  ```bash
  python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-source data/ --pipeline-auto-verify
  ```
  Auto-batch (large sources):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode llm-pipeline --pipeline-source data/ \
    --pipeline-auto-batch-threshold-gb 5 --pipeline-auto-batch-target-gb 2
  ```
- LLM Interface (deterministic, no model):
  ```bash
  python scripts/run_chappie_tmux.py -- --mode llm-interface --llm-prompt "Status?"
  ```
  Optional knowledge base refresh (docs + code):
  ```bash
  python scripts/kb_refresh.py --docs --code
  ```
- Assistant Wizard:
  ```bash
  python scripts/run_chappie_tmux.py -- --mode cli
  # then choose the Assistant action from the start menu
  ```
- Harvest Wizard (internet search + download + pipeline):
  - In CLI: press `R` or type `harvest`.

## Pipeline defaults and training arguments

- New runs use the safe local `lite` settings default. Opt into the heavier `accuracy-max`, `train-unsloth`, or `train-curriculum` presets explicitly via `--pipeline-preset` or `pipeline_preset_default`; this keeps model downloads and training user-directed.
- Chunking and deduplication use the Rust engines from `rust_tools/` by default. The bootstrap fetches locked Cargo dependencies and builds both release binaries. The Rust chunker uses a deterministic whitespace fallback when no local tokenizer is available; provide `--pipeline-chunk-tokenizer-json` for model-token boundaries. Choose `--pipeline-chunk-engine python` and/or `--pipeline-dedup-engine python` only when explicitly required; if a Rust binary cannot be built, the pipeline records its safe Python fallback in the run report.
- The supported 1.0 workflow assumes that the operator has first selected and sorted the source folder. `--pipeline-auto-verify`/`auto allow` records that intake decision; add `--pipeline-operator-curated` when the selected source set should be eligible for full export without a per-unit review decision. Deterministic provenance, source, encoding, course-meta, and duplicate gates still block unsafe units, and the flag is not an automatic semantic or relevance classifier for an arbitrary raw data dump.
- The Rust bootstrap requires Cargo/Rustc 1.75 or newer and also installs `python3-venv` on apt-based systems; use `--pip-args "--no-index --find-links /path/to/wheels"` for a fully local pip bootstrap.
- `CARGO_TARGET_DIR` is honored consistently by bootstrap, the pipeline, and diagnostics. Diagnostics exits nonzero when a default Rust engine is missing; other optional packages are reported as warnings.
- Supply training script options with `--pipeline-train-arg`. Chappie now rewrites pairs like `--pipeline-train-arg --seed=42` into `--pipeline-train-arg=--seed=42` before parsing, so you can type values that start with `--` without `argparse` complaining; template builders and the CLI/API do the same normalization.
- Use `--pipeline-train-allow-download` when the engine is allowed to pull remote weights, and override the defaults via `pipeline_builder`, `--pipeline-preset`, or  `storage/settings.json`.
- If you point `--pipeline-train-model-id` at a local folder (starting with `/`, `./`, or `storage/`/`models/`), Chappie now checks the path before launching training and aborts early with a clear message if it doesn’t exist.

### Integrated curation and Unsloth training

`custom-llm-lab/data_curator/` is an integrated part of the Chappie source tree. It provides the deeper full-mode curation path: source extraction, provenance-aware chunking, teaching-unit generation, quality review, validation, and export for training. It is not a separate product or repository dependency.

The training path continues from those curated units into GPU-first fine-tuning. Chappie can select `scripts/train_unsloth.py` for Unsloth/QLoRA training, while the deterministic stub and Transformers/Nemo-compatible paths remain available for testing and controlled environments. Quality-gate output may retain `review` rows for inspection, but the pipeline and every shipped trainer accept only explicit `quality_status: accepted` records with non-review provenance; the deprecated wrapper flag cannot override this. Model weights, datasets, run outputs, and caches stay in local runtime storage and are not part of the source release.

## Dataset lineage index

- Every pipeline run now appends a summary line to `storage/dataset_versions.jsonl`, capturing `run_id`, `lineage_id`, dataset hash/size/count, and the path to the recorded snapshot so you can scan lineage history without opening every workspace.
- The Dataset Explorer still hydrates the full `dataset_version.json` from each workspace, but the index lets you cross-reference runs in reporting tools or in reporting tools that only need the metadata.
- Inspect the index interactively with `python scripts/dataset_index.py --latest 5` or filter by `--run-id`/`--lineage-id` to trace a specific run without opening each workspace.
- Use `python scripts/run_model_index.py --latest 5` (or `--run-id`/`--model-id`) to read the run→dataset→model mapping generated per training run.

## Harvest Wizard

The Harvest Wizard guides internet search and downloads, then runs the pipeline.
It supports SearxNG, DuckDuckGo, qBittorrent, qBittorrent CLI, Archie, FTP-Auto, FTP, Veronica, and Gopher search. Access Guard prompts for a passphrase
before any internet feature is used.

Typical flow:
- Define topic mix + keywords.
- Choose search provider (SearxNG, DuckDuckGo, qBittorrent, qBittorrent CLI, Archie, FTP-Auto, FTP, Veronica, or Gopher).
- Download, scan, transcribe, teach, and evaluate.

Outputs land in `storage/pipelines/<run_id>/`.

## LLM Data Pipeline (lite vs full)

- Lite mode: internal scripts only; no external data_curator required.
- Full mode: uses the integrated `custom-llm-lab/data_curator` subtree for deeper curation, provenance, quality gates, and training preparation.
- The complete flow is `source -> extraction -> curation -> teaching units -> validation -> Unsloth/QLoRA or selected training backend`.
- Pipeline builder + preflight help assemble and validate commands.

## Presets and performance

- Use `--pipeline-performance-preset max-performance` for large media runs.
- `--pipeline-progressive` keeps steps queued for throughput on long runs.
- Presets can be validated/bundled with `scripts/template_packager.py` (see Developer Docs).
- Template bundles now include per-template `preview.command` + `preview.steps` so you can preview the dispatcher invocation for each template and inspect the steps/flags that will run; the CLI builder already exposes that in `plans/phase_b.md` and the bundle output.
- Refinement (offline): `scripts/run_refine_local.sh` (Mistral 7B 4bit default).
- Refinement (API): `scripts/run_refine_codex_mini.sh` (requires API key).

Examples:

```bash
# Local sources, no download
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Edge AI Notes" \
  --pipeline-source data/ \
  --pipeline-auto-verify
```

```bash
# Internet search (qBittorrent) + download
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider qbittorrent \
  --qb-url http://localhost:8080 --qb-username <user> --qb-password <pass> \
  --pipeline-allow-torrents --pipeline-download --pipeline-download-search-results \
  --pipeline-auto-verify

# Internet search (DuckDuckGo) without credentials
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider duckduckgo \
  --pipeline-auto-verify

# Internet search (qBittorrent CLI) without WebUI
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider qbittorrent-cli \
  --qb-cli-command "qbt search {term}" \
  --pipeline-allow-torrents \
  --pipeline-auto-verify

# Internet search (FTP directory crawl)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider ftp \
  --ftp-host ftp.example.com \
  --pipeline-auto-verify

# Internet search (FTP auto-discovery)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider ftp-auto \
  --pipeline-auto-verify

# Internet search (Archie index via HTTP)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider archie \
  --archie-url "https://example.com/archie?q={query}" \
  --pipeline-auto-verify

# Internet search (Gopher directory/search)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider gopher \
  --gopher-host gopher.floodgap.com \
  --pipeline-auto-verify

# Internet search (Veronica index over Gopher)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "LLM Harvest" \
  --pipeline-search-term "LLM advanced" \
  --pipeline-search-provider veronica \
  --veronica-host gopher.floodgap.com \
  --veronica-selector "v2/vs" \
  --pipeline-auto-verify
```

Seed hosts (optional, used when no host is provided):
- `storage/settings.json`: `ftp_seed_hosts`, `gopher_seed_hosts`
- CLI: `--ftp-seed-host`, `--gopher-seed-host` (repeatable)
- Module config (per provider): `search_modules` in `storage/settings.json` (each provider has `enabled` + settings).

Archie fallback:
- If `archie_url` is empty, Chappie falls back to web discovery for FTP hosts and uses seed hosts.
- FTP URLs in search results are downloaded during the download step when downloads are enabled.

```bash
# Progressive overlap (default on, disable if needed)
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "Video Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-no-progressive

# Transcribe + OCR + PDF image placeholders
python scripts/run_chappie_tmux.py -- --mode llm-pipeline \
  --pipeline-task "PDF Notes" \
  --pipeline-source media/ \
  --pipeline-auto-verify \
  --pipeline-transcribe --pipeline-transcribe-ocr-pdf \
  --pipeline-transcribe-pdf-images
```

## Large run checklist

- Confirm free disk space before starting.
- Outputs live in `storage/pipelines/<run_id>/`.
- Use `scripts/build_media_denylist.py` for corrupt media.
- Monitor `pipeline_summary.json` and `pipeline_events.jsonl`.
- Cleanup: `python scripts/pipeline_cleanup.py --confirm --keep-last 2 --min-age-hours 24`.

## Troubleshooting quick hits

- PDFs empty: ensure `pdftotext` is installed.
- GPU idle: run `python scripts/diagnostics.py` and verify `nvidia-smi`.
- Full pipeline teaching is deterministic by default. The historical
  Ollama-based extractor is retained only in the private checkout as an
  unsupported archive; it is excluded from the public release and is not a
  Chappie 1.0 prerequisite or supported provider.

Performance preset:
- `--pipeline-performance-preset auto` (auto switches large transcribe runs to per-file output).
- `--pipeline-performance-large-threshold 200` overrides the record threshold.
- Auto denylist (default on): `--pipeline-auto-deny` / disable with `--pipeline-no-auto-deny`.
- Optional: `--pipeline-fast-transcribe-preextract` (parallel ffmpeg audio demux for fast transcribe).
- Optional: `--pipeline-fast-transcribe-preextract-hwaccel cuda` for NVDEC when available.

Teach-LLM refinement:
- Strict excerpt quotes are enforced by default (`--pipeline-teach-llm-require-quote`).
- Control retries with `--pipeline-teach-llm-max-retries 2` and quote length with `--pipeline-teach-llm-quote-min-words 4`.

Teaching-unit audit:
- `python scripts/audit_teaching_units.py --units <units.jsonl> --source-root <sources> --report <audit.json>` reports source coverage, skip reasons, provenance, structural quality, and a deterministic human-review sample; `--manual-review <review.json>` records explicit rubric decisions.
- `python scripts/build_teaching_review_packet.py --input <quality_filtered.jsonl> --output <gold_packet.json>` creates a bounded, pending-only review packet from flagged Units; it never promotes records and records the input SHA-256 in the packet.
- `python scripts/preflight_teaching_review_packet.py --input <packet.json> --records <quality_filtered.jsonl> --report <preflight.json>` creates non-promoting triage metrics against the complete, hash-bound source/unit evidence; without `--records` it reports packet-excerpt risks. It measures source support, source/output coverage, truncation, provenance, quality flags, and duplicate risks and can never unlock a review gate.
- For the complete 1.0 gold packet, use `--limit 220 --accepted-only --stratified --control-count 10 --negative-control-count 10`; this reserves 200 deterministic, quality-accepted real non-control Units plus 10 positive accepted controls and 10 negative review controls. The packet remains pending; the negative control labels must be authored independently and are not inferred by the builder.
- `python scripts/review_teaching_packet.py --input <packet.json> --records <quality_filtered.jsonl> --output <review_a.json> --reviewer reviewer-a --attestation "$CHAPPIE_REVIEW_ATTESTATION_A"` provides an interrupt-safe interactive reviewer; with `--records` it displays the complete, hash-bound source and unit evidence instead of a possibly truncated packet excerpt. The attestation phrase is not written to disk; it binds the checkpoint to one operator session. Use a distinct secret and output file for reviewer B.
- Run the same command with `--reviewer reviewer-b --attestation "$CHAPPIE_REVIEW_ATTESTATION_B"`. Then `python scripts/evaluate_review_agreement.py --packet <gold_packet.json> --records <quality_filtered.jsonl> --review-a <review_a.json> --review-b <review_b.json> --control-gold <control_gold.json> --report <agreement.json> --mode human-gate` verifies exact packet/evidence identity, all packet IDs and evidence prefixes, controls, observed agreement, and Cohen's kappa; completed review items without full evidence remain blocked. This is the required 220-item/200-real-unit/20-control/0.8-kappa semantic gate for the complete 1.0 release. The operator-curated workflow may use this as an explicitly external boundary, but it cannot be presented as complete semantic certification without the gate.
- `python scripts/promote_reviewed_units.py --records <quality_filtered.jsonl> --packet <gold_packet.json> --review-a <review_a.json> --review-b <review_b.json> --control-gold <control_gold.json> --output <training_reviewed.jsonl> --report <promotion.json> [--adjudication <adjudication.json>]` is the fail-closed bridge from a passing two-reviewer gate to a training file. `control_gold.json` is a separately authored, packet-/records-bound label file for every control. The release floor is fixed at 220 packet items, 200 reviewed and accepted real non-control Units, plus 20 controls, with kappa 0.80; it cannot be lowered through CLI/API overrides. On any failure it leaves an existing output untouched and never writes an unreviewed dataset.
- The deterministic builder defaults to 4,000-character source windows and a
  6,000-character extractive output budget. This keeps ordinary long sources
  complete while still routing encoding, noise, duplicate, and semantic-review
  cases to the fail-closed review path; both limits can be overridden explicitly.
- A leading UTF-8 BOM is removed and recorded as normalization metadata. Sources
  containing NUL or replacement characters are quarantined before chunking; the
  builder writes a `*.source-report.json` (or the path passed with
  `--source-report`) instead of silently deleting damaged text. Identical source
  bytes are deduplicated by default; use `--allow-duplicate-sources` only when
  that duplication is intentional and will be reviewed separately.

Automated Teaching-Unit triage:
- The `human-gate` agreement invocation also requires `--control-gold <control_gold.json>`; the final public exporter requires passing handoff-validation and promotion reports before it will stage version `1.0.0`. It then revalidates the manifest and recomputes promotion from the bound files; the reviewed source commit must exactly match the exported commit.
- scripts/llm_review_teaching_packet.py can run a checkpointed local-model review against the full JSONL records. It writes reviewer_kind=automated_llm, human_review_required=true, and promotion=blocked; `--max-input-tokens` rejects oversized prompts before generation instead of risking an avoidable GPU-OOM.
- evaluate_review_agreement.py supports a diagnostics mode and a human-gate mode. Automated agreement is useful evidence but cannot unlock the semantic gate; human-gate requires `--records`, matching packet/JSONL SHA-256 values, `evidence_mode=full_jsonl_record`, independent session attestations, and `reviewer_kind=human_independent` for the submitted reviewer files. These attestations are an operational audit trail, not cryptographic proof of a person's legal identity.

Download cap:
- `--pipeline-download-max-bytes 0` disables the per-file cap (unlimited).
- Default can be set in `storage/settings.json` (`pipeline_defaults.download_max_bytes`).

Pipeline status + resume:
- `pipeline_manifest.json`: persistent state + outputs (checkpointed per step).
- `pipeline_status.json`: current step snapshot for live UI/status.
- `pipeline_summary.json`: written on completion and on failure.
- `pipeline_quality_report.json`: coverage + missing/skipped sources per step.
- Teaching units per source: `teaching_units_by_source/` + `teaching_units_completeness.json` (includes filename mapping).
- Code sources: extract_content handles common code/config files; chunking preserves context via line overlap (tunable via `--pipeline-code-max-lines` / `--pipeline-code-overlap-lines`).
- Auto-resume: if `--pipeline-run-id` points to an existing manifest, Chappie resumes unless `--pipeline-no-auto-resume` is set. Ingest and full export markers are revalidated against input/database/export hashes; stale or empty artifacts are not accepted as completed.

## Performance benchmarking

Run `scripts/pipeline_speed_benchmark.py` against a sizeable media set to confirm that the GPU keeps up:

```bash
python scripts/pipeline_speed_benchmark.py \
  --transcribe-device cuda \
  --allow-cpu \
  --fast-preextract --fast-preextract-hwaccel cuda --fast-preextract-workers 2 \
  --stop-after transcribe
```

The harness builds a ≥1 GiB allowlist (defaulting to `~/Downloads/test_daten_mix/`), applies `--pipeline-progressive`, `--pipeline-auto-deny`, `--pipeline-transcribe-auto-tune`, the `max-performance` preset, and (unless disabled) fast-transcribe pre-extraction, then logs the run to `storage/benchmarks/pipeline_speed.jsonl`. Use `--subset-size`, `--min-bytes`, or `--allowlist-file` to tune which media are exercised.

After the benchmark, inspect `storage/pipelines/<run_id>/pipeline_summary.json` or feed it to the quick tuner:

```bash
python scripts/throughput_tuner.py --summary storage/pipelines/<run_id>/pipeline_summary.json
```

For proactive validation use `scripts/build_media_denylist.py --allowlist storage/bench_allowlist.txt` to detect missing or corrupt containers before kicking off a big run.

## GPU-first behavior

Chappie prefers GPU for LLM and transcription steps. CPU fallback is explicit
via `--allow-cpu`. If GPU is required and not detected, the run warns or fails
instead of silently switching to CPU.

## Internet features and Access Guard

Internet search and downloads require Access Guard. Set or pass a passphrase:

```bash
python scripts/run_chappie_tmux.py -- --set-access-pass
# or via env
export CHAPPIE_ACCESS_PASS="..."
```

Derived mode (no prompt) uses the module fingerprint + device id + CA epoch:

- `access_guard_passphrase_mode=derived` in `storage/settings.json`
- Rekey after authorized changes: `CHAPPIE_ACCESS_REKEY=1`
- On mismatch: fallback to session + localhost-only policy
- Optional: set `access_guard_allow_rekey=true` in `storage/settings.json` to permit rekey without env var.

Recovery tip:
- If Access Guard drops to localhost-only after code changes, re-run with `CHAPPIE_ACCESS_REKEY=1` or enable `access_guard_allow_rekey=true`, then restart Chappie.

AG-CA issues short-lived certs with scopes + trust tracking. Security events are logged in
`storage/logs/security_events.jsonl`.

## Todo runner (max-performance)

Run multiple pipeline tasks efficiently (GPU tasks stay serialized by default):

```bash
python scripts/chappie_todo.py --plan storage/todo/pipeline_todo.json --mode max-performance
```

CLI shortcut: type `to-do` in the main menu.

## Jetson profile

Chappie can apply a Jetson Orin Nano profile automatically and prefers GPU
for all supported steps. Use the prompt at startup or set the profile in
`storage/settings.json`.

Jetson deploy helper (rsync-based):
```
python scripts/jetson_deploy.py --host <JETSON_IP> --user <USER> --print-plan
```
You can also set defaults in `storage/settings.json`:
`jetson_host`, `jetson_user`, `jetson_port`, `jetson_target_root`.
USB/local deploy (no SSH):
```
python scripts/jetson_deploy.py --transport local --target-root /run/media/<user>/USB/chappie --execute
```

## Storage layout (high level)

- `storage/pipelines/<run_id>/` pipeline workspaces
- `storage/pipelines/<run_id>/pipeline_status.json` live status snapshots
- `storage/artifacts/` workflow outputs
- `storage/errors/` fatal error logs
- `storage/diagnostics/` self-diagnostics
- `storage/logs/` human_summary.log + security_events.jsonl
- `storage/todo/` todo plan + todo events/logs
- `storage/llm/knowledge_base.jsonl` deterministic LLM knowledge base

## Chappie in 10 bullets

- GPU-first orchestration for data, pipelines, and training
- Deterministic LLM interface with optional knowledge base
- Secure-by-default network access via Access Guard
- Resumable pipelines with status snapshots and summaries
- CLI with start menu, shortcuts, and layered status UI
- Todo runner for parallel task execution (GPU-aware)
- Workflow engine for repeatable YAML tasks
- Clear storage structure for artifacts, logs, and pipelines
- Jetson deploy helper with SSH or USB/local transport
- Operator-curated workflow with an explicit external semantic boundary; the complete 1.0 release requires independent semantic certification

## Glossary (quick)

- Access Guard: gatekeeper for any network action
- AG-CA: certificate issuer with TTL, trust score, and scopes
- Pipeline: multi-step data curation flow (lite or full)
- Workflow: YAML task flow for repeatable operations
- KB: knowledge base for deterministic LLM answers
- Teaching Units: curated training examples emitted by pipelines
- RKC: reasoning knowledge cache for structured context
- Artifacts: persistent outputs from workflows and runs
- Todo runner: queue executor for pipeline tasks
- LLM Front: UI chat layer, currently disabled by policy

## Safety and legal

- Use only sources you have rights to.
- qBittorrent search is powerful; enable torrents only when appropriate.


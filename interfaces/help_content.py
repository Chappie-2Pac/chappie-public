from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from chappie_core.llm_status import format_llm_status
from interfaces.start_menu import render_start_menu
from interfaces.ui_theme import style, xbox_title, ANSI_GREEN


@dataclass(frozen=True)
class HelpTopic:
    letter: str
    command: str
    title: Dict[str, str]
    short: Dict[str, str]
    detail: Dict[str, str]
    aliases: List[str] = field(default_factory=list)


def _normalize_language(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered.startswith("de"):
        return "de"
    if lowered.startswith("en"):
        return "en"
    return "en"


def render_onboarding(language: str = "en") -> str:
    lang = _normalize_language(language)
    if lang == "de":
        lines = [
            "CHAPPIE ONBOARDING (Kurz)",
            "",
            "1) Startmenue: tippe `start` fuer die Windows-Style Navigation.",
            "2) Pipeline Builder (TUI): `pipeline-builder` (oder Startmenue -> Daten & Kuratierung).",
            "3) Workflow Builder (TUI): `workflow-builder` (oder Startmenue -> Daten & Kuratierung).",
            "4) Connectors: `connectors` (filewatch/chatlog/webhook/web_search/torrent/email).",
            "5) Pipeline starten: `run_chappie.py --mode llm-pipeline --pipeline-source <pfad>`.",
            "6) Bei Crash: `continue` oder `run_chappie_continue.py`.",
            "7) Sync nach Run: `sync-after-run` (wartet und kopiert chappie-work -> chappie).",
            "8) Hub Client: `hub-client` (Status/Jobs vom Hub).",
            "",
            "Tipp:",
            "- `help` zeigt alle Buchstaben-Shortcuts.",
            "- `tasks` listet Hintergrund-Jobs (`task info <id>` + `task attach <id>`).",
            "- Kurzbefehle: `/scan`, `/transcribe`, `/verify`, `/teach`, `/train`, `/status`.",
        ]
    else:
        lines = [
            "CHAPPIE ONBOARDING (Short)",
            "",
            "1) Start menu: type `start` for the Windows-style navigation.",
            "2) Pipeline builder (TUI): `pipeline-builder` (or Start menu -> Data & Curation).",
            "3) Workflow builder (TUI): `workflow-builder` (or Start menu -> Data & Curation).",
            "4) Connectors: `connectors` (filewatch/chatlog/webhook/web_search/torrent/email).",
            "5) Run pipeline: `run_chappie.py --mode llm-pipeline --pipeline-source <path>`.",
            "6) After crash: `continue` or `run_chappie_continue.py`.",
            "7) Sync after run: `sync-after-run` (waits and copies chappie-work -> chappie).",
            "8) Hub client: `hub-client` (fetch status/jobs from hub).",
            "",
            "Tip:",
            "- `help` shows all letter shortcuts.",
            "- `tasks` lists background jobs (`task info <id>` + `task attach <id>`).",
            "- Short commands: `/scan`, `/transcribe`, `/verify`, `/teach`, `/train`, `/status`.",
        ]
    return "\n".join(lines)

HELP_TOPICS: List[HelpTopic] = [
    HelpTopic(
        letter="A",
        command="analyze",
        title={
            "de": "Analyse und klare Antworten",
            "en": "Analysis and clear answers",
        },
        short={
            "de": "Freie Anweisung tippen, Chappie liefert Plan, Schritte, Artefakte.",
            "en": "Type any instruction, Chappie returns plan, steps, artifacts.",
        },
        detail={
            "de": "\n".join(
                [
                    "A) ANALYZE",
                    "",
                    "Zweck:",
                    "- Stelle eine klare Aufgabe in Alltagssprache.",
                    "- Chappie antwortet strukturiert und nachvollziehbar.",
                    "",
                    "Typische Eingaben:",
                    "- \"Analysiere das Projekt und fasse die Module zusammen.\"",
                    "- \"Vergleiche Modul X und Y und nenne Risiken.\"",
                    "- \"Erstelle eine Checkliste fuer einen neuen Workflow.\"",
                    "",
                    "Erwartete Ausgaben:",
                    "- execution_plan (Plan mit Schritten)",
                    "- execution_summary (kurze Zusammenfassung)",
                    "- optionale Artefakte in storage/artifacts",
                    "",
                    "Fuer LLMs (Template):",
                    "1) Ziel als 1 Satz nennen.",
                    "2) Fehlende Infos als Fragen listen.",
                    "3) Dann einen klaren Auftrag an Chappie formulieren.",
                    "",
                    "Tipp:",
                    "- Wenn du nicht weisst, wo du anfangen sollst: frag nach einer",
                    "  Minimalversion oder nach einem 3-Schritte-Vorgehen.",
                ]
            ),
            "en": "\n".join(
                [
                    "A) ANALYZE",
                    "",
                    "Purpose:",
                    "- Ask a clear task in plain language.",
                    "- Chappie replies with a structured, traceable answer.",
                    "",
                    "Typical inputs:",
                    "- \"Analyze the project and summarize the modules.\"",
                    "- \"Compare module X vs Y and list risks.\"",
                    "- \"Create a checklist for a new workflow.\"",
                    "",
                    "Expected outputs:",
                    "- execution_plan (step plan)",
                    "- execution_summary (short summary)",
                    "- optional artifacts in storage/artifacts",
                    "",
                    "For LLMs (template):",
                    "1) State the goal in 1 sentence.",
                    "2) List missing info as questions.",
                    "3) Then send a clear instruction to Chappie.",
                    "",
                    "Tip:",
                    "- If unsure, ask for a minimal version or a 3-step approach.",
                ]
            ),
        },
        aliases=["analysis", "analyse"],
    ),
    HelpTopic(
        letter="B",
        command="workflow",
        title={
            "de": "Workflows (YAML Runner)",
            "en": "Workflows (YAML Runner)",
        },
        short={
            "de": "Vordefinierte YAML-Workflows ausfuehren.",
            "en": "Run predefined YAML workflows.",
        },
        detail={
            "de": "\n".join(
                [
                    "B) WORKFLOW",
                    "",
                    "Zweck:",
                    "- Wiederholbare Ablaufe aus YAML-Dateien starten.",
                    "",
                    "Beispiele:",
                    "- python scripts/run_chappie.py --mode workflow",
                    "- python scripts/run_chappie.py --mode workflow --workflow-path workflows/examples/01_self_inspection.yaml",
                    "- python scripts/run_chappie.py --mode workflow --workflow-id module_documentation",
                    "",
                    "LLM-Workflow:",
                    "- workflows/examples/04_llm_summary.yaml (benoetigt LLM-Config)",
                    "",
                    "Ausgaben:",
                    "- Markdown-Artefakte im Workflow-Ordner",
                    "- Registry in storage/artifacts/workflow_versions.json",
                    "",
                    "Fuer LLMs:",
                    "- Waehl einen Workflow, setze Pfade, pruefe constraints.",
                    "- Verwende --workflow-validate-only fuer schnelle Checks.",
                    "- Der CLI-Menuepunkt B ueberspringt experimentelle LLM-Workflows;",
                    "  teste diese explizit mit --workflow-id llm_summary.",
                ]
            ),
            "en": "\n".join(
                [
                    "B) WORKFLOW",
                    "",
                    "Purpose:",
                    "- Run repeatable pipelines defined in YAML.",
                    "",
                    "Examples:",
                    "- python scripts/run_chappie.py --mode workflow",
                    "- python scripts/run_chappie.py --mode workflow --workflow-path workflows/examples/01_self_inspection.yaml",
                    "- python scripts/run_chappie.py --mode workflow --workflow-id module_documentation",
                    "",
                    "LLM workflow:",
                    "- workflows/examples/04_llm_summary.yaml (requires LLM config)",
                    "",
                    "Outputs:",
                    "- Markdown artifacts in the workflow output folder",
                    "- Registry in storage/artifacts/workflow_versions.json",
                    "",
                    "For LLMs:",
                    "- Pick a workflow, set paths, validate constraints.",
                    "- Use --workflow-validate-only for quick checks.",
                    "- CLI menu B skips experimental LLM workflows; test them explicitly",
                    "  with --workflow-id llm_summary.",
                ]
            ),
        },
        aliases=["wf", "workflows"],
    ),
    HelpTopic(
        letter="C",
        command="pipeline",
        title={
            "de": "LLM Datenpipeline",
            "en": "LLM Data Pipeline",
        },
        short={
            "de": "Kuratiert Daten, erstellt Teaching-Units, optional Training.",
            "en": "Curate data, build teaching units, optional training.",
        },
        detail={
            "de": "\n".join(
                [
                    "C) PIPELINE",
                    "",
                    "Zweck:",
                    "- Daten sammeln, reinigen, Teaching-Units bauen.",
                    "",
                    "Minimal (Lite-Mode):",
                    "- python scripts/run_chappie.py --mode llm-pipeline --pipeline-task \"Notes\" --pipeline-source data/ --pipeline-auto-verify",
                    "- Full-Training nach eigener Quellenkuration: --pipeline-auto-verify --pipeline-operator-curated (deterministische Unit-Gates bleiben aktiv; keine semantische Human-Review-Behauptung)",
                    "- Semantisch geprüfte Units erst nach dem human-gate mit scripts/promote_reviewed_units.py separat promoten; bei Fehlern bleibt die Ausgabe gesperrt.",
                    "- Gold-Packet: scripts/build_teaching_review_packet.py --accepted-only --control-count 10 --negative-control-count 10 --limit 220; danach zwei getrennte Human-Reviews mit --attestation.",
                    "- Preset: --pipeline-preset standard-full|accuracy-high|accuracy-max|train-curriculum|train-unsloth (repeatable/comma-separated)",
                    "",
                    "Mit Transkription + OCR:",
                    "- --pipeline-transcribe --pipeline-transcribe-ocr-pdf",
                    "- Qualitaet: --pipeline-transcribe-quality-preset max-accuracy|high-accuracy|balanced",
                    "- Optional: --pipeline-transcribe-prefer-subtitles",
                    "- Optional: --pipeline-transcribe-subtitle-policy require|prefer|off",
                    "- Optional: --pipeline-transcribe-subtitle-quality-check",
                    "- Optional: --pipeline-transcribe-subtitle-min-chars 200",
                    "- Optional: --pipeline-transcribe-subtitle-audit --pipeline-transcribe-subtitle-audit-threshold 0.85",
                    "- Optional: --pipeline-transcribe-subtitle-audit-fallback (Audit -> ASR Fallback)",
                    "- Optional: --pipeline-transcribe-subtitle-missing-path <path>",
                    "- Optional: --pipeline-transcribe-ocr-policy fallback|heuristic|force|off",
                    "- Optional: --pipeline-transcribe-language-order de,en",
                    "- Optional: --pipeline-scan-language-map '{\"de\":[\"de\",\"deu\"],\"en\":[\"en\",\"eng\"]}'",
                    "- Optional: --pipeline-scan-language de --pipeline-scan-language en",
                    "- Optional: --pipeline-scan-language-include-unknown",
                    "",
                    "Performance (große Runs):",
                    "- --pipeline-performance-preset auto (auto: per-file Transcribe-Ausgabe)",
                    "- Optional: --pipeline-transcribe-faster-whisper-batch-size 8",
                    "- Default: faster-whisper compute_type float32 (GPU stabil).",
                    "- Default: Rust-Engines (Fallback Python wenn Binary fehlt).",
                    "- Override: --pipeline-chunk-engine python --pipeline-dedup-engine python",
                    "- Optional: --pipeline-chunk-tokenizer-json /pfad/tokenizer.json (Rust Chunking)",
                    "- Optional: --pipeline-parquet-mirror --pipeline-parquet-dir <dir>",
                    "- Auto: --pipeline-auto-deny (ffprobe-basierte Denylist fuer fehlerhafte MP4s pro Run)",
                    "- Disable: --pipeline-no-auto-deny (Auto-Denylist aus)",
                    "- Auto: --pipeline-transcribe-auto-tune (GPU-aware faster-whisper-Optimierung fuer Durchsatz)",
                    "- Optional: --pipeline-fast-transcribe-preextract (ffmpeg Audio-Demux parallel vor Fast-Transcribe)",
                    "- Optional: --pipeline-fast-transcribe-preextract-hwaccel cuda --pipeline-fast-transcribe-preextract-workers 2",
                    "- Auto-Batch (grosse lokale Quellen): --pipeline-auto-batch-threshold-gb 5 --pipeline-auto-batch-target-gb 2",
                    "- Disable: --pipeline-no-auto-batch",
                    "",
                    "LLM-Refinement + Curriculum:",
                    "- --pipeline-teach-llm --pipeline-teach-llm-quantization 4bit --pipeline-curriculum",
                    "- Optional: --pipeline-teach-llm-max-output-chars 4000",
                    "- Optional: --pipeline-teach-llm-require-quote --pipeline-teach-llm-max-retries 2",
                    "",
                    "Outputs:",
                    "- storage/pipelines/<run_id>/ (manifest, teaching units, reports)",
                    "",
                    "Runtime:",
                    "- `--pipeline-step` ist wiederholbar und fuehrt exakt die genannten Schritte aus; bei einem neuen Lauf Voraussetzungen (z.B. build vor extract) mitangeben oder `--pipeline-resume` nutzen.",
                    "- `skip_step` beendet den aktuellen Pipeline-Schritt und springt zum naechsten.",
                    "",
                    "Fuer LLMs:",
                    "- Frage nach Quelle(n), Ziel, Sprache, Groesse, OCR ja/nein.",
                    "- Dann baue die Pipeline-Flags daraus zusammen.",
                ]
            ),
            "en": "\n".join(
                [
                    "C) PIPELINE",
                    "",
                    "Purpose:",
                    "- Collect, clean, and build teaching units for training.",
                    "",
                    "Minimal (lite mode):",
                    "- python scripts/run_chappie.py --mode llm-pipeline --pipeline-task \"Notes\" --pipeline-source data/ --pipeline-auto-verify",
                    "- Full training after operator source curation: --pipeline-auto-verify --pipeline-operator-curated (deterministic unit gates remain active; no semantic human-review claim)",
                    "- Promote semantically reviewed units only after the human gate with scripts/promote_reviewed_units.py; failures remain blocked.",
                    "- Gold packet: scripts/build_teaching_review_packet.py --accepted-only --control-count 10 --negative-control-count 10 --limit 220; then run two separate human reviews with --attestation.",
                    "- Preset: --pipeline-preset standard-full|accuracy-high|accuracy-max|train-curriculum|train-unsloth (repeatable/comma-separated)",
                    "",
                    "With transcription + OCR:",
                    "- --pipeline-transcribe --pipeline-transcribe-ocr-pdf",
                    "- Quality: --pipeline-transcribe-quality-preset max-accuracy|high-accuracy|balanced",
                    "- Optional: --pipeline-transcribe-prefer-subtitles",
                    "- Optional: --pipeline-transcribe-subtitle-policy require|prefer|off",
                    "- Optional: --pipeline-transcribe-subtitle-quality-check",
                    "- Optional: --pipeline-transcribe-subtitle-min-chars 200",
                    "- Optional: --pipeline-transcribe-subtitle-audit --pipeline-transcribe-subtitle-audit-threshold 0.85",
                    "- Optional: --pipeline-transcribe-subtitle-audit-fallback (audit -> ASR fallback)",
                    "- Optional: --pipeline-transcribe-subtitle-missing-path <path>",
                    "- Optional: --pipeline-transcribe-ocr-policy fallback|heuristic|force|off",
                    "- Optional: --pipeline-transcribe-language-order de,en",
                    "- Optional: --pipeline-scan-language-map '{\"de\":[\"de\",\"deu\"],\"en\":[\"en\",\"eng\"]}'",
                    "- Optional: --pipeline-scan-language de --pipeline-scan-language en",
                    "- Optional: --pipeline-scan-language-include-unknown",
                    "",
                    "Performance (large runs):",
                    "- --pipeline-performance-preset auto (auto: per-file transcribe output)",
                    "- Optional: --pipeline-transcribe-faster-whisper-batch-size 8",
                    "- Default: faster-whisper compute_type float32 (GPU stable).",
                    "- Default: rust engines (fallback to python if binary missing).",
                    "- Override: --pipeline-chunk-engine python --pipeline-dedup-engine python",
                    "- Optional: --pipeline-chunk-tokenizer-json /path/to/tokenizer.json (rust chunking)",
                    "- Optional: --pipeline-parquet-mirror --pipeline-parquet-dir <dir>",
                    "- Auto: --pipeline-auto-deny (ffprobe-based denylist for corrupt MP4s each run)",
                    "- Disable: --pipeline-no-auto-deny (turn off auto denylist)",
                    "- Auto: --pipeline-transcribe-auto-tune (GPU-aware faster-whisper tuning for throughput)",
                    "- Optional: --pipeline-fast-transcribe-preextract (parallel ffmpeg audio demux before fast transcribe)",
                    "- Optional: --pipeline-fast-transcribe-preextract-hwaccel cuda --pipeline-fast-transcribe-preextract-workers 2",
                    "- Auto-batch (large local sources): --pipeline-auto-batch-threshold-gb 5 --pipeline-auto-batch-target-gb 2",
                    "- Disable: --pipeline-no-auto-batch",
                    "",
                    "LLM refinement + curriculum:",
                    "- --pipeline-teach-llm --pipeline-teach-llm-quantization 4bit --pipeline-curriculum",
                    "- Optional: --pipeline-teach-llm-max-output-chars 4000",
                    "- Optional: --pipeline-teach-llm-require-quote --pipeline-teach-llm-max-retries 2",
                    "",
                    "Outputs:",
                    "- storage/pipelines/<run_id>/ (manifest, teaching units, reports)",
                    "",
                    "Runtime:",
                    "- `--pipeline-step` is repeatable and runs exactly the listed steps; on a fresh run include prerequisites (for example build before extract) or use `--pipeline-resume`.",
                    "- `skip_step` ends the current pipeline step and moves to the next.",
                    "",
                    "For LLMs:",
                    "- Ask for sources, goal, language, size, OCR yes/no.",
                    "- Then compose the pipeline flags accordingly.",
                ]
            ),
        },
        aliases=["llm-pipeline", "data"],
    ),
    HelpTopic(
        letter="Y",
        command="pipeline-builder",
        title={
            "de": "Pipeline Builder (TUI)",
            "en": "Pipeline Builder (TUI)",
        },
        short={
            "de": "Interaktive Pipeline-Presets + Auto-Preflight.",
            "en": "Interactive pipeline presets + auto preflight.",
        },
        detail={
            "de": "\n".join(
                [
                    "Y) PIPELINE BUILDER",
                    "",
                    "Zweck:",
                    "- Interaktiver TUI-Builder fuer Pipeline-Presets.",
                    "",
                    "Start:",
                    "- pipeline-builder",
                    "",
                    "Ablauf:",
                    "- Preset waehlen, Quellen/Keywords setzen, Features togglen.",
                    "- Auto-Preflight prueft Basics (ohne Netz checks per Default).",
                    "- Optional: Pipeline direkt starten.",
                ]
            ),
            "en": "\n".join(
                [
                    "Y) PIPELINE BUILDER",
                    "",
                    "Purpose:",
                    "- Interactive TUI builder for pipeline presets.",
                    "",
                    "Start:",
                    "- pipeline-builder",
                    "",
                    "Flow:",
                    "- Pick a preset, set sources/terms, toggle features.",
                    "- Auto-preflight checks basics (no network reachability by default).",
                    "- Optionally run the pipeline right away.",
                ]
            ),
        },
        aliases=["pipeline_builder", "pipebuilder"],
    ),
    HelpTopic(
        letter="W",
        command="workflow-builder",
        title={
            "de": "Workflow Builder (TUI)",
            "en": "Workflow Builder (TUI)",
        },
        short={
            "de": "YAML-Workflows auswaehlen + validieren.",
            "en": "Select and validate YAML workflows.",
        },
        detail={
            "de": "\n".join(
                [
                    "W) WORKFLOW BUILDER",
                    "",
                    "Zweck:",
                    "- Interaktiver Builder fuer YAML-Workflows.",
                    "",
                    "Start:",
                    "- workflow-builder",
                    "",
                    "Ablauf:",
                    "- Workflow auswaehlen, Auto-Preflight (Validate-only).",
                    "- Optional: Workflow direkt starten.",
                ]
            ),
            "en": "\n".join(
                [
                    "W) WORKFLOW BUILDER",
                    "",
                    "Purpose:",
                    "- Interactive builder for YAML workflows.",
                    "",
                    "Start:",
                    "- workflow-builder",
                    "",
                    "Flow:",
                    "- Select workflow, auto-preflight (validate-only).",
                    "- Optionally run the workflow right away.",
                ]
            ),
        },
        aliases=["workflow_builder", "wf-builder"],
    ),
    HelpTopic(
        letter="O",
        command="connectors",
        title={
            "de": "Connectors",
            "en": "Connectors",
        },
        short={
            "de": "Datei-/Netz-Connectoren starten.",
            "en": "Run file/network connectors.",
        },
        detail={
            "de": "\n".join(
                [
                    "O) CONNECTORS",
                    "",
                    "Zweck:",
                    "- Connector-Library fuer Datei/Netz-Quellen.",
                    "",
                    "Start:",
                    "- connectors --list",
                    "- connectors --connector filewatch --execute",
                    "",
                    "Config:",
                    "- storage/connectors.json (Connector-Namen -> Config).",
                    "",
                    "Hinweis:",
                    "- Netzwerk-Connectoren brauchen Access Guard + Network Policy.",
                ]
            ),
            "en": "\n".join(
                [
                    "O) CONNECTORS",
                    "",
                    "Purpose:",
                    "- Connector library for file/network sources.",
                    "",
                    "Start:",
                    "- connectors --list",
                    "- connectors --connector filewatch --execute",
                    "",
                    "Config:",
                    "- storage/connectors.json (connector name -> config).",
                    "",
                    "Note:",
                    "- Network connectors require Access Guard + Network Policy.",
                ]
            ),
        },
        aliases=["connector"],
    ),
    HelpTopic(
        letter="V",
        command="hub",
        title={
            "de": "Hub (Multi-Device)",
            "en": "Hub (Multi-Device)",
        },
        short={
            "de": "Hub Server/Client + Zertifikats-Pairing.",
            "en": "Hub server/client + cert pairing.",
        },
        detail={
            "de": "\n".join(
                [
                    "V) HUB",
                    "",
                    "Zweck:",
                    "- Multi-Device Hub mit Access Guard Zertifikaten.",
                    "",
                    "Server starten:",
                    "- hub (CLI) oder python scripts/chappie_hub.py",
                    "",
                    "Client Beispiele:",
                    "- python scripts/hub_client.py --action status --host <hub> --token <token> --cert <cert>",
                    "- python scripts/hub_client.py --action jobs --limit 50",
                    "- python scripts/hub_client.py --action run --execute -- --pipeline-source data/",
                    "",
                    "Pairing (Datei-basiert):",
                    "- Device: python scripts/hub_pair_device.py --action request --hub-host <hub>",
                    "- Hub:    python scripts/hub_pair_device.py --action approve --request <file>",
                    "- Device: python scripts/hub_pair_device.py --action import --cert <file> --apply-host --apply-port",
                    "",
                    "Hinweis:",
                    "- Network Policy muss Hub-Host/Port erlauben.",
                    "- Hub verlangt Token + Access Guard Cert fuer Endpunkte (ausser /health).",
                ]
            ),
            "en": "\n".join(
                [
                    "V) HUB",
                    "",
                    "Purpose:",
                    "- Multi-device hub with Access Guard certificates.",
                    "",
                    "Start server:",
                    "- hub (CLI) or python scripts/chappie_hub.py",
                    "",
                    "Client examples:",
                    "- python scripts/hub_client.py --action status --host <hub> --token <token> --cert <cert>",
                    "- python scripts/hub_client.py --action jobs --limit 50",
                    "- python scripts/hub_client.py --action run --execute -- --pipeline-source data/",
                    "",
                    "Pairing (file-based):",
                    "- Device: python scripts/hub_pair_device.py --action request --hub-host <hub>",
                    "- Hub:    python scripts/hub_pair_device.py --action approve --request <file>",
                    "- Device: python scripts/hub_pair_device.py --action import --cert <file> --apply-host --apply-port",
                    "",
                    "Notes:",
                    "- Network policy must allow hub host/port.",
                    "- Hub requires token + Access Guard cert for endpoints (except /health).",
                ]
            ),
        },
        aliases=["hub-server", "hub-client", "hub-pair"],
    ),
    HelpTopic(
        letter="D",
        command="memory",
        title={
            "de": "Memory (STM/MTM/LTM)",
            "en": "Memory (STM/MTM/LTM)",
        },
        short={
            "de": "Memory-Status und Suche in gespeicherten Records.",
            "en": "Memory status and search in stored records.",
        },
        detail={
            "de": "\n".join(
                [
                    "D) MEMORY",
                    "",
                    "Zweck:",
                    "- Einblick in gespeicherte Memory-Records.",
                    "",
                    "Beispiele:",
                    "- python scripts/run_chappie.py --mode memory-stats",
                    "- python scripts/run_chappie.py --mode memory-query --memory-text \"Jetson\"",
                    "- python scripts/run_chappie.py --mode memory-query --memory-level ltm --memory-show-content",
                    "",
                    "Hinweis:",
                    "- Persistence wird ueber config.memory_policy gesteuert.",
                    "",
                    "Fuer LLMs:",
                    "- Stelle eine konkrete Suchanfrage (kurze Keywords).",
                    "- Gib an, ob LTM oder alle Level relevant sind.",
                ]
            ),
            "en": "\n".join(
                [
                    "D) MEMORY",
                    "",
                    "Purpose:",
                    "- Inspect stored memory records.",
                    "",
                    "Examples:",
                    "- python scripts/run_chappie.py --mode memory-stats",
                    "- python scripts/run_chappie.py --mode memory-query --memory-text \"Jetson\"",
                    "- python scripts/run_chappie.py --mode memory-query --memory-level ltm --memory-show-content",
                    "",
                    "Note:",
                    "- Persistence is controlled by config.memory_policy.",
                    "",
                    "For LLMs:",
                    "- Use short, specific search keywords.",
                    "- Specify whether LTM-only or all levels are relevant.",
                ]
            ),
        },
        aliases=["mem"],
    ),
    HelpTopic(
        letter="E",
        command="artifacts",
        title={
            "de": "Artefakte",
            "en": "Artifacts",
        },
        short={
            "de": "Ergebnisse finden (JSON/Markdown) und Versionen ansehen.",
            "en": "Locate outputs (JSON/Markdown) and view versions.",
        },
        detail={
            "de": "\n".join(
                [
                    "E) ARTIFACTS",
                    "",
                    "Zweck:",
                    "- Ergebnisse finden, die Chappie erzeugt hat.",
                    "",
                    "Beispiele:",
                    "- python scripts/run_chappie.py --mode artifacts",
                    "- python scripts/run_chappie.py --mode artifacts --artifact-type rkc_curation_report",
                    "- python scripts/run_chappie.py --mode audit-bundle --audit-bundle-run-id <run_id>",
                    "- python scripts/dataset_explorer.py --run-id <run_id>",
                    "",
                    "Versionen:",
                    "- storage/artifacts/workflow_versions.json",
                    "",
                    "Fuer LLMs:",
                    "- Frag nach dem Artefakt-Typ und dem Ursprung (workflow id).",
                    "- Dann filtere gezielt mit --artifact-type/--artifact-source.",
                ]
            ),
            "en": "\n".join(
                [
                    "E) ARTIFACTS",
                    "",
                    "Purpose:",
                    "- Locate outputs generated by Chappie.",
                    "",
                    "Examples:",
                    "- python scripts/run_chappie.py --mode artifacts",
                    "- python scripts/run_chappie.py --mode artifacts --artifact-type rkc_curation_report",
                    "- python scripts/run_chappie.py --mode audit-bundle --audit-bundle-run-id <run_id>",
                    "- python scripts/dataset_explorer.py --run-id <run_id>",
                    "",
                    "Versions:",
                    "- storage/artifacts/workflow_versions.json",
                    "",
                    "For LLMs:",
                    "- Ask for artifact type and source (workflow id).",
                    "- Filter with --artifact-type/--artifact-source.",
                ]
            ),
        },
        aliases=["artifact", "outputs"],
    ),
    HelpTopic(
        letter="F",
        command="assistant",
        title={
            "de": "Assistant Wizard",
            "en": "Assistant Wizard",
        },
        short={
            "de": "Interaktiver Wizard fuer schnelle Pipelines.",
            "en": "Interactive wizard for quick pipelines.",
        },
        detail={
            "de": "\n".join(
                [
                    "F) ASSISTANT",
                    "",
                    "Zweck:",
                    "- Ein Wizard fuehrt dich durch Datenkuration.",
                    "",
                    "Starten:",
                    "- Im CLI: assistant",
                    "- Direkt: python scripts/chappie_assistant.py",
                    "",
                    "Typische Nutzung:",
                    "- Downloads kuratieren",
                    "- OCR/Transkription aktivieren",
                    "",
                    "Wizard-Extras:",
                    "- Empfehlungen aus Selfdiagnostics",
                    "- Hilfe-Texte fuer komplexe Optionen",
                    "",
                    "Fuer LLMs:",
                    "- Wenn ein Nutzer 'mach das fuer mich' sagt,",
                    "  schlage den Assistant-Wizard vor.",
                ]
            ),
            "en": "\n".join(
                [
                    "F) ASSISTANT",
                    "",
                    "Purpose:",
                    "- Wizard that guides data curation.",
                    "",
                    "Start:",
                    "- In CLI: assistant",
                    "- Direct: python scripts/chappie_assistant.py",
                    "",
                    "Typical usage:",
                    "- Curate Downloads",
                    "- Enable OCR/transcription",
                    "",
                    "Wizard extras:",
                    "- Recommendations from self diagnostics",
                    "- Help texts for complex options",
                    "",
                    "For LLMs:",
                    "- If the user says 'do it for me',",
                    "  suggest the assistant wizard.",
                ]
            ),
        },
        aliases=["wizard", "guide"],
    ),
    HelpTopic(
        letter="R",
        command="harvest",
        title={
            "de": "Harvest Wizard",
            "en": "Harvest Wizard",
        },
        short={
            "de": "Internet-Suche + Download + Pipeline (Searx/DuckDuckGo/qBittorrent/Archie/FTP-Auto/FTP/Veronica/Gopher).",
            "en": "Internet search + download + pipeline (Searx/DuckDuckGo/qBittorrent/Archie/FTP-Auto/FTP/Veronica/Gopher).",
        },
        detail={
            "de": "\n".join(
                [
                    "R) HARVEST",
                    "",
                    "Zweck:",
                    "- Neue Inhalte automatisch suchen, laden und kuratieren.",
                    "- Themenmix + Keywords definieren.",
                    "- Optional RKC Gate fuer Teaching-Units.",
                    "",
                    "Starten:",
                    "- Im CLI: R oder harvest",
                    "",
                    "Voraussetzungen:",
                    "- Search Provider (SearxNG, DuckDuckGo, qBittorrent, Archie, FTP-Auto, FTP, Veronica oder Gopher).",
                    "- Access Guard fragt Passphrase.",
                    "",
                    "Outputs:",
                    "- storage/pipelines/<run_id>/",
                    "",
                    "Tipp:",
                    "- Kombiniere Oberthemen + Unterthemen (z.B. LLM + Jetson + ASR).",
                ]
            ),
            "en": "\n".join(
                [
                    "R) HARVEST",
                    "",
                    "Purpose:",
                    "- Automatically search, download, and curate new sources.",
                    "- Define topic mixes + keywords.",
                    "- Optional RKC gate for teaching units.",
                    "",
                    "Start:",
                    "- In CLI: R or harvest",
                    "",
                    "Prerequisites:",
                    "- Search provider (SearxNG, DuckDuckGo, qBittorrent, Archie, FTP-Auto, FTP, Veronica, or Gopher).",
                    "- Access guard prompts for passphrase.",
                    "",
                    "Outputs:",
                    "- storage/pipelines/<run_id>/",
                    "",
                    "Tip:",
                    "- Mix broad + narrow terms (e.g. LLM + Jetson + ASR).",
                ]
            ),
        },
        aliases=["harvest_wizard", "harvest-wizard", "ernte"],
    ),
    HelpTopic(
        letter="G",
        command="builder",
        title={
            "de": "Assistant Builder Loop",
            "en": "Assistant Builder Loop",
        },
        short={
            "de": "Spec-driven Pipeline fuer Assistants.",
            "en": "Spec-driven pipeline for assistants.",
        },
        detail={
            "de": "\n".join(
                [
                    "G) BUILDER",
                    "",
                    "Zweck:",
                    "- JSON-Specs steuern eine komplette Builder-Pipeline.",
                    "",
                    "Beispiele:",
                    "- python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --print-summary",
                    "- Loop: python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --iterations 3 --sleep 60",
                    "- python scripts/run_chappie.py --mode assistant-builder --assistant-spec assistants/assistant_builder/assistant_spec.json",
                    "",
                    "Outputs:",
                    "- Pipeline-Summary und Registry-Updates",
                    "",
                    "Fuer LLMs:",
                    "- Wenn ein fester Prozess benoetigt wird,",
                    "  baue eine Spec statt ad-hoc Aufrufe.",
                ]
            ),
            "en": "\n".join(
                [
                    "G) BUILDER",
                    "",
                    "Purpose:",
                    "- JSON specs drive a full assistant builder pipeline.",
                    "",
                    "Examples:",
                    "- python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --print-summary",
                    "- Loop: python scripts/assistant_builder.py --spec assistants/assistant_builder/assistant_spec.json --iterations 3 --sleep 60",
                    "- python scripts/run_chappie.py --mode assistant-builder --assistant-spec assistants/assistant_builder/assistant_spec.json",
                    "",
                    "Outputs:",
                    "- Pipeline summary and registry updates",
                    "",
                    "For LLMs:",
                    "- If you need a repeatable process,",
                    "  build a spec instead of ad-hoc calls.",
                ]
            ),
        },
        aliases=["assistant-builder", "spec"],
    ),
    HelpTopic(
        letter="H",
        command="settings",
        title={
            "de": "Einstellungen",
            "en": "Settings",
        },
        short={
            "de": "Verhalten, Faehigkeiten, Features, Advanced Mode.",
            "en": "Behavior, capabilities, features, advanced mode.",
        },
        detail={
            "de": "\n".join(
                [
                    "H) SETTINGS",
                    "",
                    "Zweck:",
                    "- Systemweite Grundeinstellungen verwalten.",
                    "",
                    "Starten:",
                    "- Im CLI: settings (oder s)",
                    "",
                    "Basis-Optionen:",
                    "- Verhalten: Sprache, Modellsprachen, Auto-Boost, Reasoning-Mode",
                    "- Faehigkeiten: Orchestrator, Memory-Summary, Tool-Calls, History-Limit",
                    "- Features: Internet-Suche, Search Provider, Auto-Start, LLM Doctor",
                    "- Runs/Workflows: Default-Profile fuer Workflow/Pipeline Runs",
                    "- UI: Sidebar-Modus (inline/sidecar/off) + Sidebar-State-Pfad",
                    "- Sidecar-Viewer: scripts/sidebar_viewer.py [--gui] (tmux: scripts/run_chappie_tmux.py)",
                    "- Advanced Mode: schaltet erweiterte Optionen frei",
                    "",
                    "Datei:",
                    "- storage/settings.json",
                    "",
                    "Fuer LLMs:",
                    "- Wenn Nutzer eine Sprache will, zuerst settings anpassen.",
                ]
            ),
            "en": "\n".join(
                [
                    "H) SETTINGS",
                    "",
                    "Purpose:",
                    "- Manage system-wide base settings.",
                    "",
                    "Start:",
                    "- In CLI: settings (or s)",
                    "",
                    "Basic options:",
                    "- Behavior: language, model languages, auto-boost, reasoning mode",
                    "- Capabilities: orchestrator, memory summary, tool calls, history limit",
                    "- Features: internet search, search provider, auto-start, LLM doctor",
                    "- Runs/Workflows: default profiles for workflow/pipeline runs",
                    "- UI: sidebar mode (inline/sidecar/off) + sidebar state path",
                    "- Sidecar viewer: scripts/sidebar_viewer.py [--gui] (tmux: scripts/run_chappie_tmux.py)",
                    "- Advanced mode: enables advanced options",
                    "",
                    "File:",
                    "- storage/settings.json",
                    "",
                    "For LLMs:",
                    "- If user wants a language change, update settings first.",
                ]
            ),
        },
        aliases=["prefs", "config"],
    ),
    HelpTopic(
        letter="I",
        command="mistral-copilot",
        title={
            "de": "Mistral Copilot (optional)",
            "en": "Mistral Copilot (optional)",
        },
        short={
            "de": "Optionaler LLM-Co-Pilot fuer Erklaerungen und Planung.",
            "en": "Optional LLM copilot for explanations and planning.",
        },
        detail={
            "de": "\n".join(
                [
                    "I) MISTRAL",
                    "",
                    "Zweck:",
                    "- Erklaert Befehle, fasst Ziele zusammen, hilft beim Planen.",
                    "",
                    "Starten:",
                    "- Im CLI: mistral (oder m)",
                    "",
                    "Voraussetzung:",
                    "- LLM-Config muss gesetzt sein (transformers oder llama_cpp).",
                    "",
                    "Hinweis:",
                    "- Mistral ist ein optionaler Copilot. Chappie fuehrt weiterhin",
                    "  nur explizite Nutzerauftraege aus.",
                    "",
                    "Fuer LLMs:",
                    "- Nutze Mistral als Erklaerer und Prompt-Refiner.",
                ]
            ),
            "en": "\n".join(
                [
                    "I) MISTRAL",
                    "",
                    "Purpose:",
                    "- Explains commands, summarizes goals, helps planning.",
                    "",
                    "Start:",
                    "- In CLI: mistral (or m)",
                    "",
                    "Requirement:",
                    "- LLM config must be set (transformers or llama_cpp).",
                    "",
                    "Note:",
                    "- Mistral is an optional copilot. Chappie still executes",
                    "  only explicit user instructions.",
                    "",
                    "For LLMs:",
                    "- Use Mistral for explanations and prompt refinement.",
                ]
            ),
        },
        aliases=["copilot"],
    ),
    HelpTopic(
        letter="J",
        command="docs",
        title={
            "de": "Dokumentation",
            "en": "Documentation",
        },
        short={
            "de": "Verweise auf README und Benutzer-Doku.",
            "en": "Links to README and user docs.",
        },
        detail={
            "de": "\n".join(
                [
                    "J) DOCS",
                    "",
                    "Zweck:",
                    "- Tiefergehende Informationen nachlesen.",
                    "",
                    "Wichtige Dateien:",
                    "- README.md",
                    "- BENUTZER_DOKUMENTATION.md",
                    "- ENTWICKLER_DOKUMENTATION.md",
                    "- KB refresh: python scripts/kb_refresh.py --docs --code",
                    "",
                    "Fuer LLMs:",
                    "- Verweise bei Detailfragen auf die Doku-Dateien.",
                ]
            ),
            "en": "\n".join(
                [
                    "J) DOCS",
                    "",
                    "Purpose:",
                    "- Read deeper documentation.",
                    "",
                    "Key files:",
                    "- README.md",
                    "- BENUTZER_DOKUMENTATION.md",
                    "- ENTWICKLER_DOKUMENTATION.md",
                    "- KB refresh: python scripts/kb_refresh.py --docs --code",
                    "",
                    "For LLMs:",
                    "- Point detailed questions to the docs.",
                ]
            ),
        },
        aliases=["readme", "documentation"],
    ),
    HelpTopic(
        letter="K",
        command="boost",
        title={
            "de": "LLM Booster",
            "en": "LLM Booster",
        },
        short={
            "de": "Ergaenzt Prompts mit Kontext gegen LLM-Schwaechen.",
            "en": "Augments prompts with context to counter LLM weaknesses.",
        },
        detail={
            "de": "\n".join(
                [
                    "K) BOOST",
                    "",
                    "Zweck:",
                    "- Staerkt LLM-Schwaechen wie Kontext-Limit, Vergessen,",
                    "  Halluzinationen oder veraltete Infos.",
                    "",
                    "Wie es funktioniert:",
                    "1) Prompt analysieren (optional mit Mistral).",
                    "2) Kontext aus Memory, Systeminfo, Dateien, Artefakten, RKC sammeln.",
                    "3) Optional Web-Suche via SearxNG (wenn konfiguriert).",
                    "4) Ergebnis als 'boosted_prompt' ausgeben.",
                    "",
                    "Start:",
                    "- Im CLI: boost",
                    "",
                    "Beispiel:",
                    "- boost \"Wie installiere ich X auf Ubuntu?\"",
                    "",
                    "Auto-Boost:",
                    "- settings -> Auto Boost aktivieren (optional LLM-Antwort)",
                    "",
                    "Fallback-Modell:",
                    "- settings.json: boost_llm_strategy + boost_llm_model_id",
                    "",
                    "Boost-Answer (CLI):",
                    "- python scripts/run_chappie.py --mode boost --boost-prompt \"...\" --boost-answer",
                    "- Mit Tools: --boost-use-tools",
                    "- GPU-Limit: --boost-max-gpu-memory 5",
                    "- Token-Limit: --boost-answer-max-tokens 128",
                    "- Prompt-Limit: --boost-answer-max-chars 1200",
                    "",
                    "Hinweis:",
                    "- Web-Suche ist optional und erfordert SearxNG.",
                    "  Searx-URL in settings setzen (Advanced Mode).",
                ]
            ),
            "en": "\n".join(
                [
                    "K) BOOST",
                    "",
                    "Purpose:",
                    "- Strengthen LLM weaknesses like context limits, forgetting,",
                    "  hallucinations, or outdated information.",
                    "",
                    "How it works:",
                    "1) Analyze the prompt (optional with Mistral).",
                    "2) Gather context from memory, system info, files, artifacts, RKC.",
                    "3) Optional web search via SearxNG (if configured).",
                    "4) Output a 'boosted_prompt'.",
                    "",
                    "Start:",
                    "- In CLI: boost",
                    "",
                    "Example:",
                    "- boost \"How do I install X on Ubuntu?\"",
                    "",
                    "Auto-boost:",
                    "- settings -> enable Auto Boost (optional LLM answer)",
                    "",
                    "Fallback model:",
                    "- settings.json: boost_llm_strategy + boost_llm_model_id",
                    "",
                    "Boost answer (CLI):",
                    "- python scripts/run_chappie.py --mode boost --boost-prompt \"...\" --boost-answer",
                    "- With tools: --boost-use-tools",
                    "- GPU limit: --boost-max-gpu-memory 5",
                    "- Token limit: --boost-answer-max-tokens 128",
                    "- Prompt limit: --boost-answer-max-chars 1200",
                    "",
                    "Note:",
                    "- Web search is optional and requires SearxNG.",
                    "  Set the Searx URL in settings (Advanced Mode).",
                ]
            ),
        },
        aliases=["booster", "augment"],
    ),
    HelpTopic(
        letter="L",
        command="llm",
        title={
            "de": "LLM-Front (Chappie steuern)",
            "en": "LLM Front (control Chappie)",
        },
        short={
            "de": "Derzeit deaktiviert (Policy). Nutze LLM-Interface oder Mistral.",
            "en": "Disabled by policy. Use LLM interface or Mistral.",
        },
        detail={
            "de": "\n".join(
                [
                    "L) LLM-FRONT",
                    "",
                    "Zweck:",
                    "- Ein LLM hilft beim Verstehen der Anfrage und erstellt",
                    "  bessere Prompts (Auto-Boost ist aktiv).",
                    "",
                    "Status:",
                    "- Deaktiviert (Policy).",
                    "",
                    "Start:",
                    "- aktuell gesperrt, siehe Settings llm_front_enabled.",
                    "",
                    "Kommandos im LLM-Front:",
                    "- quit_llm: zur CLI zurueck",
                    "- quit: Shutdown-Sequence starten",
                    "- settings: Einstellungsmenue",
                    "- help: Kurzuebersicht (beendet LLM-Front)",
                    "- gibber on/off: LLM-zu-LLM Austausch aktivieren",
                    "- gibber talk <prompt>: 2-Schritt Austausch",
                    "- orchestrate on/off: Tool-Calls mit Bestaetigung",
                    "- tools: verfuegbare Tools anzeigen",
                    "",
                    "Memory:",
                    "- Optional wird eine kurze Session-Zusammenfassung",
                    "  ins Memory geschrieben (Settings).",
                    "",
                    "Hinweis:",
                    "- 'quit_llm' zeigt das Hauptmenue.",
                ]
            ),
            "en": "\n".join(
                [
                    "L) LLM-FRONT",
                    "",
                    "Purpose:",
                    "- An LLM helps interpret the request and crafts",
                    "  better prompts (auto-boost is active).",
                    "",
                    "Status:",
                    "- Disabled by policy.",
                    "",
                    "Start:",
                    "- currently locked, see settings llm_front_enabled.",
                    "",
                    "Commands in LLM front:",
                    "- quit_llm: return to CLI",
                    "- quit: start shutdown sequence",
                    "- settings: open settings menu",
                    "- help: quick overview (exits LLM front)",
                    "- gibber on/off: enable LLM-to-LLM exchange",
                    "- gibber talk <prompt>: 2-step exchange",
                    "- orchestrate on/off: tool calls with confirmation",
                    "- tools: list available tools",
                    "",
                    "Memory:",
                    "- Optionally a short session summary is stored",
                    "  in memory (settings).",
                    "",
                    "Note:",
                    "- 'quit_llm' shows the main menu.",
                ]
            ),
        },
        aliases=["front", "llm_front", "chat"],
    ),
    HelpTopic(
        letter="M",
        command="mistral",
        title={
            "de": "Mistral Copilot (manuell)",
            "en": "Mistral Copilot (manual)",
        },
        short={
            "de": "Manueller Copilot-Chat fuer Erklaerungen.",
            "en": "Manual copilot chat for explanations.",
        },
        detail={
            "de": "\n".join(
                [
                    "M) MISTRAL",
                    "",
                    "Zweck:",
                    "- Erklaert Konzepte, faehrt keine Aktionen aus.",
                    "",
                    "Start:",
                    "- mistral (oder m)",
                    "",
                    "Download (lokal):",
                    "- python scripts/mistral_download.py --model mistral-7b-instruct --set-config",
                    "",
                    "Beenden:",
                    "- back",
                    "",
                    "Hinweis:",
                    "- Auto-Start kann im Settings-Advanced aktiviert werden.",
                ]
            ),
            "en": "\n".join(
                [
                    "M) MISTRAL",
                    "",
                    "Purpose:",
                    "- Explains concepts, does not execute actions.",
                    "",
                    "Start:",
                    "- mistral (or m)",
                    "",
                    "Download (local):",
                    "- python scripts/mistral_download.py --model mistral-7b-instruct --set-config",
                    "",
                    "Exit:",
                    "- back",
                    "",
                    "Note:",
                    "- Auto-start can be enabled in settings (advanced).",
                ]
            ),
        },
        aliases=["assist"],
    ),
    HelpTopic(
        letter="N",
        command="kb-refresh",
        title={
            "de": "KB Refresh",
            "en": "KB Refresh",
        },
        short={
            "de": "Docs + Code Knowledge Base neu bauen.",
            "en": "Rebuild docs + code knowledge bases.",
        },
        detail={
            "de": "\n".join(
                [
                    "N) KB REFRESH",
                    "",
                    "Zweck:",
                    "- Baut die deterministische Knowledge Base fuer Docs + Code neu.",
                    "",
                    "Start:",
                    "- Im CLI: kb",
                    "- Script: python scripts/kb_refresh.py --docs --code",
                    "",
                    "Outputs:",
                    "- storage/llm/knowledge_base.jsonl",
                    "- storage/llm/knowledge_base_code.jsonl",
                ]
            ),
            "en": "\n".join(
                [
                    "N) KB REFRESH",
                    "",
                    "Purpose:",
                    "- Rebuild the deterministic knowledge base for docs + code.",
                    "",
                    "Run:",
                    "- In CLI: kb",
                    "- Script: python scripts/kb_refresh.py --docs --code",
                    "",
                    "Outputs:",
                    "- storage/llm/knowledge_base.jsonl",
                    "- storage/llm/knowledge_base_code.jsonl",
                ]
            ),
        },
        aliases=["kb", "kb_refresh", "knowledge", "knowledge-base"],
    ),
    HelpTopic(
        letter="P",
        command="preset",
        title={
            "de": "Preset-Profile",
            "en": "Preset Profiles",
        },
        short={
            "de": "Schaltet gebuendelte CLI/LLM-Einstellungen um.",
            "en": "Apply bundled CLI/LLM settings.",
        },
        detail={
            "de": "\n".join(
                [
                    "P) PRESET",
                    "",
                    "Zweck:",
                    "- Schnell zwischen Mensch/LLM/ausgewogen wechseln.",
                    "",
                    "Beispiele:",
                    "- preset list",
                    "- preset human",
                    "- preset llm",
                    "- preset balanced",
                    "",
                    "Effekt:",
                    "- Stellt Auto-Boost/CLI-Ausgabe/Wizard-Hilfen passend ein.",
                    "- Speichert das Preset in settings.json (ui_preset).",
                    "",
                    "Tipp:",
                    "- Danach mit settings feinjustieren.",
                ]
            ),
            "en": "\n".join(
                [
                    "P) PRESET",
                    "",
                    "Purpose:",
                    "- Switch quickly between human/LLM/balanced.",
                    "",
                    "Examples:",
                    "- preset list",
                    "- preset human",
                    "- preset llm",
                    "- preset balanced",
                    "",
                    "Effect:",
                    "- Tunes auto-boost / CLI output / wizard hints.",
                    "- Stores the preset in settings.json (ui_preset).",
                    "",
                    "Tip:",
                    "- Fine-tune afterwards via settings.",
                ]
            ),
        },
        aliases=["profile", "mode"],
    ),
    HelpTopic(
        letter="T",
        command="todo",
        title={
            "de": "Todo Runner",
            "en": "Todo Runner",
        },
        short={
            "de": "Mehrere Pipeline-Tasks parallel starten (GPU-aware).",
            "en": "Run multiple pipeline tasks in parallel (GPU-aware).",
        },
        detail={
            "de": "\n".join(
                [
                    "T) TODO RUNNER",
                    "",
                    "Zweck:",
                    "- Fuehrt eine Task-Liste aus einer JSON-Datei aus.",
                    "- CPU-Tasks parallel, GPU-Tasks standardmaessig seriell.",
                    "",
                    "Beispiele:",
                    "- python scripts/chappie_todo.py --plan storage/todo/pipeline_todo.json",
                    "- python scripts/chappie_todo.py --mode max-performance",
                    "- python scripts/chappie_todo.py --check",
                    "- to-do (im CLI, fragt nach Vordergrund/Hintergrund)",
                    "- todo-list (im CLI, listet Tasks)",
                    "- todo-check (im CLI, prueft Tasks)",
                    "",
                    "Logs:",
                    "- storage/todo/logs/",
                    "- storage/todo/todo_events.jsonl",
                ]
            ),
            "en": "\n".join(
                [
                    "T) TODO RUNNER",
                    "",
                    "Purpose:",
                    "- Execute a task list from a JSON plan.",
                    "- CPU tasks run in parallel, GPU tasks stay serialized by default.",
                    "",
                    "Examples:",
                    "- python scripts/chappie_todo.py --plan storage/todo/pipeline_todo.json",
                    "- python scripts/chappie_todo.py --mode max-performance",
                    "- python scripts/chappie_todo.py --check",
                    "- to-do (CLI shortcut, asks foreground/background)",
                    "- todo-list (CLI shortcut, lists tasks)",
                    "- todo-check (CLI shortcut, validates tasks)",
                    "",
                    "Logs:",
                    "- storage/todo/logs/",
                    "- storage/todo/todo_events.jsonl",
                ]
            ),
        },
        aliases=["to-do", "todo-list"],
    ),
    HelpTopic(
        letter="U",
        command="training-eval",
        title={
            "de": "Training Eval",
            "en": "Training Eval",
        },
        short={
            "de": "Vergleicht Training/Eval-Reports zweier Runs.",
            "en": "Compare training/eval reports between two runs.",
        },
        detail={
            "de": "\n".join(
                [
                    "U) TRAINING EVAL",
                    "",
                    "Zweck:",
                    "- Vergleicht training_report.json + eval_report.json zwischen Runs.",
                    "",
                    "Start:",
                    "- python scripts/run_chappie.py --mode training-eval --training-eval-workspace-a <run_a> --training-eval-workspace-b <run_b>",
                    "- python scripts/run_chappie.py --mode training-eval --training-eval-report-a <path> --training-eval-report-b <path>",
                    "",
                    "Optional:",
                    "- --training-eval-strict (default)",
                    "- --training-eval-no-strict",
                    "- --training-eval-out <path>",
                ]
            ),
            "en": "\n".join(
                [
                    "U) TRAINING EVAL",
                    "",
                    "Purpose:",
                    "- Compare training_report.json + eval_report.json between runs.",
                    "",
                    "Run:",
                    "- python scripts/run_chappie.py --mode training-eval --training-eval-workspace-a <run_a> --training-eval-workspace-b <run_b>",
                    "- python scripts/run_chappie.py --mode training-eval --training-eval-report-a <path> --training-eval-report-b <path>",
                    "",
                    "Optional:",
                    "- --training-eval-strict (default)",
                    "- --training-eval-no-strict",
                    "- --training-eval-out <path>",
                ]
            ),
        },
        aliases=["training_eval", "train-eval"],
    ),
]


def render_status_bar(
    context: str,
    language: str,
    details: Optional[Dict[str, str]] = None,
) -> str:
    lang = _normalize_language(language)
    ctx = (context or "main").strip().lower()
    info = details or {}
    preset = info.get("ui_preset", "-")
    last_error = info.get("last_error") or "-"
    auto_boost = info.get("auto_boost")

    if auto_boost is None:
        auto_label = "-"
    else:
        auto_label = "on" if bool(auto_boost) else "off"

    if len(last_error) > 80:
        last_error = last_error[:77].rstrip() + "..."

    context_labels = {
        "main": {"de": "Hauptmenue", "en": "Main Menu"},
        "settings": {"de": "Einstellungen", "en": "Settings"},
        "pipeline": {"de": "Pipeline", "en": "Pipeline"},
        "workflow": {"de": "Workflow", "en": "Workflow"},
        "assistant": {"de": "Assistant", "en": "Assistant"},
        "harvest": {"de": "Harvest Wizard", "en": "Harvest Wizard"},
        "dataset-explorer": {"de": "Dataset Explorer", "en": "Dataset Explorer"},
    }
    shortcuts = {
        "main": {
            "de": "Kurzbefehle: A Analyse  B Workflow  C Pipeline  Y Pipeline-Builder  W Workflow-Builder  U Training Eval  V Hub  start  ? Hilfe  quit",
            "en": "Shortcuts: A Analyze  B Workflow  C Pipeline  Y Pipeline Builder  W Workflow Builder  U Training Eval  V Hub  start  ? Help  quit",
        },
        "settings": {
            "de": "Kurzbefehle: 1-4 Bereiche  5 Advanced  6/7 Speichern/Abbruch  q Zurueck",
            "en": "Shortcuts: 1-4 Sections  5 Advanced  6/7 Save/Cancel  q Back",
        },
        "pipeline": {
            "de": "Kurzbefehle: --pipeline-auto-verify  --pipeline-transcribe  --pipeline-teach-llm",
            "en": "Shortcuts: --pipeline-auto-verify  --pipeline-transcribe  --pipeline-teach-llm",
        },
        "workflow": {
            "de": "Kurzbefehle: --workflow-path  --workflow-id  --workflow-validate-only",
            "en": "Shortcuts: --workflow-path  --workflow-id  --workflow-validate-only",
        },
        "assistant": {
            "de": "Kurzbefehle: assistant  --yes  --full  --dry-run",
            "en": "Shortcuts: assistant  --yes  --full  --dry-run",
        },
        "harvest": {
            "de": "Kurzbefehle: harvest  searxng/duckduckgo/qbittorrent  auto-verify",
            "en": "Shortcuts: harvest  searxng/duckduckgo/qbittorrent  auto-verify",
        },
        "dataset-explorer": {
            "de": "Kurzbefehle: keine",
            "en": "Shortcuts: none",
        },
    }
    tips = {
        "de": "Tipp: help.<Buchstabe> | preset list | continue",
        "en": "Tip: help.<letter> | preset list | continue",
    }
    label = context_labels.get(ctx, context_labels["main"]).get(lang)
    shortcut_line = shortcuts.get(ctx, shortcuts["main"]).get(lang)
    tip_line = tips.get(lang)

    if lang == "de":
        line1 = f"[STATUS] Kontext: {label}"
        line2 = f"LLM: {format_llm_status(info, lang)} | Preset: {preset} | UI: {lang}"
        line3 = f"Auto-Boost: {auto_label} | Letzter Fehler: {last_error}"
    else:
        line1 = f"[STATUS] Context: {label}"
        line2 = f"LLM: {format_llm_status(info, lang)} | Preset: {preset} | UI: {lang}"
        line3 = f"Auto-Boost: {auto_label} | Last error: {last_error}"

    styled = [
        xbox_title(line1),
        style(line2, color=ANSI_GREEN),
        line3,
        shortcut_line,
        tip_line,
    ]
    return "\n".join(styled)


def render_main_menu(language: str) -> str:
    text, _ = render_start_menu(language, show_navigation=False)
    quick = render_quick_actions(language)
    return "\n".join([text, "", quick])


def render_quick_actions(language: str) -> str:
    lang = _normalize_language(language)
    lines = []
    if lang == "de":
        lines.append("Kurzbefehle (direkt eintippen)")
    else:
        lines.append("Quick Actions (type letter)")
    lines.append("")
    for topic in HELP_TOPICS:
        title = topic.title.get(lang, topic.title.get("en", topic.command))
        short = topic.short.get(lang, topic.short.get("en", ""))
        lines.append(f"{topic.letter}) {title} - {short}")
    return "\n".join(lines)


def render_welcome(language: str, *, llm_front_enabled: Optional[bool] = None) -> str:
    lang = _normalize_language(language)
    enabled = True if llm_front_enabled is None else bool(llm_front_enabled)
    header = []
    if lang == "de":
        header = [
            "Chappie CLI - LLM Booster / Chat Booster",
            "Kurz: strukturiert, erklaert, kuratiert und dokumentiert.",
            (
                "LLM-Front aktiv: quit_llm fuer Hauptmenue."
                if enabled
                else "LLM-Front deaktiviert (Policy). Nutze LLM-Interface oder Mistral."
            ),
            "",
        ]
    else:
        header = [
            "Chappie CLI - LLM Booster / Chat Booster",
            "Short: structure, explain, curate, and document.",
            (
                "LLM front active: quit_llm for main menu."
                if enabled
                else "LLM front disabled (policy). Use LLM interface or Mistral."
            ),
            "",
        ]
    return "\n".join(header + [render_main_menu(lang), "-" * 30])


def render_help_overview(language: str) -> str:
    lang = _normalize_language(language)
    lines = []
    if lang == "de":
        lines.append("Help (Kurzuebersicht)")
        lines.append("Nutze help.<Buchstabe> oder help <Buchstabe> fuer Details.")
    else:
        lines.append("Help (Quick Overview)")
        lines.append("Use help.<letter> or help <letter> for details.")
    lines.append("")
    for topic in HELP_TOPICS:
        title = topic.title.get(lang, topic.title.get("en", topic.command))
        short = topic.short.get(lang, topic.short.get("en", ""))
        lines.append(f"{topic.letter}) {title} - {short}")
    lines.append("")
    if lang == "de":
        lines.append("Weitere Kurzbefehle: help, ?, H/s (settings), m (mistral), p (preset), continue, to-do")
    else:
        lines.append("More shortcuts: help, ?, H/s (settings), m (mistral), p (preset), continue, to-do")
    return "\n".join(lines)


def render_help_detail(key: str, language: str) -> Optional[str]:
    lang = _normalize_language(language)
    normalized = (key or "").strip().lower()
    if not normalized:
        return None
    hub_alias_details = {
        "hub-client": {
            "de": "HUB CLIENT\n\n- Start: `hub-client`\n- Ruft Status/Jobs vom konfigurierten Hub ab.\n- Voraussetzung: Hub-Host, Token, Access-Guard-Zertifikat und Network Policy.",
            "en": "HUB CLIENT\n\n- Start: `hub-client`\n- Fetches status/jobs from the configured hub.\n- Requires hub host, token, Access Guard certificate, and network policy.",
        },
        "hub-pair": {
            "de": "HUB PAIRING\n\n- Start: `hub-pair`\n- Erstellt/importiert Device-Zertifikate fuer den Hub.\n- Datei-basierter Ablauf: request -> approve -> import.",
            "en": "HUB PAIRING\n\n- Start: `hub-pair`\n- Creates/imports device certificates for the hub.\n- File-based flow: request -> approve -> import.",
        },
    }
    if normalized in hub_alias_details:
        return hub_alias_details[normalized].get(lang, hub_alias_details[normalized]["en"])
    for topic in HELP_TOPICS:
        if normalized == topic.letter.lower():
            return topic.detail.get(lang, topic.detail.get("en"))
        if normalized == topic.command.lower():
            return topic.detail.get(lang, topic.detail.get("en"))
        if normalized in {alias.lower() for alias in topic.aliases}:
            return topic.detail.get(lang, topic.detail.get("en"))
    return None


def list_help_keys() -> List[str]:
    # Keep the dispatch contract deterministic even if a future help entry is
    # accidentally assigned an already-used letter.
    keys: List[str] = []
    seen: set[str] = set()
    for topic in HELP_TOPICS:
        letter = str(topic.letter).strip().upper()
        if not letter or letter in seen:
            continue
        seen.add(letter)
        keys.append(letter)
    return keys

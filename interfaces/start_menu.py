from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from interfaces.ui_theme import ANSI_GREEN, style, xbox_title

@dataclass(frozen=True)
class StartMenuItem:
    key: str
    title: Dict[str, str]
    description: Dict[str, str]
    action: Optional[str] = None
    children: List["StartMenuItem"] = field(default_factory=list)


def _normalize_language(value: str) -> str:
    lowered = (value or "").strip().lower()
    if lowered.startswith("de"):
        return "de"
    if lowered.startswith("en"):
        return "en"
    return "en"


def build_start_menu() -> StartMenuItem:
    return StartMenuItem(
        key="",
        title={"de": "Startmenue", "en": "Start Menu"},
        description={
            "de": "Geordnete Einstiegspunkte (Windows-Style).",
            "en": "Organized entry points (Windows-style).",
        },
        children=[
            StartMenuItem(
                key="",
                title={"de": "Programme", "en": "Programs"},
                description={
                    "de": "Startpunkte fuer Kernfunktionen.",
                    "en": "Entry points for core functions.",
                },
                children=[
                    StartMenuItem(
                        key="A",
                        title={"de": "Analyse", "en": "Analyze"},
                        description={"de": "Freie Aufgabe analysieren.", "en": "Analyze a task."},
                        action="analyze",
                    ),
                    StartMenuItem(
                        key="B",
                        title={"de": "Workflows", "en": "Workflows"},
                        description={"de": "YAML-Workflows ausfuehren.", "en": "Run YAML workflows."},
                        action="workflow",
                    ),
                    StartMenuItem(
                        key="C",
                        title={"de": "Pipeline", "en": "Pipeline"},
                        description={"de": "LLM Datenpipeline starten.", "en": "Run the LLM pipeline."},
                        action="pipeline",
                    ),
                    StartMenuItem(
                        key="F",
                        title={"de": "Assistant Wizard", "en": "Assistant Wizard"},
                        description={"de": "Gefuehrte Pipeline.", "en": "Guided pipeline."},
                        action="assistant",
                    ),
                    StartMenuItem(
                        key="R",
                        title={"de": "Harvest Wizard", "en": "Harvest Wizard"},
                        description={
                            "de": "Internet-Suche + Download + Pipeline.",
                            "en": "Internet search + download + pipeline.",
                        },
                        action="harvest",
                    ),
                    StartMenuItem(
                        key="L",
                        title={"de": "LLM Front", "en": "LLM Front"},
                        description={
                            "de": "Deaktiviert (Policy).",
                            "en": "Disabled by policy.",
                        },
                        action="llm_front",
                    ),
                    StartMenuItem(
                        key="M",
                        title={"de": "Mistral Copilot", "en": "Mistral Copilot"},
                        description={"de": "Copilot fuer Erklaerungen.", "en": "Copilot for explanations."},
                        action="mistral",
                    ),
                ],
            ),
            StartMenuItem(
                key="",
                title={"de": "Daten & Kuratierung", "en": "Data & Curation"},
                description={
                    "de": "Datenfluss und Teaching-Units.",
                    "en": "Data flow and teaching units.",
                },
                children=[
                    StartMenuItem(
                        key="C",
                        title={"de": "Pipeline", "en": "Pipeline"},
                        description={"de": "Lokale Quellen kuratieren.", "en": "Curate local sources."},
                        action="pipeline",
                    ),
                    StartMenuItem(
                        key="R",
                        title={"de": "Harvest Wizard", "en": "Harvest Wizard"},
                        description={
                            "de": "Internet-Quellen harvesten.",
                            "en": "Harvest internet sources.",
                        },
                        action="harvest",
                    ),
                    StartMenuItem(
                        key="G",
                        title={"de": "Assistant Builder", "en": "Assistant Builder"},
                        description={"de": "Spec-driven Builder Loop.", "en": "Spec-driven builder loop."},
                        action="builder",
                    ),
                    StartMenuItem(
                        key="Y",
                        title={"de": "Pipeline Builder", "en": "Pipeline Builder"},
                        description={
                            "de": "Automatische Pipeline-Vorschlaege.",
                            "en": "Automatic pipeline suggestions.",
                        },
                        action="pipeline_builder",
                    ),
                    StartMenuItem(
                        key="W",
                        title={"de": "Workflow Builder", "en": "Workflow Builder"},
                        description={
                            "de": "YAML-Workflows auswaehlen + validieren.",
                            "en": "Select and validate YAML workflows.",
                        },
                        action="workflow_builder",
                    ),
                ],
            ),
            StartMenuItem(
                key="",
                title={"de": "Tools", "en": "Tools"},
                description={
                    "de": "System- und Projektwerkzeuge.",
                    "en": "System and project tools.",
                },
                children=[
                    StartMenuItem(
                        key="D",
                        title={"de": "Memory", "en": "Memory"},
                        description={"de": "Memory Stats/Query.", "en": "Memory stats/query."},
                        action="memory",
                    ),
                    StartMenuItem(
                        key="T",
                        title={"de": "Todo Runner", "en": "Todo Runner"},
                        description={
                            "de": "Pipeline-Tasks parallel ausfuehren.",
                            "en": "Run pipeline tasks in parallel.",
                        },
                        action="todo",
                    ),
                    StartMenuItem(
                        key="E",
                        title={"de": "Artefakte", "en": "Artifacts"},
                        description={"de": "Artefakte anzeigen.", "en": "Show artifacts."},
                        action="artifacts",
                    ),
                    StartMenuItem(
                        key="K",
                        title={"de": "Boost", "en": "Boost"},
                        description={"de": "Prompt-Boost.", "en": "Prompt boost."},
                        action="boost",
                    ),
                    StartMenuItem(
                        key="P",
                        title={"de": "Presets", "en": "Presets"},
                        description={"de": "Preset-Profil aktivieren.", "en": "Activate preset profile."},
                        action="preset",
                    ),
                    StartMenuItem(
                        key="S",
                        title={"de": "Kurzbefehle", "en": "Short Commands"},
                        description={
                            "de": "Kurzbefehle anzeigen (/, scan, transcribe, train).",
                            "en": "Show short commands (/, scan, transcribe, train).",
                        },
                        action="short_commands",
                    ),
                    StartMenuItem(
                        key="J",
                        title={"de": "Docs", "en": "Docs"},
                        description={"de": "Wichtige Docs anzeigen.", "en": "Show key docs."},
                        action="docs",
                    ),
                    StartMenuItem(
                        key="N",
                        title={"de": "KB Refresh", "en": "KB Refresh"},
                        description={
                            "de": "Docs + Code Knowledge Base neu bauen.",
                            "en": "Rebuild docs + code knowledge bases.",
                        },
                        action="kb_refresh",
                    ),
                    StartMenuItem(
                        key="U",
                        title={"de": "Training Eval", "en": "Training Eval"},
                        description={
                            "de": "Training/Eval-Reports vergleichen.",
                            "en": "Compare training/eval reports.",
                        },
                        action="training_eval",
                    ),
                    StartMenuItem(
                        key="O",
                        title={"de": "Connectors", "en": "Connectors"},
                        description={
                            "de": "Datei-/Netz-Connectoren starten.",
                            "en": "Run file/network connectors.",
                        },
                        action="connectors",
                    ),
                    StartMenuItem(
                        key="W",
                        title={"de": "Workflow Registry", "en": "Workflow Registry"},
                        description={
                            "de": "Liste der Workflow-Optionen anzeigen.",
                            "en": "List workflow options.",
                        },
                        action="workflow_registry",
                    ),
                ],
            ),
            StartMenuItem(
                key="",
                title={"de": "System", "en": "System"},
                description={
                    "de": "Einstellungen und Systemfunktionen.",
                    "en": "Settings and system functions.",
                },
                children=[
                    StartMenuItem(
                        key="H",
                        title={"de": "Settings", "en": "Settings"},
                        description={"de": "Einstellungen bearbeiten.", "en": "Edit settings."},
                        action="settings",
                    ),
                    StartMenuItem(
                        key="O",
                        title={"de": "Onboarding", "en": "Onboarding"},
                        description={
                            "de": "Kurzer Einstieg fuer neue Nutzer.",
                            "en": "Short guided start for new users.",
                        },
                        action="onboarding",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Continue", "en": "Continue"},
                        description={"de": "Letzten Run fortsetzen.", "en": "Resume last run."},
                        action="continue",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Chappie Browser", "en": "Chappie Browser"},
                        description={"de": "Docs im CLI ansehen.", "en": "Browse docs in CLI."},
                        action="browser",
                    ),
                    StartMenuItem(
                        key="V",
                        title={"de": "Chappie Hub Server", "en": "Chappie Hub Server"},
                        description={
                            "de": "Optionaler Webserver fuer Integrationen.",
                            "en": "Optional web server for integrations.",
                        },
                        action="hub",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Chappie Hub Client", "en": "Chappie Hub Client"},
                        description={
                            "de": "Status/Jobs vom Hub abrufen.",
                            "en": "Fetch hub status/jobs.",
                        },
                        action="hub_client",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Chappie Hub Pairing", "en": "Chappie Hub Pairing"},
                        description={
                            "de": "Device-Zertifikate fuer den Hub erstellen.",
                            "en": "Create device certificates for the hub.",
                        },
                        action="hub_pair",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Beenden", "en": "Exit"},
                        description={"de": "Chappie beenden.", "en": "Exit Chappie."},
                        action="exit",
                    ),
                ],
            ),
            StartMenuItem(
                key="",
                title={"de": "Umgebungen", "en": "Environments"},
                description={
                    "de": "Terminal, venv, Docker.",
                    "en": "Terminal, venv, Docker.",
                },
                children=[
                    StartMenuItem(
                        key="",
                        title={"de": "Chappie Terminal", "en": "Chappie Terminal"},
                        description={"de": "Shell im Projekt starten.", "en": "Open a shell in project."},
                        action="terminal",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Venv Tool", "en": "Venv Tool"},
                        description={"de": "Venv erstellen/anzeigen.", "en": "Create/show venv."},
                        action="venv",
                    ),
                    StartMenuItem(
                        key="",
                        title={"de": "Docker Tool", "en": "Docker Tool"},
                        description={"de": "Docker Status pruefen.", "en": "Check Docker status."},
                        action="docker",
                    ),
                ],
            ),
        ],
    )


def render_start_menu(
    language: str,
    *,
    node: Optional[StartMenuItem] = None,
    show_navigation: bool = False,
) -> Tuple[str, Dict[str, StartMenuItem]]:
    lang = _normalize_language(language)
    root = node or build_start_menu()
    lines: List[str] = []
    mapping: Dict[str, StartMenuItem] = {}

    title = root.title.get(lang, root.title.get("en", "Start Menu"))
    description = root.description.get(lang, root.description.get("en", ""))
    lines.append(xbox_title(title))
    if description:
        lines.append(style(description, color=ANSI_GREEN, dim=True))
    lines.append("")

    for idx, child in enumerate(root.children, start=1):
        label = child.title.get(lang, child.title.get("en", ""))
        desc = child.description.get(lang, child.description.get("en", ""))
        suffix = " /" if child.children else ""
        key_hint = f" ({child.key})" if child.key else ""
        lines.append(f"{idx}) {label}{suffix}{key_hint} - {desc}")
        mapping[str(idx)] = child
        if child.key:
            mapping[child.key.lower()] = child

    lines.append("")
    if show_navigation:
        if lang == "de":
            lines.append("Navigation: Zahl oeffnet Ordner, Buchstabe startet Aktion.")
            lines.append("Zurueck: back/.. | Menue schliessen: q")
        else:
            lines.append("Navigation: number opens folder, letter triggers action.")
            lines.append("Back: back/.. | Close menu: q")
    else:
        if lang == "de":
            lines.append("Tipp: start fuer Navigation | help.<Buchstabe> fuer Details")
        else:
            lines.append("Tip: start to navigate | help.<letter> for details")

    return "\n".join(lines), mapping

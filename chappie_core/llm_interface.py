from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from chappie_core.config import ChappieConfig
from chappie_core.llm_knowledge_base import KnowledgeBase
from chappie_core.log_router import LogRouter, log_security_event
from memory.memory_manager import MemoryManager
from reasoning.rkc import ReflexiveKnowledgeCurriculum


INTENT_KEYWORDS = {
    "help": ["hilfe", "help", "how", "wie", "usage", "anleitung"],
    "status": ["status", "zustand", "health", "zustand", "running"],
    "pipeline": ["pipeline", "workflow", "pipe", "run"],
    "memory": ["memory", "gedaechtnis", "speicher", "rkc"],
}

DEFAULT_TEMPLATE = (
    "Chappie LLM-Interface (deterministisch)\n"
    "Intent: {intent}\n"
    "Prompt: {prompt}\n"
    "Context: {context}\n"
    "Knowledge: {knowledge}\n"
    "Answer:\n{answer}"
)


@dataclass
class LLMInterfaceResult:
    run_id: str
    prompt: str
    sanitized_prompt: str
    intent: str
    response: str
    status: str
    steps: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_rkc(config: ChappieConfig) -> ReflexiveKnowledgeCurriculum:
    policy = config.rkc
    return ReflexiveKnowledgeCurriculum(
        enabled=policy.enabled,
        version=policy.version,
        min_quality=policy.min_quality,
        min_engineering_value=policy.min_engineering_value,
        min_curriculum_level=policy.min_curriculum_level,
        max_curriculum_level=policy.max_curriculum_level,
        require_human_review=policy.require_human_review,
        capture_decisions=policy.capture_decisions,
    )


def _sanitize_prompt(text: str) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    return cleaned.strip()


def _detect_intent(prompt: str) -> str:
    lowered = prompt.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        for keyword in keywords:
            if keyword in lowered:
                return intent
    return "general"


def _summarize_memory_stats(stats: Dict[str, Any]) -> str:
    if not stats:
        return "memory: unavailable"
    stm = stats.get("stm", {})
    mtm = stats.get("mtm", {})
    ltm = stats.get("ltm", {})
    return (
        f"memory stm={stm.get('items')} mtm={mtm.get('items')} ltm={ltm.get('items')}"
    )


class LLMInterfacePipeline:
    """
    Deterministic LLM interface pipeline (template-only by default).
    """

    def __init__(
        self,
        *,
        config: ChappieConfig,
        settings: Optional[Dict[str, Any]] = None,
        memory_manager: Optional[MemoryManager] = None,
        log_router: Optional[LogRouter] = None,
    ) -> None:
        self.config = config
        self.settings = settings or {}
        self.log_router = log_router or LogRouter.from_settings(self.settings)
        self.kb = None
        self.kb_top_k = 0
        self._kb_source = ""
        self._kb_max_entries = self.settings.get("llm_interface_kb_max_entries", 5000)
        self._kb_min_score = self.settings.get("llm_interface_kb_min_score", 0.05)
        try:
            self.kb_top_k = int(self.settings.get("llm_interface_kb_top_k", 3))
        except (TypeError, ValueError):
            self.kb_top_k = 3
        if bool(self.settings.get("llm_interface_use_kb", False)):
            self._ensure_kb_loaded({})
        if memory_manager is None:
            rkc = _build_rkc(config)
            memory_manager = MemoryManager.from_config(config, rkc=rkc)
        self.memory_manager = memory_manager

    def run(self, prompt: str, *, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        run_id = uuid.uuid4().hex[:12]
        started = time.monotonic()
        result = LLMInterfaceResult(
            run_id=run_id,
            prompt=prompt,
            sanitized_prompt="",
            intent="",
            response="",
            status="ok",
        )
        self._emit_event({"event": "llm_interface_start", "run_id": run_id, "timestamp": _now_iso()})

        try:
            result.sanitized_prompt = self._step(run_id, result.steps, "sanitize", _sanitize_prompt, prompt)
            if not result.sanitized_prompt:
                result.status = "empty"
                result.notes.append("Prompt empty after sanitization.")
                result.response = "Prompt empty. Provide a question or instruction."
                self._finalize(run_id, result, started)
                return result.__dict__

            result.intent = self._step(run_id, result.steps, "intent", _detect_intent, result.sanitized_prompt)
            ctx_input = dict(context or {})
            kb_hits = self._step(
                run_id,
                result.steps,
                "knowledge",
                self._lookup_kb,
                result.sanitized_prompt,
                ctx_input,
            )
            ctx = self._step(run_id, result.steps, "context", self._build_context, ctx_input, kb_hits)
            response = self._step(
                run_id,
                result.steps,
                "render",
                self._render_template,
                result.intent,
                result.sanitized_prompt,
                ctx,
            )
            result.response = self._step(run_id, result.steps, "postprocess", self._postprocess, response)
            self._store_memory(run_id, result, ctx)
            self._finalize(run_id, result, started)
            return result.__dict__
        except Exception as exc:
            result.status = "error"
            result.notes.append(str(exc))
            log_security_event(
                {
                    "event": "llm_interface_error",
                    "run_id": run_id,
                    "error": str(exc),
                }
            )
            self._emit_event(
                {"event": "llm_interface_error", "run_id": run_id, "timestamp": _now_iso(), "error": str(exc)}
            )
            self._finalize(run_id, result, started)
            return result.__dict__

    def _step(self, run_id: str, steps: List[Dict[str, Any]], name: str, func, *args):
        start = time.monotonic()
        value = func(*args)
        duration = time.monotonic() - start
        payload = {
            "step": name,
            "duration_seconds": round(duration, 4),
            "timestamp": _now_iso(),
        }
        steps.append(payload)
        self._emit_event(
            {
                "event": "llm_interface_step",
                "run_id": run_id,
                "timestamp": payload["timestamp"],
                "step": name,
                "duration_seconds": payload["duration_seconds"],
            }
        )
        return value

    def _resolve_kb_path(self, context: Optional[Dict[str, Any]] = None) -> Optional[Path]:
        ctx = context or {}
        override_path = ctx.get("kb_path")
        if override_path:
            return Path(str(override_path))
        profile = str(self.settings.get("llm_interface_kb_profile") or "custom").strip().lower()
        context_profile = str(ctx.get("kb_profile") or "").strip().lower()
        if context_profile:
            profile = context_profile
        if profile in {"docs", "doc"}:
            path = self.settings.get("llm_interface_kb_path_docs") or self.settings.get(
                "llm_interface_kb_path", "storage/llm/knowledge_base.jsonl"
            )
            return Path(str(path))
        if profile in {"code", "dev"}:
            path = self.settings.get("llm_interface_kb_path_code") or "storage/llm/knowledge_base_code.jsonl"
            return Path(str(path))
        if profile in {"custom", "path"}:
            path = self.settings.get("llm_interface_kb_path", "storage/llm/knowledge_base.jsonl")
            return Path(str(path))
        path = self.settings.get("llm_interface_kb_path", "storage/llm/knowledge_base.jsonl")
        return Path(str(path))

    def _ensure_kb_loaded(self, context: Optional[Dict[str, Any]] = None) -> None:
        if not bool(self.settings.get("llm_interface_use_kb", False)):
            self.kb = None
            self._kb_source = ""
            return
        kb_path = self._resolve_kb_path(context)
        if not kb_path:
            self.kb = None
            self._kb_source = ""
            return
        kb_source = str(kb_path)
        if self.kb is not None and self._kb_source == kb_source:
            return
        kb_max_entries = (
            int(self._kb_max_entries) if isinstance(self._kb_max_entries, int) else 5000
        )
        kb_min_score = (
            float(self._kb_min_score)
            if isinstance(self._kb_min_score, (int, float))
            else 0.05
        )
        self.kb = KnowledgeBase(
            kb_path,
            max_entries=kb_max_entries,
            min_score=kb_min_score,
        )
        self._kb_source = kb_source

    def _build_context(
        self,
        context: Dict[str, Any],
        kb_hits: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        ctx = dict(context or {})
        last = None
        if self.memory_manager is not None:
            last = self.memory_manager.read("llm_interface_last")
            ctx["memory_stats"] = self.memory_manager.stats()
            ctx["memory_summary"] = _summarize_memory_stats(ctx["memory_stats"])
        ctx["last_exchange"] = last
        if kb_hits:
            ctx["kb_hits"] = kb_hits
            ctx["kb_hit_ids"] = [item.get("id") for item in kb_hits if item.get("id")]
        return ctx

    def _render_template(self, intent: str, prompt: str, ctx: Dict[str, Any]) -> str:
        answer = self._compose_answer(intent, ctx)
        context_line = ctx.get("memory_summary") or "context: none"
        knowledge_line = self._format_kb_hits(ctx.get("kb_hits"))
        return DEFAULT_TEMPLATE.format(
            intent=intent,
            prompt=prompt,
            context=context_line,
            knowledge=knowledge_line,
            answer=answer,
        )

    def _lookup_kb(self, prompt: str, context: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        self._ensure_kb_loaded(context)
        if not self.kb:
            return []
        try:
            return list(self.kb.search(prompt, top_k=self.kb_top_k))
        except Exception as exc:
            log_security_event(
                {
                    "event": "kb_lookup_failed",
                    "error": str(exc),
                }
            )
            return []

    @staticmethod
    def _compose_answer(intent: str, ctx: Dict[str, Any]) -> str:
        if intent == "help":
            return (
                "Try: run_chappie.py --mode llm-pipeline or --mode workflow.\n"
                "Use --overview for recent runs."
            )
        if intent == "status":
            return ctx.get("memory_summary") or "Status: ready."
        if intent == "pipeline":
            return "Pipeline tip: set --pipeline-task and --pipeline-source, then run in llm-pipeline mode."
        if intent == "memory":
            return ctx.get("memory_summary") or "Memory stats unavailable."
        return "Deterministic response generated. Provide a more specific request if needed."

    @staticmethod
    def _postprocess(text: str) -> str:
        return text.strip()

    @staticmethod
    def _format_kb_hits(hits: Optional[List[Dict[str, Any]]]) -> str:
        if not hits:
            return "none"
        lines = []
        for item in hits:
            title = item.get("title") or item.get("kind") or "entry"
            source = item.get("source") or "-"
            score = item.get("score")
            snippet = str(item.get("text") or "")
            if len(snippet) > 140:
                snippet = snippet[:140].rstrip() + "..."
            score_label = f"{score:.2f}" if isinstance(score, (int, float)) else "-"
            lines.append(f"- [{score_label}] {title} ({source}): {snippet}")
        return "\n".join(lines)

    def _store_memory(self, run_id: str, result: LLMInterfaceResult, ctx: Dict[str, Any]) -> None:
        if self.memory_manager is None:
            return
        payload = {
            "run_id": run_id,
            "intent": result.intent,
            "prompt": result.prompt,
            "response": result.response,
            "context": {
                "memory_summary": ctx.get("memory_summary"),
                "kb_hits": ctx.get("kb_hit_ids"),
            },
            "timestamp": _now_iso(),
        }
        self.memory_manager.write(
            key=f"llm_interface_{run_id}",
            value=payload,
            metadata={"intent": result.intent},
            importance=0.5,
        )
        self.memory_manager.write(
            key="llm_interface_last",
            value=payload,
            metadata={"intent": result.intent},
            importance=0.4,
        )

    def _finalize(self, run_id: str, result: LLMInterfaceResult, started: float) -> None:
        duration = round(time.monotonic() - started, 4)
        self._emit_event(
            {
                "event": "llm_interface_end",
                "run_id": run_id,
                "timestamp": _now_iso(),
                "status": result.status,
                "duration_seconds": duration,
            }
        )

    def _emit_event(self, payload: Dict[str, Any]) -> None:
        if not self.log_router:
            return
        try:
            self.log_router.handle_event(payload)
        except Exception:
            pass

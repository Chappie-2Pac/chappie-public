from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from chappie_core.recovery import RecoveryState


@dataclass
class BenchmarkRecommendation:
    overrides: Dict[str, Any] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)


class BenchmarkRunner:
    def __init__(self, recovery_state: Optional[RecoveryState] = None) -> None:
        self.recovery_state = recovery_state

    def recommend_for_pipeline(self) -> BenchmarkRecommendation:
        overrides: Dict[str, Any] = {}
        reasons: List[str] = []
        state = self.recovery_state
        if state and state.gpu_overload_count > 0:
            overrides["teach_llm_max_new_tokens"] = 256
            overrides["teach_llm_threads"] = 2
            overrides["transcribe_max_chars"] = 120_000
            reasons.append("gpu_overload_detected")
        return BenchmarkRecommendation(overrides=overrides, reasons=reasons)

    def recommend_for_step(self, step: str, spec: Optional[Any] = None) -> BenchmarkRecommendation:
        overrides: Dict[str, Any] = {}
        reasons: List[str] = []
        state = self.recovery_state
        if not state or state.gpu_overload_count <= 0:
            return BenchmarkRecommendation(overrides=overrides, reasons=reasons)
        lowered = (step or "").strip().lower()
        if lowered == "transcribe":
            target = 120_000
            current = getattr(spec, "transcribe_max_chars", None) if spec else None
            if isinstance(current, int):
                target = min(current, target)
            overrides["transcribe_max_chars"] = target
            reasons.append("gpu_overload_detected")
        if lowered in {"teach", "train"}:
            target_tokens = 256
            current_tokens = getattr(spec, "teach_llm_max_new_tokens", None) if spec else None
            if isinstance(current_tokens, int):
                target_tokens = min(current_tokens, target_tokens)
            overrides["teach_llm_max_new_tokens"] = target_tokens
            overrides["teach_llm_threads"] = 2
            reasons.append("gpu_overload_detected")
        return BenchmarkRecommendation(overrides=overrides, reasons=reasons)

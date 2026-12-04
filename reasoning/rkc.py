from dataclasses import dataclass
from typing import Any, Dict, Optional
from datetime import datetime, timezone


ALLOWED_DECISIONS = {"include", "exclude", "review"}


@dataclass
class RKCDecision:
    """
    Formal RKC decision record.
    """

    unit_id: str
    decision: str
    quality: Optional[float]
    engineering_value: Optional[float]
    curriculum_level: Optional[int]
    timestamp: str
    rkc_version: str
    notes: Optional[str] = None
    signals: Optional[Dict[str, Any]] = None

    def validate(
        self,
        min_quality: float,
        min_engineering_value: float,
        min_curriculum_level: int,
        max_curriculum_level: int,
    ) -> None:
        if self.decision not in ALLOWED_DECISIONS:
            raise ValueError(f"Invalid RKC decision: {self.decision}")

        for field_name, value in (
            ("quality", self.quality),
            ("engineering_value", self.engineering_value),
        ):
            if value is None:
                continue
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{field_name} must be between 0.0 and 1.0")

        if self.curriculum_level is not None:
            if not min_curriculum_level <= self.curriculum_level <= max_curriculum_level:
                raise ValueError("curriculum_level out of bounds")

        if self.decision == "include":
            if self.quality is None or self.engineering_value is None:
                raise ValueError("include decision requires quality and engineering_value")
            if self.quality < min_quality or self.engineering_value < min_engineering_value:
                raise ValueError("include decision below thresholds")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "decision": self.decision,
            "quality": self.quality,
            "engineering_value": self.engineering_value,
            "curriculum_level": self.curriculum_level,
            "timestamp": self.timestamp,
            "rkc_version": self.rkc_version,
            "notes": self.notes,
            "signals": self.signals,
        }


class ReflexiveKnowledgeCurriculum:
    """
    Minimal scaffold for the Reflexive Knowledge Curriculum (RKC).
    """

    def __init__(
        self,
        enabled: bool = False,
        version: str = "draft",
        min_quality: float = 0.6,
        min_engineering_value: float = 0.6,
        min_curriculum_level: int = 1,
        max_curriculum_level: int = 5,
        require_human_review: bool = True,
        capture_decisions: bool = True,
    ) -> None:
        self.enabled = enabled
        self.version = version
        self.min_quality = min_quality
        self.min_engineering_value = min_engineering_value
        self.min_curriculum_level = min_curriculum_level
        self.max_curriculum_level = max_curriculum_level
        self.require_human_review = require_human_review
        self.capture_decisions = capture_decisions

    def evaluate_unit(
        self,
        unit_id: str,
        content: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> RKCDecision:
        """
        Return a validated RKC decision record for a knowledge unit.
        """
        context = context or {}

        if not self.enabled:
            decision = RKCDecision(
                unit_id=unit_id,
                decision="review",
                quality=None,
                engineering_value=None,
                curriculum_level=None,
                timestamp=datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                rkc_version=self.version,
                notes="RKC disabled",
                signals={"requires_review": self.require_human_review},
            )
            decision.validate(
                self.min_quality,
                self.min_engineering_value,
                self.min_curriculum_level,
                self.max_curriculum_level,
            )
            return decision

        if not content.strip():
            decision = RKCDecision(
                unit_id=unit_id,
                decision="exclude",
                quality=0.0,
                engineering_value=0.0,
                curriculum_level=None,
                timestamp=datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                rkc_version=self.version,
                notes="Empty content",
            )
            decision.validate(
                self.min_quality,
                self.min_engineering_value,
                self.min_curriculum_level,
                self.max_curriculum_level,
            )
            return decision

        signals = self._analyze_content(content)
        quality = self._score_quality(signals)
        engineering_value = self._score_engineering_value(signals)
        curriculum_level = self._derive_curriculum_level(quality, engineering_value)
        decision_label = self._decide(quality, engineering_value)
        signals["requires_review"] = bool(
            self.require_human_review and decision_label == "include"
        )

        decision = RKCDecision(
            unit_id=unit_id,
            decision=decision_label,
            quality=quality,
            engineering_value=engineering_value,
            curriculum_level=curriculum_level,
            timestamp=datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
            rkc_version=self.version,
            signals=signals,
        )
        decision.validate(
            self.min_quality,
            self.min_engineering_value,
            self.min_curriculum_level,
            self.max_curriculum_level,
        )
        return decision

    def _decide(self, quality: float, engineering_value: float) -> str:
        if quality >= self.min_quality and engineering_value >= self.min_engineering_value:
            return "include"
        return "review"

    @staticmethod
    def _analyze_content(content: str) -> Dict[str, Any]:
        lines = content.splitlines()
        line_count = max(1, len(lines))
        char_count = len(content)
        token_count = len(content.split())
        heading_lines = 0
        bullet_lines = 0
        link_count = 0
        code_lines = 0
        in_code = False

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                code_lines += 1
            if stripped.startswith("#"):
                heading_lines += 1
            if stripped.startswith(("-", "*")) or stripped[:2].isdigit():
                bullet_lines += 1
            if "http://" in stripped or "https://" in stripped:
                link_count += 1
            if any(token in stripped for token in ("def ", "class ", "import ", "{", "};", "=>")):
                code_lines += 1

        structure_ratio = (heading_lines + bullet_lines) / line_count
        code_ratio = code_lines / line_count

        return {
            "chars": char_count,
            "tokens": token_count,
            "lines": line_count,
            "heading_lines": heading_lines,
            "bullet_lines": bullet_lines,
            "link_count": link_count,
            "code_lines": code_lines,
            "structure_ratio": structure_ratio,
            "code_ratio": code_ratio,
        }

    @staticmethod
    def _clamp(value: float) -> float:
        return min(1.0, max(0.0, value))

    def _score_quality(self, signals: Dict[str, Any]) -> float:
        length_score = min(1.0, signals["chars"] / 800.0)
        structure_score = min(1.0, signals["structure_ratio"] * 2.5)
        link_score = min(1.0, signals["link_count"] / 3.0)
        score = (0.6 * length_score) + (0.2 * structure_score) + (0.2 * link_score)
        return self._clamp(score)

    def _score_engineering_value(self, signals: Dict[str, Any]) -> float:
        length_score = min(1.0, signals["chars"] / 800.0)
        code_score = min(1.0, signals["code_ratio"] * 3.0)
        link_score = min(1.0, signals["link_count"] / 3.0)
        score = (0.5 * length_score) + (0.3 * code_score) + (0.2 * link_score)
        return self._clamp(score)

    def _derive_curriculum_level(self, quality: float, engineering_value: float) -> int:
        avg = (quality + engineering_value) / 2.0
        raw_level = int(round(avg * self.max_curriculum_level))
        return max(self.min_curriculum_level, min(self.max_curriculum_level, raw_level))

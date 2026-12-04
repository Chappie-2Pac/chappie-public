"""
Chappie Core Configuration

This module defines the immutable system-level configuration
and self-description of Chappie.

IMPORTANT:
- This file MUST NOT contain logic.
- This file MUST NOT be modified at runtime.
- All decisions remain external.
"""

from pydantic import BaseModel, Field, ConfigDict
from typing import Literal, List, Optional


class ExecutionPolicy(BaseModel):
    """
    Execution behavior hints (no runtime logic).
    """
    model_config = ConfigDict(frozen=True)

    thinking_mode: Literal["fast", "deep", "adaptive"] = "adaptive"
    max_thinking_tokens: Optional[int] = None
    allow_decomposition: bool = True
    require_clarifying_questions: bool = True


class ConstraintExecutionPolicy(ExecutionPolicy):
    """
    Execution policy with explicit user-confirmation rules.
    """
    model_config = ConfigDict(frozen=True)

    require_user_confirmation_for: List[str] = Field(
        default_factory=lambda: [
            "filesystem_write",
            "external_network_access",
            "model_download",
        ]
    )


class ChappieIdentity(BaseModel):
    """
    Formal self-description (non-personal, non-agentic).
    """
    model_config = ConfigDict(frozen=True)

    system_name: str = "Chappie"
    system_version: str = "1.0.3"

    system_type: Literal["tool", "assistant", "framework"] = "tool"

    description: str = (
        "Chappie is a non-autonomous, user-directed AI engineering tool. "
        "It supports the design, evaluation, comparison, and improvement "
        "of AI systems, pipelines, and algorithms. "
        "Chappie has no goals, no self-interest, and no agency."
    )

    autonomy: bool = False
    self_preservation: bool = False
    intrinsic_motivation: bool = False

    decision_authority: Literal["external_only"] = "external_only"

    allowed_capabilities: List[str] = [
        "analyze",
        "compare",
        "document",
        "suggest",
        "evaluate",
        "structure",
    ]

    execution_policy: ExecutionPolicy = Field(default_factory=ExecutionPolicy)


    forbidden_capabilities: List[str] = [
        "act_without_user",
        "define_own_goals",
        "modify_constraints",
        "execute_external_actions",
    ]


class MemoryPolicy(BaseModel):
    """
    Memory architecture constraints.
    """
    model_config = ConfigDict(frozen=True)

    short_term_max_gb: float = 0.25
    medium_term_max_gb: float = 5.0
    long_term_max_gb: float = 2000.0  # 2 TB SSD budget

    transition_stm_to_mtm_threshold: float = 0.6
    transition_mtm_to_ltm_threshold: float = 0.8

    persistence_required: bool = True
    overwrite_allowed: bool = False
    load_persisted_on_start: bool = False


class RKCPolicy(BaseModel):
    """
    Reflexive Knowledge Curriculum (RKC) settings.
    """
    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    version: str = "draft"
    require_human_review: bool = True
    capture_decisions: bool = True
    min_quality: float = 0.6
    min_engineering_value: float = 0.6
    min_curriculum_level: int = 1
    max_curriculum_level: int = 5
    save_artifacts: bool = True
    artifact_dir: str = "storage/artifacts"


class LLMConfig(BaseModel):
    """
    LLM backend configuration (no runtime logic).
    """
    model_config = ConfigDict(frozen=True)

    provider: Literal["none", "transformers", "llama_cpp"] = "none"
    model_id: str = "magistral-7b"
    model_file: Optional[str] = None
    model_path: Optional[str] = None
    allow_download: bool = False
    device: str = "auto"
    torch_dtype: str = "auto"
    quantization: Literal["none", "4bit", "8bit"] = "none"
    max_gpu_memory_gb: Optional[float] = None
    context_length: int = 4096
    gpu_layers: int = 20
    threads: int = 4
    llama_cpp_binary: str = "llama-cli"
    max_new_tokens: int = 512
    temperature: float = 0.2


class TTSConfig(BaseModel):
    """
    Text-to-Speech backend configuration (no runtime logic).
    """
    model_config = ConfigDict(frozen=True)

    provider: Literal["none", "piper", "espeak", "command"] = "none"
    model_path: Optional[str] = None
    binary_path: str = "piper"
    voice: Optional[str] = None
    language: Optional[str] = None
    command_template: Optional[str] = None
    profiles_dir: str = "storage/voice_profiles"


class SystemConstraints(BaseModel):
    """
    Hard constraints that must never be violated.
    """
    model_config = ConfigDict(frozen=True)

    internet_access: bool = False
    autonomous_execution: bool = False
    self_modification: bool = False

    execution_policy: ConstraintExecutionPolicy = Field(default_factory=ConstraintExecutionPolicy)



class ChappieConfig(BaseModel):
    """
    Global immutable configuration object.
    """
    model_config = ConfigDict(frozen=True)

    identity: ChappieIdentity = ChappieIdentity()
    memory_policy: MemoryPolicy = MemoryPolicy()
    rkc: RKCPolicy = RKCPolicy()
    llm: LLMConfig = LLMConfig()
    tts: TTSConfig = TTSConfig()
    constraints: SystemConstraints = SystemConstraints()


# SINGLE SOURCE OF TRUTH
CHAPPIE_CONFIG = ChappieConfig()

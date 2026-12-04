"""
Reasoning subsystem for Chappie.

This module contains all logic related to:
- planning
- task decomposition
- verification
- comparison and evaluation

It is intentionally stateless. All state is managed
by memory and core lifecycle components.
"""

from reasoning.planner import Planner
from reasoning.decomposition import Decomposer
from reasoning.verifier import Verifier
from reasoning.ab_compare import ABComparator
from reasoning.rkc import ReflexiveKnowledgeCurriculum

__all__ = [
    "Planner",
    "Decomposer",
    "Verifier",
    "ABComparator",
    "ReflexiveKnowledgeCurriculum",
]

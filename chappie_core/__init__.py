"""
Chappie Core

Der Core stellt die grundlegenden Strukturen bereit:
- Lebenszyklus
- Konfiguration
- Constraints
- Selbstbeschreibung

Kein Zustand, keine Initialisierung – nur Definitionen.
"""

from .config import ChappieConfig
from .constraints import ConstraintKernel
from .self_description import get_self_description
from .lifecycle import LifecycleManager
from .core import ChappieCore
from .execution_pipeline import ExecutionPipeline
from .search_engine import SearchEngine, SearchRecord

__all__ = [
    "ChappieConfig",
    "ConstraintKernel",
    "get_self_description",
    "LifecycleManager",
    "ChappieCore",
    "ExecutionPipeline",
    "SearchEngine",
    "SearchRecord",
]

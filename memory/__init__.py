"""
Memory subsystem for Chappie.

This package implements a layered memory architecture inspired by
human cognition:

- STM (Short-Term Memory)
- MTM (Mid-Term Memory)
- LTM (Long-Term Memory)

Memory is always:
- non-autonomous
- externally scoped
- explicitly managed
"""

from .memory_manager import MemoryManager
from .retrieval import search_records, search_memory, build_memory_context
from .stm import ShortTermMemory
from .mtm import MidTermMemory
from .ltm import LongTermMemory

__all__ = [
    "MemoryManager",
    "ShortTermMemory",
    "MidTermMemory",
    "LongTermMemory",
    "search_records",
    "search_memory",
    "build_memory_context",
]

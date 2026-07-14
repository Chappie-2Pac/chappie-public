from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional


DEFAULT_LEDGER = Path("storage") / "integrity" / "module_hashes.json"


@dataclass
class IntegrityReport:
    path: Path
    status: str
    expected_hash: Optional[str] = None
    actual_hash: Optional[str] = None
    restored: bool = False


class ModuleIntegrityManager:
    def __init__(
        self,
        *,
        ledger_path: Path = DEFAULT_LEDGER,
        restore_callback: Optional[Callable[[Path, str], bool]] = None,
        hash_algorithm: str = "sha256",
    ) -> None:
        self.ledger_path = ledger_path
        self.restore_callback = restore_callback
        self.hash_algorithm = hash_algorithm

    def compute_hash(self, path: Path) -> str:
        h = hashlib.new(self.hash_algorithm)
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def load_ledger(self) -> Dict[str, str]:
        if not self.ledger_path.exists():
            return {}
        try:
            payload = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key): str(value) for key, value in payload.items()}

    def save_ledger(self, data: Dict[str, str]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(json.dumps(data, ensure_ascii=True, indent=2), encoding="utf-8")

    def record_baseline(self, paths: Iterable[Path]) -> Dict[str, str]:
        ledger = self.load_ledger()
        for path in paths:
            if not path.exists():
                continue
            ledger[str(path)] = self.compute_hash(path)
        self.save_ledger(ledger)
        return ledger

    def verify_module(self, path: Path) -> IntegrityReport:
        if not path.exists():
            return IntegrityReport(path=path, status="missing")
        ledger = self.load_ledger()
        expected = ledger.get(str(path))
        actual = self.compute_hash(path)
        if expected is None:
            return IntegrityReport(path=path, status="unknown", actual_hash=actual)
        if expected == actual:
            return IntegrityReport(path=path, status="ok", expected_hash=expected, actual_hash=actual)
        restored = False
        if self.restore_callback:
            try:
                restored = bool(self.restore_callback(path, expected))
            except Exception:
                restored = False
        return IntegrityReport(
            path=path,
            status="mismatch",
            expected_hash=expected,
            actual_hash=actual,
            restored=restored,
        )

    def verify_modules(self, paths: Iterable[Path]) -> List[IntegrityReport]:
        return [self.verify_module(path) for path in paths]

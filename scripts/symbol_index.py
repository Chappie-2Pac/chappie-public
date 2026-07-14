#!/usr/bin/env python3
"""
Generate a symbol index (classes/functions) from CHAPPIE_INVENTORY.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Iterable, List


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate symbol index from CHAPPIE_INVENTORY.json")
    parser.add_argument(
        "--input",
        default="CHAPPIE_INVENTORY.json",
        help="Inventory JSON path (default: CHAPPIE_INVENTORY.json)",
    )
    parser.add_argument("--output", help="Output path (default: stdout)")
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format",
    )
    parser.add_argument(
        "--path-prefix",
        action="append",
        default=[],
        help="Only include files with this prefix (repeatable)",
    )
    parser.add_argument("--include-globals", action="store_true", help="Include module globals")
    parser.add_argument("--include-imports", action="store_true", help="Include imports")
    return parser.parse_args()


def _load_inventory(path: Path) -> List[Dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Inventory JSON is not a dict")
    files = payload.get("files", [])
    if not isinstance(files, list):
        raise ValueError("Inventory JSON has no files list")
    return [item for item in files if isinstance(item, dict)]


def _match_prefix(path: str, prefixes: Iterable[str]) -> bool:
    if not prefixes:
        return True
    return any(path.startswith(prefix) for prefix in prefixes)


def _extract_symbols(item: Dict[str, object]) -> Dict[str, object]:
    classes = sorted((item.get("classes") or {}).keys())
    functions = sorted((item.get("functions") or {}).keys())
    globals_map = item.get("module_globals") or {}
    globals_list = sorted(globals_map.keys()) if isinstance(globals_map, dict) else []
    imports = item.get("imports") or []
    import_list = []
    if isinstance(imports, list):
        for entry in imports:
            if not isinstance(entry, dict):
                continue
            module = str(entry.get("module") or "")
            names = entry.get("names") or []
            if isinstance(names, list):
                names = ", ".join(str(name) for name in names if str(name).strip())
            else:
                names = ""
            if module:
                import_list.append(f"{module}: {names}".strip(": "))
    return {
        "classes": classes,
        "functions": functions,
        "globals": globals_list,
        "imports": import_list,
    }


def _render_markdown(entries: List[Dict[str, object]], include_globals: bool, include_imports: bool) -> str:
    lines: List[str] = []
    lines.append("# Symbol Index")
    lines.append("")
    lines.append(f"Total files: {len(entries)}")
    lines.append("")
    for entry in entries:
        path = str(entry.get("path") or "")
        symbols = entry.get("symbols") or {}
        classes = symbols.get("classes") or []
        functions = symbols.get("functions") or []
        globals_list = symbols.get("globals") or []
        imports = symbols.get("imports") or []
        lines.append(f"## {path}")
        lines.append(f"- classes: {', '.join(classes) if classes else '-'}")
        lines.append(f"- functions: {', '.join(functions) if functions else '-'}")
        if include_globals:
            lines.append(f"- globals: {', '.join(globals_list) if globals_list else '-'}")
        if include_imports:
            lines.append(f"- imports: {', '.join(imports) if imports else '-'}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    args = parse_args()
    inventory_path = Path(args.input).expanduser()
    if not inventory_path.exists():
        print(f"[symbol_index] Missing inventory: {inventory_path}", file=sys.stderr)
        return 1

    files = _load_inventory(inventory_path)
    prefixes = [str(item) for item in args.path_prefix if str(item).strip()]

    entries: List[Dict[str, object]] = []
    for item in files:
        path = str(item.get("path") or "")
        if not path or not _match_prefix(path, prefixes):
            continue
        symbols = _extract_symbols(item)
        entries.append({"path": path, "symbols": symbols})

    entries.sort(key=lambda entry: entry["path"])

    if args.format == "json":
        output = json.dumps(entries, ensure_ascii=True, indent=2)
    else:
        output = _render_markdown(entries, args.include_globals, args.include_imports)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

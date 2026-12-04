#!/usr/bin/env python3
"""
Generate CHAPPIE_INVENTORY.md/json/csv from the current repo state.
Keeps ASCII tree output to avoid Unicode line art.
"""
from __future__ import annotations

import ast
import csv
import fnmatch
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_MD = ROOT / "CHAPPIE_INVENTORY.md"
INVENTORY_JSON = ROOT / "CHAPPIE_INVENTORY.json"
INVENTORY_CSV = ROOT / "CHAPPIE_INVENTORY.csv"
INVENTORY_CONFIG = ROOT / "inventory_config.json"

DEFAULT_EXCLUDE_DIRS = {".venv", ".git", "__pycache__", ".pytest_cache", "unsloth_compiled_cache"}
DEFAULT_EXCLUDE_FILE_PATTERNS = ["*.pyc"]


def load_config() -> Dict[str, List[str]]:
    if not INVENTORY_CONFIG.exists():
        return {
            "exclude_dirs": sorted(DEFAULT_EXCLUDE_DIRS),
            "exclude_file_patterns": list(DEFAULT_EXCLUDE_FILE_PATTERNS),
        }
    try:
        data = json.loads(INVENTORY_CONFIG.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Failed to read {INVENTORY_CONFIG}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{INVENTORY_CONFIG} must contain a JSON object")
    exclude_dirs = data.get("exclude_dirs", sorted(DEFAULT_EXCLUDE_DIRS))
    exclude_file_patterns = data.get(
        "exclude_file_patterns", list(DEFAULT_EXCLUDE_FILE_PATTERNS)
    )
    if not isinstance(exclude_dirs, list) or not all(
        isinstance(item, str) for item in exclude_dirs
    ):
        raise ValueError(f"{INVENTORY_CONFIG} exclude_dirs must be a list of strings")
    if not isinstance(exclude_file_patterns, list) or not all(
        isinstance(item, str) for item in exclude_file_patterns
    ):
        raise ValueError(
            f"{INVENTORY_CONFIG} exclude_file_patterns must be a list of strings"
        )
    return {
        "exclude_dirs": exclude_dirs,
        "exclude_file_patterns": exclude_file_patterns,
    }


CONFIG = load_config()
EXCLUDE_DIRS = set(CONFIG["exclude_dirs"])
EXCLUDE_FILE_PATTERNS = list(CONFIG["exclude_file_patterns"])


def is_excluded_dir(name: str) -> bool:
    return name in EXCLUDE_DIRS


def is_excluded_file(name: str) -> bool:
    return any(fnmatch.fnmatch(name, pattern) for pattern in EXCLUDE_FILE_PATTERNS)


def build_tree(root: Path) -> List[str]:
    lines: List[str] = [str(root)]

    def walk(path: Path, prefix: str = "") -> None:
        entries = []
        for entry in os.scandir(path):
            name = entry.name
            if entry.is_dir(follow_symlinks=False):
                if is_excluded_dir(name):
                    continue
            else:
                if is_excluded_file(name):
                    continue
            entries.append(entry)

        dirs = sorted(
            [e for e in entries if e.is_dir(follow_symlinks=False)],
            key=lambda e: e.name,
        )
        files = sorted(
            [e for e in entries if not e.is_dir(follow_symlinks=False)],
            key=lambda e: e.name,
        )
        entries_sorted = dirs + files

        for index, entry in enumerate(entries_sorted):
            is_last = index == len(entries_sorted) - 1
            connector = "`--" if is_last else "|--"
            lines.append(f"{prefix}{connector} {entry.name}")
            if entry.is_dir(follow_symlinks=False):
                extension = "    " if is_last else "|   "
                walk(Path(entry.path), prefix + extension)

    walk(root)
    return lines


def iter_py_files(root: Path) -> List[Path]:
    py_files: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not is_excluded_dir(d)]
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            if is_excluded_file(filename):
                continue
            py_files.append(Path(dirpath) / filename)
    return py_files


def module_name_from_path(rel_path: Path) -> str:
    parts = rel_path.with_suffix("").parts
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def package_for_module(module_name: str, rel_path: Path) -> str:
    if rel_path.name == "__init__.py":
        return module_name
    if "." in module_name:
        return module_name.rsplit(".", 1)[0]
    return ""


def resolve_import_from(node: ast.ImportFrom, package: str) -> List[str]:
    modules: List[str] = []
    level = node.level or 0
    if level > 0:
        parts = package.split(".") if package else []
        keep = len(parts) - (level - 1)
        if keep < 0:
            keep = 0
        base_parts = parts[:keep]
        if node.module:
            mod = ".".join(base_parts + [node.module]) if base_parts else node.module
            modules.append(mod)
        else:
            for alias in node.names:
                mod = ".".join(base_parts + [alias.name]) if base_parts else alias.name
                modules.append(mod)
    else:
        if node.module:
            modules.append(node.module)
        else:
            for alias in node.names:
                modules.append(alias.name)
    return modules


def extract_imports(py_path: Path, rel_path: Path, module_name: str) -> List[str]:
    try:
        source = py_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception:
        return []

    package = package_for_module(module_name, rel_path)
    modules: List[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            modules.extend(resolve_import_from(node, package))
    return modules


def build_import_graph(root: Path) -> List[str]:
    py_files = iter_py_files(root)
    rel_paths = [p.relative_to(root) for p in py_files]

    module_names = {rel_path: module_name_from_path(rel_path) for rel_path in rel_paths}
    internal_modules = {name for name in module_names.values() if name}
    internal_toplevel = {name.split(".")[0] for name in internal_modules}

    def classify(mod: str) -> str:
        if mod in internal_modules:
            return "internal"
        top = mod.split(".")[0]
        if top in internal_toplevel:
            return "internal"
        return "external"

    lines = ["## Internal Import Graph", "- Imports by file:"]

    for rel_path in sorted(rel_paths, key=lambda p: p.as_posix()):
        module_name = module_names[rel_path]
        imports = extract_imports(root / rel_path, rel_path, module_name)
        internal: List[str] = []
        external: List[str] = []
        seen_internal = set()
        seen_external = set()

        for mod in imports:
            if not mod:
                continue
            category = classify(mod)
            if category == "internal":
                if mod not in seen_internal:
                    internal.append(mod)
                    seen_internal.add(mod)
            else:
                if mod not in seen_external:
                    external.append(mod)
                    seen_external.add(mod)

        internal_str = ", ".join(internal) if internal else "<none>"
        external_str = ", ".join(external) if external else "<none>"

        lines.append(f"  - {rel_path.as_posix()}:")
        lines.append(f"    - internal: {internal_str}")
        lines.append(f"    - external: {external_str}")

    return lines


def build_inventory_md() -> str:
    tree_lines = build_tree(ROOT)
    import_lines = build_import_graph(ROOT)
    excluded_items = [*sorted(EXCLUDE_DIRS), *EXCLUDE_FILE_PATTERNS]
    excluded = ", ".join(excluded_items) if excluded_items else "<none>"
    content = [
        "# Chappie Project Inventory",
        "",
        "## Scope",
        f"- Root: {ROOT}",
        f"- Config: {INVENTORY_CONFIG.name} (optional)",
        f"- Excluded: {excluded}",
        "",
        "## Directory Structure",
        *tree_lines,
        "",
        *import_lines,
        "",
    ]
    return "\n".join(content)


def expr_to_str(node: Optional[ast.AST]) -> Optional[str]:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def annotation_to_str(node: Optional[ast.AST]) -> Optional[str]:
    if node is None:
        return None
    return expr_to_str(node)


def annotation_is_optional(ann: Optional[str]) -> bool:
    if not ann:
        return False
    return "Optional" in ann or "None" in ann


def build_param_list(args: ast.arguments) -> List[Dict[str, Any]]:
    params: List[Dict[str, Any]] = []

    pos_args = list(args.posonlyargs) + list(args.args)
    pos_defaults = [None] * (len(pos_args) - len(args.defaults)) + list(args.defaults)
    for arg, default in zip(pos_args, pos_defaults):
        default_str = expr_to_str(default) if default is not None else None
        annotation_str = annotation_to_str(arg.annotation)
        optional = default is not None or annotation_is_optional(annotation_str)
        params.append(
            {
                "name": arg.arg,
                "default": default_str,
                "annotation": annotation_str,
                "optional": optional,
                "kind": "positional",
            }
        )

    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        default_str = expr_to_str(default) if default is not None else None
        annotation_str = annotation_to_str(arg.annotation)
        optional = default is not None or annotation_is_optional(annotation_str)
        params.append(
            {
                "name": arg.arg,
                "default": default_str,
                "annotation": annotation_str,
                "optional": optional,
                "kind": "kwonly",
            }
        )

    return params


def self_attr_name(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if node.value.id == "self":
            return node.attr
    return None


def expr_uses_optional_param(node: ast.AST, optional_params: set[str]) -> bool:
    for subnode in ast.walk(node):
        if isinstance(subnode, ast.Name) and subnode.id in optional_params:
            return True
    return False


def is_optional_expr(node: Optional[ast.AST], optional_params: set[str]) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Constant) and node.value is None:
        return True
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return True
    if expr_uses_optional_param(node, optional_params):
        return True
    return False


class FunctionAnalyzer(ast.NodeVisitor):
    def __init__(self, global_names: set[str]):
        self.global_names = global_names
        self.global_uses: set[str] = set()
        self.self_attr_uses: set[str] = set()
        self.self_attr_assigns: dict[str, list[tuple[Optional[ast.AST], int]]] = defaultdict(
            list
        )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and node.id in self.global_names:
            self.global_uses.add(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        attr = self_attr_name(node)
        if attr and isinstance(node.ctx, ast.Load):
            self.self_attr_uses.add(attr)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            attr = self_attr_name(target)
            if attr:
                self.self_attr_assigns[attr].append((node.value, node.lineno))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        attr = self_attr_name(node.target)
        if attr:
            self.self_attr_assigns[attr].append((node.value, node.lineno))
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        attr = self_attr_name(node.target)
        if attr:
            self.self_attr_assigns[attr].append((node.value, node.lineno))
            self.self_attr_uses.add(attr)
        self.generic_visit(node)


def analyze_function(node: ast.AST, global_names: set[str]):
    params = build_param_list(node.args)
    analyzer = FunctionAnalyzer(global_names)
    for stmt in node.body:
        analyzer.visit(stmt)
    return params, analyzer.global_uses, analyzer.self_attr_uses, analyzer.self_attr_assigns


def build_inventory_json_csv() -> Dict[str, Any]:
    py_files = iter_py_files(ROOT)
    rel_paths = [p.relative_to(ROOT) for p in py_files]
    module_names = {rel_path: module_name_from_path(rel_path) for rel_path in rel_paths}
    internal_modules = {name for name in module_names.values() if name}
    internal_toplevel = {name.split(".")[0] for name in internal_modules}

    def resolve_import_from_json(node: ast.ImportFrom, package: str) -> List[str]:
        return resolve_import_from(node, package)

    def classify_module(mod: str) -> str:
        if mod in internal_modules:
            return "internal"
        top = mod.split(".")[0]
        if top in internal_toplevel:
            return "internal"
        return "external"

    file_entries: List[Dict[str, Any]] = []

    for rel_path in sorted(rel_paths, key=lambda p: p.as_posix()):
        py_path = ROOT / rel_path
        try:
            source = py_path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except Exception:
            continue

        module_globals: Dict[str, Dict[str, Any]] = {}
        module_functions: Dict[str, List[Dict[str, Any]]] = {}
        classes: Dict[str, Dict[str, Any]] = {}
        imports: List[Dict[str, Any]] = []

        global_names: set[str] = set()

        module_level_functions: List[ast.AST] = []
        class_defs: List[ast.ClassDef] = []

        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(
                        {
                            "module": alias.name,
                            "names": [alias.name],
                            "level": 0,
                            "resolved": alias.name,
                            "category": classify_module(alias.name),
                        }
                    )
            elif isinstance(node, ast.ImportFrom):
                module = node.module
                names = [alias.name for alias in node.names]
                resolved_modules = resolve_import_from_json(
                    node, module_name_from_path(rel_path)
                )
                resolved = resolved_modules[0] if resolved_modules else module or ""
                imports.append(
                    {
                        "module": module or names[0],
                        "names": names,
                        "level": node.level or 0,
                        "resolved": resolved,
                        "category": classify_module(resolved),
                    }
                )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        name = target.id
                        global_names.add(name)
                        module_globals[name] = {
                            "line": node.lineno,
                            "annotation": None,
                            "value": expr_to_str(node.value),
                            "optional": True,
                            "expected_by": [],
                        }
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    global_names.add(name)
                    module_globals[name] = {
                        "line": node.lineno,
                        "annotation": annotation_to_str(node.annotation),
                        "value": expr_to_str(node.value) if node.value is not None else None,
                        "optional": True,
                        "expected_by": [],
                    }
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                module_level_functions.append(node)
            elif isinstance(node, ast.ClassDef):
                class_defs.append(node)

        # Analyze module-level functions
        for func in module_level_functions:
            params, global_uses, _, _ = analyze_function(func, global_names)
            module_functions[func.name] = params
            for gname in global_uses:
                expected = module_globals.get(gname, {}).get("expected_by")
                if expected is not None and func.name not in expected:
                    expected.append(func.name)

        # Analyze classes and methods
        for cls in class_defs:
            class_attrs: Dict[str, Dict[str, Any]] = {}
            instance_attrs: Dict[str, Dict[str, Any]] = {}
            methods: Dict[str, List[Dict[str, Any]]] = {}
            attr_expected_by: Dict[str, List[str]] = defaultdict(list)

            method_nodes: List[ast.AST] = []
            for item in cls.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    name = item.target.id
                    ann = annotation_to_str(item.annotation)
                    value = expr_to_str(item.value) if item.value is not None else None
                    class_attrs[name] = {
                        "line": item.lineno,
                        "annotation": ann,
                        "value": value,
                        "optional": bool(value is not None) or annotation_is_optional(ann),
                        "expected_by": [],
                    }
                elif isinstance(item, ast.Assign):
                    for target in item.targets:
                        if isinstance(target, ast.Name):
                            name = target.id
                            value = expr_to_str(item.value)
                            class_attrs[name] = {
                                "line": item.lineno,
                                "annotation": None,
                                "value": value,
                                "optional": True,
                                "expected_by": [],
                            }
                elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    method_nodes.append(item)

            for method in method_nodes:
                params, global_uses, self_uses, self_assigns = analyze_function(
                    method, global_names
                )
                methods[method.name] = params

                for gname in global_uses:
                    expected = module_globals.get(gname, {}).get("expected_by")
                    if expected is not None:
                        ref = f"{cls.name}.{method.name}"
                        if ref not in expected:
                            expected.append(ref)

                for attr in self_uses:
                    ref = f"{cls.name}.{method.name}"
                    if ref not in attr_expected_by[attr]:
                        attr_expected_by[attr].append(ref)

                optional_params = {p["name"] for p in params if p["optional"]}
                for attr, assigns in self_assigns.items():
                    for value_node, line in assigns:
                        if attr not in instance_attrs:
                            instance_attrs[attr] = {
                                "set_by": [],
                                "line": line,
                                "value": expr_to_str(value_node),
                                "optional": is_optional_expr(value_node, optional_params),
                                "expected_by": [],
                            }
                        else:
                            if is_optional_expr(value_node, optional_params):
                                instance_attrs[attr]["optional"] = True
                        if method.name not in instance_attrs[attr]["set_by"]:
                            instance_attrs[attr]["set_by"].append(method.name)

            for attr, info in class_attrs.items():
                info["expected_by"] = attr_expected_by.get(attr, [])
            for attr, info in instance_attrs.items():
                info["expected_by"] = attr_expected_by.get(attr, [])

            classes[cls.name] = {
                "class_attrs": class_attrs,
                "instance_attrs": instance_attrs,
                "methods": methods,
            }

        entry = {
            "path": rel_path.as_posix(),
            "module_globals": module_globals,
            "functions": module_functions,
            "classes": classes,
            "imports": imports,
        }
        file_entries.append(entry)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "root": str(ROOT),
        "excluded": [
            ".pytest_cache",
            ".venv",
            "__pycache__",
            ".git",
            "*.pyc",
            "unsloth_compiled_cache",
        ],
        "files": file_entries,
    }


def write_inventory_json_csv(payload: Dict[str, Any]) -> None:
    INVENTORY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    with INVENTORY_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "file",
                "kind",
                "class",
                "function",
                "name",
                "optional",
                "annotation",
                "default",
                "set_by",
                "expected_by",
                "line",
            ]
        )

        for entry in payload["files"]:
            file_path = entry["path"]

            globals_items = sorted(
                entry["module_globals"].items(),
                key=lambda item: item[1].get("line") or 0,
            )
            for name, info in globals_items:
                optional = "optional" if info.get("optional") else "required"
                annotation = info.get("annotation") or ""
                value = info.get("value") or ""
                expected_by = info.get("expected_by") or []
                expected = ", ".join(expected_by) if expected_by else "<none>"
                line = str(info.get("line") or "")
                set_by = f"module assignment (line {line})" if line else "module assignment"
                writer.writerow(
                    [
                        file_path,
                        "module_global",
                        "",
                        "",
                        name,
                        optional,
                        annotation,
                        value,
                        set_by,
                        expected,
                        line,
                    ]
                )

            for class_name, class_info in entry["classes"].items():
                class_attrs = sorted(
                    class_info["class_attrs"].items(),
                    key=lambda item: item[1].get("line") or 0,
                )
                for name, info in class_attrs:
                    optional = "optional" if info.get("optional") else "required"
                    annotation = info.get("annotation") or ""
                    value = info.get("value") or ""
                    expected_by = info.get("expected_by") or []
                    expected = ", ".join(expected_by) if expected_by else "<none>"
                    line = str(info.get("line") or "")
                    set_by = f"class body (line {line})" if line else "class body"
                    writer.writerow(
                        [
                            file_path,
                            "class_attr",
                            class_name,
                            "",
                            name,
                            optional,
                            annotation,
                            value,
                            set_by,
                            expected,
                            line,
                        ]
                    )

                instance_attrs = sorted(
                    class_info["instance_attrs"].items(),
                    key=lambda item: item[1].get("line") or 0,
                )
                for name, info in instance_attrs:
                    optional = "optional" if info.get("optional") else "required"
                    value = info.get("value") or ""
                    set_by_list = info.get("set_by") or []
                    set_by = ", ".join(set_by_list) if set_by_list else ""
                    expected_by = info.get("expected_by") or []
                    expected = ", ".join(expected_by) if expected_by else "<none>"
                    line = str(info.get("line") or "")
                    writer.writerow(
                        [
                            file_path,
                            "instance_attr",
                            class_name,
                            "",
                            name,
                            optional,
                            "",
                            value,
                            set_by,
                            expected,
                            line,
                        ]
                    )

                for method_name, params in class_info["methods"].items():
                    for param in params:
                        optional = "optional" if param.get("optional") else "required"
                        annotation = param.get("annotation") or ""
                        default = param.get("default") or ""
                        writer.writerow(
                            [
                                file_path,
                                "method_param",
                                class_name,
                                method_name,
                                param.get("name") or "",
                                optional,
                                annotation,
                                default,
                                f"method {class_name}.{method_name}",
                                "<callers>",
                                "",
                            ]
                        )

            for func_name, params in entry["functions"].items():
                for param in params:
                    optional = "optional" if param.get("optional") else "required"
                    annotation = param.get("annotation") or ""
                    default = param.get("default") or ""
                    writer.writerow(
                        [
                            file_path,
                            "function_param",
                            "",
                            func_name,
                            param.get("name") or "",
                            optional,
                            annotation,
                            default,
                            f"function {func_name}",
                            "<callers>",
                            "",
                        ]
                    )


def main() -> None:
    INVENTORY_MD.write_text(build_inventory_md(), encoding="utf-8")
    payload = build_inventory_json_csv()
    write_inventory_json_csv(payload)


if __name__ == "__main__":
    main()

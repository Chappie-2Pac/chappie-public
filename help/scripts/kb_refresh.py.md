# kb_refresh.py

Refresh deterministic LLM knowledge bases (docs + code).

## Usage
```bash
python scripts/kb_refresh.py --docs --code
```

Docs only:
```bash
python scripts/kb_refresh.py --docs --no-build --no-dedup
```

Verify outputs:
```bash
python scripts/kb_refresh.py --docs --code --verify-only
```

## Notes
- Docs KB defaults to `storage/llm/knowledge_base.jsonl`.
- Code KB defaults to `storage/llm/knowledge_base_code.jsonl`.
- Sources can be overridden via `--docs-source` / `--code-source` (repeatable).

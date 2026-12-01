# Rust Engine Tools

The Rust engines are the default implementations for chunking and
deduplication in Chappie. The Python implementations remain available as an
explicit compatibility override.

Build (requires Rust + Cargo):
```
cd rust_tools/chappie_chunk_engine
cargo build --release --offline

cd ../chappie_dedup_engine
cargo build --release --offline
```

Use in pipeline:
```
python scripts/run_chappie.py --mode llm-pipeline \
  --pipeline-chunk-engine rust \
  --pipeline-chunk-engine-bin rust_tools/chappie_chunk_engine/target/release/chappie_chunk_engine \
  --pipeline-dedup-engine rust \
  --pipeline-dedup-engine-bin rust_tools/chappie_dedup_engine/target/release/chappie_dedup_engine
```

When the binaries are absent, Chappie attempts a local offline Cargo release build.
If Cargo, a binary, or the required local tokenizer is unavailable, the
pipeline records and reports a Python fallback. Select the Python engines
explicitly with `--pipeline-chunk-engine python` and/or
`--pipeline-dedup-engine python`.

Cargo is separate from the Python `.venv`. The pipeline also searches
`CARGO_HOME/bin/cargo`, `.venv/bin/cargo`, and the standard `~/.cargo/bin/cargo`
location when Cargo is not on `PATH`.

Both engines preserve source provenance and emit `chunk_index`/`chunk_total`
metadata so full teaching extraction and resume can distinguish nested chunks.

Notes:
- Chunk engine needs a local tokenizer.json path (no network downloads).
- Dedup engine mirrors the Python logic (exact + near via Jaccard).

Tokenizer hint:
- Set `CHAPPIE_TOKENIZER_JSON=/path/to/tokenizer.json` when using the rust chunk engine.

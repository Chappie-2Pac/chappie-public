# Rust Engine Tools

The Rust engines are the default implementations for chunking and
deduplication in Chappie. The Python implementations remain available as an
explicit compatibility override.

Build (requires Rust + Cargo):
```
cd rust_tools/chappie_chunk_engine
cargo fetch --locked
cargo build --release --locked --offline

cd ../chappie_dedup_engine
cargo fetch --locked
cargo build --release --locked --offline
```

The locked engines require Rust/Cargo 1.75 or newer. The lockfiles use the
Cargo v3 format so the toolchain shipped by supported Ubuntu 22.04 updates can
read them. `scripts/bootstrap_chappie.py` checks this minimum before building;
`--skip-rust` is the explicit escape hatch for a Python-only test environment.

Use in pipeline:
```
python scripts/run_chappie.py --mode llm-pipeline \
  --pipeline-chunk-engine rust \
  --pipeline-chunk-engine-bin rust_tools/chappie_chunk_engine/target/release/chappie_chunk_engine \
  --pipeline-dedup-engine rust \
  --pipeline-dedup-engine-bin rust_tools/chappie_dedup_engine/target/release/chappie_dedup_engine
```

The standard bootstrap installs/fetches the Rust toolchain and builds both
engines. When a binary is absent, Chappie attempts a local locked offline
Cargo release build. The chunk engine uses a deterministic whitespace
fallback when no local tokenizer is available; a tokenizer is optional and
can be supplied for model-token boundaries. Select the Python engines
explicitly with `--pipeline-chunk-engine python` and/or
`--pipeline-dedup-engine python`.

Cargo is separate from the Python `.venv`. The pipeline also searches
`CARGO_HOME/bin/cargo`, `.venv/bin/cargo`, and the standard `~/.cargo/bin/cargo`
location when Cargo is not on `PATH`.

Both engines preserve source provenance and emit `chunk_index`/`chunk_total`
metadata so full teaching extraction and resume can distinguish nested chunks.

Notes:
- Chunk engine accepts an optional local tokenizer.json path (no network downloads).
- Dedup engine mirrors the Python logic (exact + near via Jaccard).

Tokenizer hint:
- Set `CHAPPIE_TOKENIZER_JSON=/path/to/tokenizer.json` when using the rust chunk engine.

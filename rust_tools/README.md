# Rust Tools

Optional high-performance engines for chunking and deduplication.

Build (requires Rust + Cargo):
```
cd rust_tools/chappie_chunk_engine
cargo build --release

cd ../chappie_dedup_engine
cargo build --release
```

Use in pipeline:
```
python scripts/run_chappie.py --mode llm-pipeline \
  --pipeline-chunk-engine rust \
  --pipeline-chunk-engine-bin rust_tools/chappie_chunk_engine/target/release/chappie_chunk_engine \
  --pipeline-dedup-engine rust \
  --pipeline-dedup-engine-bin rust_tools/chappie_dedup_engine/target/release/chappie_dedup_engine
```

Notes:
- Chunk engine needs a local tokenizer.json path (no network downloads).
- Dedup engine mirrors the Python logic (exact + near via Jaccard).

Tokenizer hint:
- Set `CHAPPIE_TOKENIZER_JSON=/path/to/tokenizer.json` when using the rust chunk engine.

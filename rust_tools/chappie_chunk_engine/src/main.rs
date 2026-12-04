use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};

use clap::Parser;
use serde_json::{json, Map, Value};
use sha1::{Digest, Sha1};
use tokenizers::Tokenizer;

#[derive(Parser, Debug)]
#[command(name = "chappie_chunk_engine")]
struct Args {
    #[arg(long)]
    input: String,
    #[arg(long)]
    output: String,
    #[arg(long, default_value = "single")]
    output_mode: String,
    #[arg(long, default_value = "")]
    output_dir: String,
    #[arg(long, default_value_t = 1024)]
    chunk_size: usize,
    #[arg(long, default_value_t = 128)]
    overlap: usize,
    #[arg(long, default_value_t = 50)]
    min_tokens: usize,
    #[arg(long, default_value = "")]
    tokenizer: String,
}

fn safe_output_name(value: &str) -> String {
    let raw = if value.is_empty() { "source" } else { value };
    let stem = Path::new(raw)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or(raw);
    let safe: String = stem
        .chars()
        .map(|ch| {
            if ch.is_alphanumeric() || ch == '-' || ch == '_' {
                ch
            } else {
                '_'
            }
        })
        .collect();
    let safe = safe.trim_matches('_');
    let safe = if safe.is_empty() { "source" } else { safe };
    let mut hasher = Sha1::new();
    hasher.update(raw.as_bytes());
    let digest = hex::encode(&hasher.finalize())[..12].to_string();
    format!("{}_{}.jsonl", safe, digest)
}

fn clean_text(text: &str) -> Option<String> {
    if text.contains('\0') || text.contains('\u{FFFD}') {
        return None;
    }
    let mut out = text.trim_start_matches('\u{FEFF}').to_string();
    out = out.replace("\r\n", "\n");
    out = out.replace('\r', "\n");
    while out.contains("\n\n\n") {
        out = out.replace("\n\n\n", "\n\n");
    }
    while out.contains("  ") || out.contains("\t\t") {
        out = out.replace("  ", " ");
        out = out.replace("\t\t", "\t");
    }
    Some(out.trim().to_string())
}

fn chunk_tokens(
    tokens: &[u32],
    chunk_size: usize,
    overlap: usize,
    min_tokens: usize,
) -> Vec<Vec<u32>> {
    let mut chunks = Vec::new();
    let mut start = 0usize;
    let n = tokens.len();
    while start < n {
        let end = std::cmp::min(start + chunk_size, n);
        let chunk = tokens[start..end].to_vec();
        if chunk.len() < min_tokens {
            break;
        }
        chunks.push(chunk);
        if chunk_size <= overlap {
            break;
        }
        start += chunk_size - overlap;
    }
    chunks
}

fn chunk_words<'a>(
    words: &[&'a str],
    chunk_size: usize,
    overlap: usize,
    min_tokens: usize,
) -> Vec<String> {
    let mut chunks = Vec::new();
    let mut start = 0usize;
    let n = words.len();
    while start < n {
        let end = std::cmp::min(start + chunk_size, n);
        let chunk = &words[start..end];
        if chunk.len() < min_tokens {
            break;
        }
        chunks.push(chunk.join(" "));
        if chunk_size <= overlap {
            break;
        }
        start += chunk_size - overlap;
    }
    chunks
}

fn extract_text(item: &Value) -> Option<String> {
    if let Some(v) = item.get("extracted_text").and_then(|v| v.as_str()) {
        return Some(v.to_string());
    }
    if let Some(v) = item.get("text").and_then(|v| v.as_str()) {
        return Some(v.to_string());
    }
    None
}

fn extract_source(item: &Value, fallback: &str) -> String {
    for key in ["source_path", "path", "source_name", "name"] {
        if let Some(v) = item.get(key).and_then(|v| v.as_str()) {
            if !v.trim().is_empty() {
                return v.trim().to_string();
            }
        }
    }
    fallback.to_string()
}

fn preserve_parent_span(map: &mut Map<String, Value>) {
    let mut had_parent_span = false;
    if let Some(value) = map.remove("char_start") {
        map.insert("source_chunk_char_start".to_string(), value);
        had_parent_span = true;
    }
    if let Some(value) = map.remove("char_end") {
        map.insert("source_chunk_char_end".to_string(), value);
        had_parent_span = true;
    }
    let locator_has_span = map
        .get("source_locator")
        .and_then(Value::as_object)
        .map(|locator| locator.contains_key("char_start") || locator.contains_key("char_end"))
        .unwrap_or(false);
    if locator_has_span {
        if let Some(locator) = map.remove("source_locator") {
            map.insert("source_chunk_locator".to_string(), locator);
        }
        had_parent_span = true;
    }
    if had_parent_span {
        for (old, new) in [
            ("citation", "source_chunk_citation"),
            ("source_excerpt_sha256", "source_chunk_excerpt_sha256"),
        ] {
            if let Some(value) = map.remove(old) {
                map.insert(new.to_string(), value);
            }
        }
    }
    map.insert(
        "chunk_span_scope".to_string(),
        json!("input_record_text"),
    );
}

fn iter_inputs(input_path: &Path) -> Vec<PathBuf> {
    if input_path.is_dir() {
        let mut items: Vec<PathBuf> = fs::read_dir(input_path)
            .unwrap()
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().and_then(|s| s.to_str()) == Some("jsonl"))
            .collect();
        items.sort();
        return items;
    }
    vec![input_path.to_path_buf()]
}

fn main() -> anyhow::Result<()> {
    let args = Args::parse();
    let output_mode = args.output_mode.to_lowercase();
    if output_mode != "single" && output_mode != "per-file" {
        anyhow::bail!("Unsupported output mode: {}", args.output_mode);
    }
    if args.chunk_size == 0 {
        anyhow::bail!("chunk-size must be greater than zero");
    }
    if args.overlap >= args.chunk_size {
        anyhow::bail!("overlap must be smaller than chunk-size");
    }
    if args.min_tokens == 0 || args.min_tokens > args.chunk_size {
        anyhow::bail!("min-tokens must be between 1 and chunk-size");
    }
    let input_path = PathBuf::from(&args.input);
    let output_path = PathBuf::from(&args.output);
    if !input_path.exists() {
        anyhow::bail!("Missing input: {}", input_path.display());
    }

    let tokenizer = if args.tokenizer.trim().is_empty() {
        None
    } else {
        let tokenizer_path = PathBuf::from(&args.tokenizer);
        if !tokenizer_path.exists() {
            eprintln!(
                "Tokenizer path not found; using deterministic whitespace chunking: {}",
                tokenizer_path.display()
            );
            None
        } else {
            Some(
                Tokenizer::from_file(&tokenizer_path)
                    .map_err(|e| anyhow::anyhow!("Tokenizer load failed: {e}"))?,
            )
        }
    };
    if tokenizer.is_none() {
        eprintln!("Using deterministic whitespace chunking because no tokenizer was supplied");
    }

    let mut output_dir: Option<PathBuf> = None;
    if output_mode == "per-file" {
        if !args.output_dir.is_empty() {
            output_dir = Some(PathBuf::from(&args.output_dir));
        } else {
            output_dir = Some(
                output_path
                    .parent()
                    .unwrap_or_else(|| Path::new("."))
                    .join("train_chunks"),
            );
        }
        if let Some(dir) = &output_dir {
            fs::create_dir_all(dir)?;
        }
    } else {
        if let Some(parent) = output_path.parent() {
            fs::create_dir_all(parent)?;
        }
    }

    let mut out_handle: Option<BufWriter<File>> = None;
    if output_mode == "single" {
        out_handle = Some(BufWriter::new(File::create(&output_path)?));
    }

    let mut handles: HashMap<String, BufWriter<File>> = HashMap::new();
    let mut opened: HashSet<String> = HashSet::new();
    let mut invalid_json = 0usize;
    let mut missing_text = 0usize;
    let mut short_text = 0usize;
    let mut quarantined_integrity = 0usize;

    for input_file in iter_inputs(&input_path) {
        let reader = BufReader::new(File::open(&input_file)?);
        for line in reader.lines() {
            let line = line?;
            if line.trim().is_empty() {
                continue;
            }
            let value: Value = match serde_json::from_str(&line) {
                Ok(v) => v,
                Err(_) => {
                    invalid_json += 1;
                    continue;
                }
            };
            let raw_text = match extract_text(&value) {
                Some(t) => t,
                None => {
                    missing_text += 1;
                    continue;
                }
            };
            let text = match clean_text(&raw_text) {
                Some(text) => text,
                None => {
                    quarantined_integrity += 1;
                    continue;
                }
            };
            if text.is_empty() {
                missing_text += 1;
                continue;
            }
            let chunk_texts: Vec<String> = if let Some(tokenizer) = tokenizer.as_ref() {
                let encoding = tokenizer
                    .encode(text.clone(), false)
                    .map_err(|e| anyhow::anyhow!("tokenize failed: {e}"))?;
                let tokens = encoding.get_ids().to_vec();
                if tokens.len() < args.min_tokens {
                    short_text += 1;
                    continue;
                }
                chunk_tokens(&tokens, args.chunk_size, args.overlap, args.min_tokens)
                    .into_iter()
                    .map(|chunk_ids| {
                        tokenizer
                            .decode(&chunk_ids, true)
                            .map_err(|e| anyhow::anyhow!("decode failed: {e}"))
                    })
                    .collect::<anyhow::Result<Vec<_>>>()?
            } else {
                let words: Vec<&str> = text.split_whitespace().collect();
                if words.len() < args.min_tokens {
                    short_text += 1;
                    continue;
                }
                chunk_words(&words, args.chunk_size, args.overlap, args.min_tokens)
            };
            let source_key = extract_source(&value, input_file.to_string_lossy().as_ref());
            let chunk_total = chunk_texts.len();

            for (chunk_position, chunk_text) in chunk_texts.into_iter().enumerate() {
                // Preserve the input record's provenance and attach a fresh
                // index for the tokenizer chunks.  Older versions emitted
                // only text/source_path, which made full teaching resume
                // treat every chunk from one source as the same record.
                let mut payload = value.clone();
                if let Some(map) = payload.as_object_mut() {
                    // Any char range on the input belongs to the parent
                    // record. Never leave it attached to newly generated
                    // chunks as if it described their text.
                    preserve_parent_span(map);
                    if let Some(original) = map.get("chunk_index").cloned() {
                        map.insert("source_chunk_index".to_string(), original);
                    }
                    if let Some(original) = map
                        .get("chunk_total")
                        .cloned()
                        .or_else(|| map.get("chunk_count").cloned())
                    {
                        map.insert("source_chunk_total".to_string(), original);
                    }
                    if !map.contains_key("source_file") {
                        let source_file = Path::new(&source_key)
                            .file_name()
                            .and_then(|name| name.to_str())
                            .unwrap_or("source");
                        map.insert("source_file".to_string(), json!(source_file));
                    }
                    map.insert("text".to_string(), json!(chunk_text));
                    map.insert("source_path".to_string(), json!(source_key.clone()));
                    map.insert("chunk_index".to_string(), json!(chunk_position + 1));
                    map.insert("chunk_total".to_string(), json!(chunk_total));
                }

                if output_mode == "single" {
                    if let Some(handle) = out_handle.as_mut() {
                        writeln!(handle, "{}", payload)?;
                    }
                } else if let Some(dir) = &output_dir {
                    let name = safe_output_name(&source_key);
                    if !handles.contains_key(&name) {
                        let mode = if opened.contains(&name) { "a" } else { "w" };
                        let file = if mode == "a" {
                            fs::OpenOptions::new()
                                .create(true)
                                .append(true)
                                .open(dir.join(&name))?
                        } else {
                            File::create(dir.join(&name))?
                        };
                        handles.insert(name.clone(), BufWriter::new(file));
                        opened.insert(name.clone());
                    }
                    if let Some(handle) = handles.get_mut(&name) {
                        writeln!(handle, "{}", payload)?;
                    }
                }
            }
        }
    }

    for (_k, mut handle) in handles {
        handle.flush()?;
    }
    if let Some(mut handle) = out_handle {
        handle.flush()?;
    }

    if invalid_json > 0 {
        anyhow::bail!(
            "Input contains {} invalid JSON line(s); refusing to report a successful chunk run",
            invalid_json
        );
    }
    eprintln!(
        "Chunk input summary: missing_text={}, below_min_tokens={}, quarantined_integrity={}",
        missing_text, short_text, quarantined_integrity
    );

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clean_text_quarantines_unsafe_markers() {
        assert_eq!(clean_text("alpha\0 beta"), None);
        assert_eq!(clean_text("alpha � beta"), None);
    }

    #[test]
    fn clean_text_strips_bom_and_normalizes_line_endings_and_spacing() {
        let value = clean_text("\u{FEFF}  alpha\r\n\r\n\r\nbeta\t\t gamma  ");
        assert_eq!(value, Some("alpha\n\nbeta\t gamma".to_string()));
    }

    #[test]
    fn chunk_tokens_respects_overlap_and_drops_short_tail() {
        let chunks = chunk_tokens(&(1..=10).collect::<Vec<_>>(), 4, 1, 2);
        assert_eq!(
            chunks,
            vec![vec![1, 2, 3, 4], vec![4, 5, 6, 7], vec![7, 8, 9, 10],]
        );
    }

    #[test]
    fn chunk_tokens_keeps_a_valid_shorter_final_chunk() {
        let chunks = chunk_tokens(&(1..=7).collect::<Vec<_>>(), 4, 2, 3);
        assert_eq!(
            chunks,
            vec![vec![1, 2, 3, 4], vec![3, 4, 5, 6], vec![5, 6, 7]]
        );
    }

    #[test]
    fn chunk_words_provides_a_deterministic_tokenizer_free_fallback() {
        let chunks = chunk_words(&["one", "two", "three", "four", "five"], 3, 1, 2);
        assert_eq!(chunks, vec!["one two three", "three four five"]);
    }

    #[test]
    fn safe_output_name_is_stable_and_filesystem_friendly() {
        let name = safe_output_name("a path/report v1.txt");
        assert!(name.starts_with("report_v1_"));
        assert!(name.ends_with(".jsonl"));
        assert!(name
            .chars()
            .all(|ch| ch.is_ascii_alphanumeric() || "_-.".contains(ch)));
    }

    #[test]
    fn extract_source_prefers_nonempty_provenance_fields() {
        let value = serde_json::json!({"source_path": "  ", "path": "docs/source.txt"});
        assert_eq!(extract_source(&value, "fallback.jsonl"), "docs/source.txt");
        assert_eq!(
            extract_source(&serde_json::json!({}), "fallback.jsonl"),
            "fallback.jsonl"
        );
    }

    #[test]
    fn parent_source_ranges_are_not_reused_for_new_chunks() {
        let mut map = Map::new();
        map.insert("char_start".to_string(), json!(40));
        map.insert("char_end".to_string(), json!(80));
        map.insert("citation".to_string(), json!("parent chars=40-80"));
        map.insert(
            "source_excerpt_sha256".to_string(),
            json!("b".repeat(64)),
        );
        map.insert(
            "source_locator".to_string(),
            json!({"char_start": 40, "char_end": 80}),
        );

        preserve_parent_span(&mut map);

        assert!(!map.contains_key("char_start"));
        assert!(!map.contains_key("char_end"));
        assert_eq!(map.get("source_chunk_char_start"), Some(&json!(40)));
        assert_eq!(map.get("source_chunk_char_end"), Some(&json!(80)));
        assert_eq!(
            map.get("source_chunk_citation"),
            Some(&json!("parent chars=40-80"))
        );
        assert_eq!(
            map.get("source_chunk_excerpt_sha256"),
            Some(&json!("b".repeat(64)))
        );
        assert!(map.contains_key("source_chunk_locator"));
        assert_eq!(map.get("chunk_span_scope"), Some(&json!("input_record_text")));
    }
}

use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};

use clap::Parser;
use serde_json::Value;
use sha1::{Digest, Sha1};

#[derive(Parser, Debug)]
#[command(name = "chappie_dedup_engine")]
struct Args {
    #[arg(long)]
    input: String,
    #[arg(long)]
    output: String,
    #[arg(long, default_value = "single")]
    output_mode: String,
    #[arg(long, default_value = "")]
    output_dir: String,
    #[arg(long, default_value_t = 200)]
    min_chars: usize,
    #[arg(long, default_value_t = 5)]
    shingle_size: usize,
    #[arg(long, default_value_t = 0.9)]
    jaccard_threshold: f64,
}

fn normalize(text: &str) -> String {
    let lower = text.to_lowercase();
    lower.split_whitespace().collect::<Vec<&str>>().join(" ")
}

fn sha1_hex(text: &str) -> String {
    let mut hasher = Sha1::new();
    hasher.update(text.as_bytes());
    hex::encode(hasher.finalize())
}

fn shingles(text: &str, size: usize) -> HashSet<String> {
    let words: Vec<&str> = text.split_whitespace().collect();
    let mut out = HashSet::new();
    if size == 0 || words.len() < size {
        return out;
    }
    for i in 0..=(words.len() - size) {
        out.insert(words[i..i + size].join(" "));
    }
    out
}

fn jaccard(a: &HashSet<String>, b: &HashSet<String>) -> f64 {
    if a.is_empty() || b.is_empty() {
        return 0.0;
    }
    let (small, large) = if a.len() < b.len() { (a, b) } else { (b, a) };
    let mut intersection = 0usize;
    for item in small {
        if large.contains(item) {
            intersection += 1;
        }
    }
    intersection as f64 / (a.len() + b.len() - intersection) as f64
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
    let digest = sha1_hex(raw);
    format!("{}_{}.jsonl", safe, &digest[..12])
}

fn extract_source(item: &Value, fallback: &str) -> String {
    for key in ["source_path", "path", "source_name", "name", "source_id"] {
        if let Some(v) = item.get(key).and_then(|v| v.as_str()) {
            if !v.trim().is_empty() {
                return v.trim().to_string();
            }
        }
    }
    fallback.to_string()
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
    if args.shingle_size == 0 {
        anyhow::bail!("shingle-size must be greater than zero");
    }
    if !args.jaccard_threshold.is_finite() || !(0.0..=1.0).contains(&args.jaccard_threshold) {
        anyhow::bail!("jaccard-threshold must be a finite value between 0 and 1");
    }
    let input_path = PathBuf::from(&args.input);
    let output_path = PathBuf::from(&args.output);
    if !input_path.exists() {
        anyhow::bail!("Missing input: {}", input_path.display());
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
                    .join("train_chunks_dedup"),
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

    let mut seen_hashes: HashSet<String> = HashSet::new();
    let mut shingle_sets: Vec<HashSet<String>> = Vec::new();
    // Bounded posting lists keep near-duplicate checks sub-quadratic on large
    // corpora. Common shingles are poor candidates; the exact Jaccard check
    // below still decides every retained candidate.
    const MAX_SHINGLE_POSTINGS: usize = 256;
    let mut shingle_index: HashMap<String, Vec<usize>> = HashMap::new();
    let mut invalid_json = 0usize;
    let mut missing_text = 0usize;
    let mut short_text = 0usize;

    for input_file in iter_inputs(&input_path) {
        let reader = BufReader::new(File::open(&input_file)?);
        for line in reader.lines() {
            let line = line?;
            if line.trim().is_empty() {
                continue;
            }
            let mut value: Value = match serde_json::from_str(&line) {
                Ok(v) => v,
                Err(_) => {
                    invalid_json += 1;
                    continue;
                }
            };
            let text = match value.get("text").and_then(|v| v.as_str()) {
                Some(t) => t.trim().to_string(),
                None => {
                    missing_text += 1;
                    continue;
                }
            };
            if text.len() < args.min_chars {
                short_text += 1;
                continue;
            }
            let norm = normalize(&text);
            let hash = sha1_hex(&norm);
            if seen_hashes.contains(&hash) {
                continue;
            }
            seen_hashes.insert(hash);

            let sh = shingles(&norm, args.shingle_size);
            let mut duplicate = false;
            let mut candidate_indices: HashSet<usize> = HashSet::new();
            for shingle in &sh {
                if let Some(postings) = shingle_index.get(shingle) {
                    candidate_indices.extend(postings.iter().copied());
                }
            }
            for candidate_index in candidate_indices {
                if let Some(prev) = shingle_sets.get(candidate_index) {
                    if jaccard(&sh, prev) >= args.jaccard_threshold {
                        duplicate = true;
                        break;
                    }
                }
            }
            if duplicate {
                continue;
            }
            let record_index = shingle_sets.len();
            for shingle in &sh {
                let postings = shingle_index.entry(shingle.clone()).or_default();
                if postings.len() < MAX_SHINGLE_POSTINGS {
                    postings.push(record_index);
                }
            }
            shingle_sets.push(sh);

            if let Some(map) = value.as_object_mut() {
                map.insert("text".to_string(), Value::String(text.clone()));
            }

            if output_mode == "single" {
                if let Some(handle) = out_handle.as_mut() {
                    writeln!(handle, "{}", value)?;
                }
            } else if let Some(dir) = &output_dir {
                let source_key = extract_source(&value, input_file.to_string_lossy().as_ref());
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
                    writeln!(handle, "{}", value)?;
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
            "Input contains {} invalid JSON line(s); refusing to report a successful dedup run",
            invalid_json
        );
    }
    eprintln!(
        "Dedup input summary: missing_text={}, below_min_chars={}",
        missing_text, short_text
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalize_is_case_and_whitespace_insensitive() {
        assert_eq!(normalize("  Alpha\n BETA\t gamma "), "alpha beta gamma");
    }

    #[test]
    fn shingles_are_unique_word_windows() {
        let values = shingles("one two one two", 2);
        assert_eq!(values.len(), 2);
        assert!(values.contains("one two"));
        assert!(values.contains("two one"));
    }

    #[test]
    fn jaccard_is_symmetric_and_handles_empty_sets() {
        let left = shingles("one two three", 2);
        let right = shingles("one two four", 2);
        assert_eq!(jaccard(&left, &right), jaccard(&right, &left));
        assert!(jaccard(&left, &right) > 0.0);
        assert_eq!(jaccard(&HashSet::new(), &right), 0.0);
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
}

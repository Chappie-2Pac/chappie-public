# llm_review_teaching_packet.py

Runs a local, checkpointed LLM triage over a teaching-unit review packet.

The command is diagnostic only. It never changes training exports and never
replaces two independent human reviews. Every output is bound to the exact
packet SHA-256 and is written as reviewer_kind=automated_llm with
human_review_required=true and promotion=blocked.

Recommended invocation:

    python3 scripts/llm_review_teaching_packet.py \
      --input teaching_gold_220_final.json \
      --output reviewer-a-automated.json \
      --reviewer automated-qwen-a \
      --profile faithful \
      --records quality_filtered.jsonl

Use the full quality-filtered JSONL through --records. Packet excerpts marked
as truncated are otherwise left pending. The command writes an atomic
checkpoint after every unit and can be resumed with the same reviewer,
model, profile, and packet. Invalid JSON, unknown rubric dimensions, missing
evidence, model errors, and uncertain responses remain pending.
Prompts above the conservative tokenizer limit (`--max-input-tokens`, default
8192) are recorded as pending before generation; this prevents long noisy
records from turning a diagnostic run into an avoidable GPU-OOM.

Profiles:

- faithful: prioritizes literal and semantic source support.
- skeptical: searches more aggressively for invented details, omissions, and duplicates.
- adjudicator: resolves an already identified disagreement conservatively.

The output can be supplied to evaluate_review_agreement.py in diagnostics mode.
It must not be used as proof of human provenance; human-gate requires reviewer
files marked human_independent.

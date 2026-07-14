# Mistral Copilot Draft (Concept)

This is a draft concept for a Mistral copilot that uses Chappie on behalf of
the user, while keeping Chappie non-autonomous and fully user-directed.

## Goals
- Mistral interprets user intent and translates it into clear Chappie commands.
- Mistral proposes steps, explains tradeoffs, and asks for missing inputs.
- Chappie remains the executor, with explicit user confirmation on actions.
- Explicitly counter LLM weaknesses: context limits, memory loss, hallucinations,
  and stale knowledge by injecting fresh, verified context.

## Non-Goals
- No autonomous execution without user approval.
- No hidden data collection or background actions.
- No irreversible changes without explicit consent.

## Core Roles
- User: provides intent, approves actions.
- Mistral Copilot: planner, explainer, prompt refiner.
- Chappie: constrained executor, artifact generator.
- Booster flow: Mistral asks Chappie for context packs, then uses them to build
  the final answer prompt for any downstream LLM.

## Modes
1) LLM-Front (default)
   - Starts on CLI launch (if LLM configured).
   - Uses auto-boost to enrich prompts.
   - Optional orchestrator: tool calls with user confirmation.
   - User exits with `quit_llm` to reach CLI help.

2) On-demand
   - User types `mistral` to enter copilot mode.
   - Mistral explains and proposes commands.
   - User confirms and then runs Chappie commands.

3) Sidecar (optional)
   - Mistral listens to the current request and suggests a plan.
   - Suggestion is printed, not executed.
   - User confirms before any action.

4) Task-specific profiles
   - Per-task prompt profiles (analysis, pipeline, docs).
   - Dedicated lightweight instruction sets for each context.

4) Auto-Boost (optional)
   - Each prompt is auto-boosted with local context.
   - Optional LLM answer generated from boosted prompt.
   - Uses RKC reports and web search (when enabled) for freshness.

## Interaction Flow (On-demand)
1) User asks in natural language.
2) Mistral returns:
   - short summary
   - required inputs
   - proposed Chappie command(s)
3) User confirms.
4) Chappie runs the command(s) and writes artifacts.

## Interaction Flow (Sidecar)
1) User types instruction in Chappie CLI.
2) Mistral proposes a refined instruction or command.
3) User accepts or edits.
4) Chappie executes.

## Safety and Constraints
- Mistral never performs actions directly.
- Chappie validates constraints before any external action.
- Any file deletes or network actions require explicit user confirmation.

## Configuration (Settings)
- language: UI language (de/en)
- model_languages: training data languages
- offer_mistral_on_help: prompt after detailed help
- auto_start_llm_front: start LLM-front by default
- auto_start_mistral: auto-start copilot (optional)
- advanced_mode: show more settings

## Prompt Skeleton
System:
  "You are a copilot for Chappie. Explain clearly, propose commands,
   and ask for missing inputs. Do not execute actions."

User:
  "<user intent>"

Assistant (Mistral):
  - Summary
  - Missing info
  - Proposed command(s)

## MVP Implementation (Phase 1)
- CLI command: `mistral` starts a copilot REPL (on-demand).
- `help.<letter>` offers to load Mistral for deeper explanations.
- Uses existing LLM config (transformers/llama_cpp).

## Phase 2
- Sidecar suggestion mode with optional auto-start.
- Task-specific profiles for analysis, workflow, pipeline, docs.
- Lightweight log of accepted suggestions for prompt tuning.

## Phase 3
- Dedicated local Mistral model for copilot tasks.
- Optional specialization per domain (informatics, medicine, science).
- Integration with teaching units for self-improving prompts.

## RKC + Web Context
- Booster includes latest RKC reports (knowledge units + decisions).
- If web search is enabled, live results are injected into the boost context.

# Chappie Execution Contract (Draft)

## Purpose
Define the end-to-end execution contract for Chappie so the CLI, core,
reasoning, memory, and artifacts behave as a single integrated system.

## Scope
- Applies to interactive CLI and workflow runner outputs.
- Describes required inputs, outputs, and constraint checkpoints.
- Defines artifact types produced by core execution.

## Inputs
ExecutionRequest:
- instruction: user provided string
- context: optional metadata (project, task, mode)
- policy: derived from config.identity.execution_policy
- capabilities: derived from config.identity.allowed_capabilities

## Pipeline Stages
1) Input validation
   - ConstraintKernel.validate_instruction
   - Rejects forbidden actions or missing external approval.

2) Plan creation
   - Planner.create_plan(goal=instruction)
   - Uses allowed capabilities only.

3) Decomposition (optional)
   - Decomposer.decompose for each plan step
   - Controlled by ExecutionPolicy.thinking_mode and allow_decomposition

4) Verification
   - ReasoningVerifier.verify on decomposed steps
   - Ensures allowed actions and non-empty descriptions

5) Artifact generation
   - Write plan and summary artifacts to storage/artifacts
   - Artifacts are immutable and inspectable

6) Memory write
   - Persist execution summary via MemoryManager
   - RKC decisions attached if enabled

7) Final response
   - Return a structured execution result with artifact references

## Outputs
ExecutionResult (dict):
- execution_id
- instruction
- context
- status: accepted | needs_review | rejected
- plan: structured plan (from Planner)
- steps: decomposed steps
- verification: verifier result
- artifacts: references to saved artifacts
- notes

## Artifact Types
- execution_plan: plan structure and metadata
- execution_summary: instruction, verification, and artifact references

## Constraints and Non-Autonomy
- No external side effects or autonomous actions.
- All outputs are suggestions and artifacts only.
- Constraint violations abort execution and return errors.

## Traceability
- Each execution creates an execution_id.
- Artifacts and memory records include execution_id.

## Acceptance Criteria
- CLI execution produces artifacts and memory records for each request.
- Verification errors are surfaced without autonomous fixes.
- Artifacts are saved and listed via `--mode artifacts`.

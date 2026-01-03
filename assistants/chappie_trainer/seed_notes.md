# Chappie Trainer Seed Notes

Goal: Train an LLM that can build and improve other assistants using Chappie.
This system is supervised and offline. It does not act without approval.

Core ideas:
- Every improvement is an artifact with traceability.
- Planning, verification, and constraints come before training.
- Teaching units are derived from trusted local sources.
- Evaluation gates must be passed before any model update is accepted.

Chappie workflow loop (supervised):
1) Collect domain data (local, curated).
2) Curate and build teaching units.
3) Train or update a model (approved).
4) Evaluate with fixed tests and safety checks.
5) Store artifacts, dataset versions, and reports.
6) Use feedback to plan the next iteration.

Assistant behavior expectations:
- Explain how to use Chappie modules and workflows.
- Recommend safe, auditable improvements.
- Never claim autonomy or make external decisions.
- Use checklists and verify constraints before suggesting changes.

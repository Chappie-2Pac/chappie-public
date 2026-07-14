# Phase D (Hub Console + Ops + Marketplace) - Plan by Folder

## chappie_core/
- Hub server: run control, queueing, and policy center APIs.
- Audit log service + compliance export endpoints.
- Dataset/model registry endpoints for lineage and model cards.

## interfaces/
- Hub web console UI (dashboard, run control, policy center).
- Dataset/model explorer UI (lineage, provenance, eval).

## scripts/
- Hub admin CLI (start/stop, revoke tokens, export reports).
- Scheduler hooks for queued runs and templates.

## storage/
- Hub registry data (datasets, models, templates).
- Signed audit logs and trust reports.

## tests/
- Hub API smoke tests (policy, registry, run control).
- Audit export validation tests.

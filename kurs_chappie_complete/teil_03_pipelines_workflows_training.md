# Kurs Teil 03: Pipelines, Workflows, Training

## Ziel
Du verstehst die komplette Datenverarbeitung und Training-Pfade.

## Schritt-fuer-Schritt
1) Pipeline-Dateien lesen:
- workflows/data_curation_pipeline.py
- chappie_core/pipeline_builder.py
- chappie_core/pipeline_preflight.py
- scripts/pipeline_builder.py
2) Workflow-System ansehen:
- workflows/workflow_loader.py
- workflows/workflow_base.py
- workflows/examples/
3) Training Adapter und Tools:
- chappie_core/training_adapter.py
- scripts/train_stub.py
- scripts/train_unsloth.py

## Vollstaendigkeits-Check (Scope)
- Lite vs Full Mode verstanden
- Resume/Status Dateien bekannt
- Preflight Report verstanden
- Training Adapter Flow bekannt

## Verzahnung
- Pipeline Builder -> Preflight -> run_chappie
- Pipeline -> artifacts + storage/pipelines
- Training Adapter -> Training Scripts

## Uebung
Erklaere den Unterschied zwischen workflow und pipeline in 3 Saetzen.

## Naechster Schritt
Teil 04: Interfaces, UI, Task Manager

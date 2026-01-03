#!/usr/bin/env python3
"""
init_db.py

Initialisiert die DuckDB-Datenbank für die lokale LLM-Datenpipeline.
Phase 1A: Physical Data Layer (deterministisch, ohne LLM)
"""

import duckdb
from pathlib import Path

DB_PATH = Path("data_curator.db")


def main():
    print("Initializing DuckDB database...")
    print(f"DB path: {DB_PATH.resolve()}")

    con = duckdb.connect(str(DB_PATH))

    # Enable useful extensions
    con.execute("INSTALL json;")
    con.execute("LOAD json;")

    # ------------------------------------------------------------------
    # files: alle existierenden Dateien (Single Source of Truth)
    # ------------------------------------------------------------------
    con.execute("""
    CREATE TABLE IF NOT EXISTS files (
        file_id UUID PRIMARY KEY,
        path TEXT,
        filename TEXT,
        extension TEXT,
        size_bytes BIGINT,
        sha256 TEXT,
        created_at TIMESTAMP,
        modified_at TIMESTAMP
    );
    """)

    # ------------------------------------------------------------------
    # extractions: Text-, Code-, Media-Extraktionen
    # ------------------------------------------------------------------
    con.execute("""
    CREATE TABLE IF NOT EXISTS extractions (
        extraction_id UUID PRIMARY KEY,
        file_id UUID,
        extractor TEXT,
        status TEXT,
        extracted_chars INTEGER,
        output_path TEXT,
        created_at TIMESTAMP,
        FOREIGN KEY (file_id) REFERENCES files(file_id)
    );
    """)

    # ------------------------------------------------------------------
    # teaching_units: didaktisch aufbereitete Wissenseinheiten
    # ------------------------------------------------------------------
    con.execute("""
    CREATE TABLE IF NOT EXISTS teaching_units (
        unit_id UUID PRIMARY KEY,
        source_file UUID,
        unit_type TEXT,
        topic TEXT,
        content JSON,
        created_at TIMESTAMP,
        FOREIGN KEY (source_file) REFERENCES files(file_id)
    );
    """)

    # ------------------------------------------------------------------
    # teaching_unit_reviews: LLM- oder regelbasierte Bewertungen
    # ------------------------------------------------------------------
    con.execute("""
    CREATE TABLE IF NOT EXISTS teaching_unit_reviews (
        review_id UUID PRIMARY KEY,
        unit_id UUID,
        decision TEXT,
        quality DOUBLE,
        clarity DOUBLE,
        engineering_value DOUBLE,
        redundancy DOUBLE,
        notes TEXT,
        created_at TIMESTAMP,
        FOREIGN KEY (unit_id) REFERENCES teaching_units(unit_id)
    );
    """)

    # ------------------------------------------------------------------
    # Optional: system_events (für spätere Selbstverbesserung)
    # ------------------------------------------------------------------
    con.execute("""
    CREATE TABLE IF NOT EXISTS system_events (
        event_id UUID PRIMARY KEY,
        event_type TEXT,
        payload JSON,
        created_at TIMESTAMP
    );
    """)

    con.close()

    print("Database initialized successfully.")
    print("Tables:")
    print(" - files")
    print(" - extractions")
    print(" - teaching_units")
    print(" - teaching_unit_reviews")
    print(" - system_events")


if __name__ == "__main__":
    main()

import json
import duckdb
import numpy as np

DB_PATH = "data_curator.db"

def main():
    con = duckdb.connect(DB_PATH)

    rows = con.execute("""
        SELECT unit_id, notes
        FROM teaching_unit_reviews
        WHERE notes LIKE 'c11:%'
    """).fetchall()

    scores = {}

    for unit_id, notes in rows:
        critique = json.loads(notes[4:])
        ed = critique.get("epistemic_density", 0.0)
        scores.setdefault(unit_id, []).append(ed)

    aggregated = []
    all_vals = [v for vs in scores.values() for v in vs]
    mean, std = np.mean(all_vals), np.std(all_vals) + 1e-6

    for unit_id, vals in scores.items():
        norm = [(v - mean) / std for v in vals]
        ecs = float(np.mean(norm))
        aggregated.append((unit_id, ecs))

    con.execute("""
        CREATE TABLE IF NOT EXISTS epistemic_scores (
            unit_id TEXT,
            ecs DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    con.executemany(
        "INSERT INTO epistemic_scores (unit_id, ecs) VALUES (?, ?)",
        aggregated
    )

    con.close()
    print(f"✔ Aggregated {len(aggregated)} epistemic scores")

if __name__ == "__main__":
    main()

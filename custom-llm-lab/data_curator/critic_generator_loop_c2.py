import json
import duckdb
from teaching_unit_generator_c2 import repair_unit
from teaching_unit_critic_llm_c11 import run_critic

MAX_ITERS = 2
DB_PATH = "data_curator.db"

def main():
    con = duckdb.connect(DB_PATH)

    units = con.execute("""
        WITH latest_reviews AS (
            SELECT unit_id, decision
            FROM teaching_unit_reviews
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY unit_id
                ORDER BY created_at DESC NULLS LAST,
                         CAST(review_id AS VARCHAR) DESC NULLS LAST
            ) = 1
        )
        SELECT unit_id, content
        FROM teaching_units
        WHERE unit_id IN (SELECT unit_id FROM latest_reviews WHERE decision = 'revise')
        LIMIT 10
    """).fetchall()

    for unit_id, content in units:
        unit_obj = json.loads(content)
        text = unit_obj["text"]

        for i in range(MAX_ITERS):
            critique = run_critic(text)
            if critique["decision"] == "keep":
                break

            text = repair_unit(text, critique)

        unit_obj["text"] = text
        unit_obj["revision"] = unit_obj.get("revision", 0) + 1

        con.execute(
            "UPDATE teaching_units SET content=? WHERE unit_id=?",
            [json.dumps(unit_obj, ensure_ascii=False), unit_id]
        )

        print(f"[C-v2] {unit_id[:8]} repaired")

    con.close()

if __name__ == "__main__":
    main()

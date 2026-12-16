import os
from db import get_connection

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_schema():
    with open(os.path.join(BASE_DIR, "schema.sql"), "r", encoding="utf-8") as f:
        sql_text = f.read()

    # Strip single-line comments and split statements safely
    lines = [ln for ln in sql_text.splitlines() if not ln.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        print(f"Executed {len(statements)} SQL statements successfully.")
    finally:
        conn.close()


if __name__ == "__main__":
    run_schema()

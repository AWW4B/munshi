"""Create a fresh, fictional SQLite POS folder; refuses to overwrite an existing folder."""

import argparse
import sqlite3
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    folder = args.directory.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    sql = Path(__file__).with_name("demo_pos.sql").read_text(encoding="utf-8")
    with sqlite3.connect(folder / "demo-pos.sqlite") as connection:
        connection.executescript(sql)
    (folder / "schema.sql").write_text(sql, encoding="utf-8")
    (folder / "models.py").write_text('class Client:\n    table = "clients"\n\nclass Product:\n    table = "inventory"\n', encoding="utf-8")
    print(f"Demo POS created in {folder}. All records are fictional.")


if __name__ == "__main__":
    main()

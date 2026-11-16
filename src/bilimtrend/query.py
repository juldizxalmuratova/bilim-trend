"""Run a .sql file against the BilimTrend database and print the result as a table.

    python -m bilimtrend.query db/queries/01_run_health.sql

Needed because the Codespace has no `psql`. Read-only use: the queries in db/queries only SELECT.
"""
import argparse
import os
import sys

import psycopg

from bilimtrend.load import DEFAULT_URL


def format_table(columns, rows):
    cells = [[("" if v is None else str(v)) for v in r] for r in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(columns)]
    line = "  ".join(c.ljust(w) for c, w in zip(columns, widths))
    out = [line, "  ".join("-" * w for w in widths)]
    out += ["  ".join(v.ljust(w) for v, w in zip(r, widths)) for r in cells]
    return "\n".join(out)


def run_file(conn, path):
    cur = conn.execute(open(path, encoding="utf-8").read())
    return [d.name for d in cur.description], cur.fetchall()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sql_file")
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_URL))
    args = ap.parse_args(argv)
    with psycopg.connect(args.database_url) as conn:
        cols, rows = run_file(conn, args.sql_file)
    print(format_table(cols, rows))
    print(f"\n({len(rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

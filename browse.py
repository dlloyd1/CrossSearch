"""Browse the titles database.

Usage:
    python browse.py stats                          # counts per provider
    python browse.py list                           # top titles overall
    python browse.py list --provider netflix        # filter by provider name (partial match)
    python browse.py list --kind tv --limit 50
    python browse.py search heist                   # keyword search in title + overview
    python browse.py show 603                       # full detail for a TMDB id
"""
import argparse
import json
import sqlite3
from pathlib import Path

cfg = json.load(open(Path(__file__).with_name("config.json")))
db = sqlite3.connect(cfg.get("db_path", "titles.db"))
db.row_factory = sqlite3.Row

BASE_QUERY = """
    SELECT t.id, t.kind, t.title, t.year, t.popularity, t.overview,
           GROUP_CONCAT(p.name, ', ') AS services
    FROM titles t
    JOIN availability a ON a.id = t.id AND a.kind = t.kind
    JOIN providers p ON p.provider_id = a.provider_id
"""


def print_rows(rows):
    for r in rows:
        print(f"{r['id']:>8}  {r['kind']:<5} {r['title']} ({r['year'] or '?'})  [{r['services']}]")
    print(f"\n{len(rows)} result(s)")


def cmd_stats(_):
    for r in db.execute("""
        SELECT p.name, a.kind, COUNT(*) AS n
        FROM availability a JOIN providers p ON p.provider_id = a.provider_id
        GROUP BY p.name, a.kind ORDER BY p.name, a.kind"""):
        print(f"{r['name']:<22} {r['kind']:<6} {r['n']}")
    total = db.execute("SELECT COUNT(*) FROM titles").fetchone()[0]
    print(f"\n{total} distinct titles")


def cmd_list(a):
    where, params = [], []
    if a.provider:
        where.append("p.name LIKE ?")
        params.append(f"%{a.provider}%")
    if a.kind:
        where.append("t.kind = ?")
        params.append(a.kind)
    sql = BASE_QUERY + (" WHERE " + " AND ".join(where) if where else "")
    sql += " GROUP BY t.id, t.kind ORDER BY t.popularity DESC LIMIT ?"
    print_rows(db.execute(sql, (*params, a.limit)).fetchall())


def cmd_search(a):
    like = f"%{' '.join(a.text)}%"
    sql = BASE_QUERY + """ WHERE t.title LIKE ? OR t.overview LIKE ?
        GROUP BY t.id, t.kind ORDER BY t.popularity DESC LIMIT ?"""
    print_rows(db.execute(sql, (like, like, a.limit)).fetchall())


def cmd_show(a):
    rows = db.execute(BASE_QUERY + " WHERE t.id = ? GROUP BY t.id, t.kind", (a.id,)).fetchall()
    if not rows:
        print("Not found.")
    for r in rows:
        print(f"{r['title']} ({r['year']}) - {r['kind']}\nOn: {r['services']}\n\n{r['overview']}\n")


p = argparse.ArgumentParser(description="Browse titles.db")
sub = p.add_subparsers(dest="cmd", required=True)
sub.add_parser("stats").set_defaults(fn=cmd_stats)

l = sub.add_parser("list")
l.set_defaults(fn=cmd_list)
l.add_argument("--provider")
l.add_argument("--kind", choices=["movie", "tv"])
l.add_argument("--limit", type=int, default=20)

s = sub.add_parser("search")
s.set_defaults(fn=cmd_search)
s.add_argument("text", nargs="+")
s.add_argument("--limit", type=int, default=20)

sh = sub.add_parser("show")
sh.set_defaults(fn=cmd_show)
sh.add_argument("id", type=int)

args = p.parse_args()
args.fn(args)
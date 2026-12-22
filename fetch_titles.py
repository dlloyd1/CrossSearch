"""Pull UK streaming availability from TMDB into a local SQLite DB.

Setup:
    pip install requests
    export TMDB_TOKEN="your TMDB API Read Access Token"   # themoviedb.org > Settings > API

Usage:
    python fetch_titles.py providers     # list every provider ID for your region
    python fetch_titles.py fetch         # fetch titles for the services in config.json
"""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import requests

BASE = "https://api.themoviedb.org/3"
CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config():
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    cfg.setdefault("region", "GB")
    cfg.setdefault("max_pages", 50)
    cfg.setdefault("db_path", "titles.db")
    if not cfg.get("providers"):
        sys.exit("config.json has no providers.")
    return cfg


def session():
    token = os.environ.get("TMDB_TOKEN")
    if not token:
        sys.exit("Set TMDB_TOKEN first (your TMDB API Read Access Token).")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "accept": "application/json"})
    return s


def get(s, path, **params):
    for attempt in range(3):
        r = s.get(f"{BASE}{path}", params=params, timeout=15)
        if r.status_code == 429:  # rate limited
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"Gave up on {path}")


def list_providers(s, region):
    seen = {}
    for kind in ("movie", "tv"):
        data = get(s, f"/watch/providers/{kind}", watch_region=region)
        for p in data["results"]:
            seen[p["provider_id"]] = p["provider_name"]
    for pid, name in sorted(seen.items(), key=lambda x: x[1].lower()):
        print(f"{pid:>5}  {name}")


def init_db(path):
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS titles (
            id INTEGER, kind TEXT, title TEXT, overview TEXT,
            year TEXT, popularity REAL,
            PRIMARY KEY (id, kind)
        );
        CREATE TABLE IF NOT EXISTS availability (
            id INTEGER, kind TEXT, provider_id INTEGER,
            PRIMARY KEY (id, kind, provider_id)
        );
        CREATE TABLE IF NOT EXISTS providers (
            provider_id INTEGER PRIMARY KEY, name TEXT
        );
        """
    )
    return db


def fetch(s, db, cfg):
    for p in cfg["providers"]:
        db.execute(
            "INSERT OR REPLACE INTO providers VALUES (?,?)", (p["id"], p["name"])
        )
    db.commit()

    for p in cfg["providers"]:
        pid, name, types = p["id"], p["name"], p.get("types", "flatrate")
        for kind in ("movie", "tv"):
            count = 0
            for page in range(1, cfg["max_pages"] + 1):
                data = get(
                    s, f"/discover/{kind}",
                    watch_region=cfg["region"],
                    with_watch_providers=pid,
                    with_watch_monetization_types=types,  # "|" means OR
                    sort_by="popularity.desc",
                    page=page,
                )
                for item in data["results"]:
                    title = item.get("title") or item.get("name")
                    date = item.get("release_date") or item.get("first_air_date") or ""
                    db.execute(
                        "INSERT OR REPLACE INTO titles VALUES (?,?,?,?,?,?)",
                        (item["id"], kind, title, item.get("overview", ""),
                         date[:4], item.get("popularity", 0)),
                    )
                    db.execute(
                        "INSERT OR IGNORE INTO availability VALUES (?,?,?)",
                        (item["id"], kind, pid),
                    )
                    count += 1
                db.commit()
                if page >= data["total_pages"]:
                    break
            print(f"{name} ({kind}): {count} titles")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("providers", "fetch"):
        print(__doc__)
        sys.exit(1)
    cfg = load_config()
    s = session()
    if cmd == "providers":
        list_providers(s, cfg["region"])
    else:
        fetch(s, init_db(cfg["db_path"]), cfg)
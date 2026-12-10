"""Fixed, monotone source-to-AQ difficulty mapping; no outcome calibration."""
from __future__ import annotations

from bisect import bisect_right
from contextlib import contextmanager
from functools import lru_cache
import json
import math
import os
import sqlite3

from bot.services.paths import PROJECT_ROOT, runtime_data_dir

SEED_PATH = PROJECT_ROOT / "source/aq_difficulty_seeds.json"
MAPPING_PATH = PROJECT_ROOT / "source/aq_rating_mapping.json"
AQ_DB_PATH = runtime_data_dir() / "aq_rating/ratings.sqlite3"
SCALE_VERSION = "aq-fixed-1"
INITIAL_RATING = 1500
LOGISTIC_SCALE = 400.


@lru_cache(maxsize=1)
def _seeds():
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _mapping():
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


def mapping_anchors(source: str) -> tuple[tuple[int, int], ...]:
    if source not in {"cf", "at"}:
        raise ValueError("Unknown problem source")
    raw = os.getenv(f"AQ_RATING_{source.upper()}_ANCHORS", "").strip()
    try:
        values = json.loads(raw) if raw else _mapping()["anchors"][source]
        valid = (isinstance(values, list) and len(values) >= 2 and
                 all(isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p) for p in values) and
                 all(0 <= p[1] <= 5000 for p in values) and
                 all(a[0] < b[0] and a[1] <= b[1] for a, b in zip(values, values[1:])))
    except (ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise ValueError(f"AQ_RATING_{source.upper()}_ANCHORS must be monotone integer [source,AQ] pairs")
    return tuple(tuple(pair) for pair in values)


def map_source_rating(source: str, native_rating: int | float) -> int:
    if isinstance(native_rating, bool) or not isinstance(native_rating, (int, float)) or not math.isfinite(native_rating):
        raise ValueError("Source rating must be a finite number")
    anchors = mapping_anchors(source)
    return _interpolate(native_rating, anchors)


@lru_cache(maxsize=16384)
def _interpolate(native_rating: int | float, anchors: tuple[tuple[int,int], ...]) -> int:
    index = min(len(anchors)-2, max(0, bisect_right([x for x,_ in anchors], native_rating)-1))
    (x0,y0),(x1,y1) = anchors[index:index+2]
    return min(5000,max(0,round(y0+(native_rating-x0)*(y1-y0)/(x1-x0))))


def mapped_source_ratings() -> dict[tuple[str,str], int]:
    from bot.services.problem_random import _load_atcoder_cache, _load_problemset_cache
    output = {}
    cf_anchors, at_anchors = mapping_anchors("cf"), mapping_anchors("at")
    for raw in (_load_problemset_cache() or {}).get("problems", []):
        native = raw.get("rating")
        if type(native) is int and isinstance(raw.get("contestId"),int) and raw.get("index"):
            output[("cf",f"{raw['contestId']}{raw['index']}")] = _interpolate(native,cf_anchors)
    for key,raw in (_load_atcoder_cache() or {}).get("models",{}).items():
        if isinstance(raw,dict):
            native=raw.get("difficulty")
            if type(native) in {int,float} and math.isfinite(native):
                output[("at",key)] = _interpolate(round(native),at_anchors)
    return output


@contextmanager
def _db():
    AQ_DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(AQ_DB_PATH,timeout=10)
    db.row_factory=sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS difficulties(
            source TEXT NOT NULL, problem_key TEXT NOT NULL, prior INTEGER NOT NULL,
            rating INTEGER NOT NULL, method TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(source,problem_key))""")
        with db:
            yield db
    finally:
        db.close()


def difficulty_ratings() -> dict[tuple[str,str],int]:
    values={(item["source"],item["key"]):item["rating"] for item in _seeds()["problems"]}
    if AQ_DB_PATH.exists():
        with _db() as db:
            values.update({(row["source"],row["problem_key"]):row["prior"]
                for row in db.execute("SELECT * FROM difficulties WHERE method IN ('content_prior','content_unrated')")})
    # Fixed mappings override all earlier per-problem content assessments.
    values.update(mapped_source_ratings())
    return values


def get_problem_rating(source: str,key: str) -> int | None:
    return difficulty_ratings().get((source,key))


def difficulty_method(source: str,key: str) -> str:
    return "fixed_source_mapping" if (source,key) in mapped_source_ratings() else "content_unrated"


def save_assessment(source: str,key: str,rating: int,reason: str) -> int:
    mapped=mapped_source_ratings().get((source,key))
    if mapped is not None:
        return mapped
    if type(rating) is not int or not 0<=rating<=5000:
        raise ValueError("AQ difficulty must be an integer between 0 and 5000")
    with _db() as db:
        db.execute("INSERT OR IGNORE INTO difficulties VALUES(?,?,?,?,?,?)",
            (source,key,rating,rating,"content_unrated",reason[:1000]))
        return db.execute("SELECT prior FROM difficulties WHERE source=? AND problem_key=?",(source,key)).fetchone()["prior"]

"""Build the local headless mines judge and index an existing MineVar bank."""

from __future__ import annotations

import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"((?:\[[^\]]+\])+)([5-8])x\2-(\d+)-(\d+)D?")


def records(path: Path):
    with path.open(encoding="utf-8-sig") as src:
        for line in src:
            if not line.strip() or line.startswith("!!"):
                continue
            name, tokens, _ = line.rstrip("\r\n").split("\t")
            match = NAME.fullmatch(name)
            if not match:
                raise ValueError(f"Unrecognized record {name}")
            tags, size, mines, pid = match.groups()
            parts = re.findall(r"\[([^\]]+)\]", tags)
            colored = any(p.lower() == "@c" for p in parts)
            fields = [p for p in parts if p.lower() != "@c" and not p.startswith("#")]
            annotation = next((p for p in parts if p.startswith("#")), "")
            if annotation:
                rule = annotation.replace("#", "&") + fields[0] if fields else annotation
            else:
                rule = ("+" if len(fields) == 2 else "") + "".join(fields)
            if len(tokens) != int(size) ** 2 or tokens.count("f") != int(mines):
                raise ValueError(f"Invalid record {name}")
            yield rule, int(size), int(pid), int(mines), tokens, int(colored)


def install(source: Path, dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        folder = Path(folder)
        binary = folder / "minevar_judge"
        subprocess.run(
            [
                "g++",
                "-std=c++23",
                "-O2",
                "-Wall",
                "-Wextra",
                "-pedantic",
                str(ROOT / "native/mines/minevar_judge.cpp"),
                "-o",
                str(binary),
            ],
            check=True,
        )
        index = json.loads((source / "puzzle_index.json").read_text(encoding="utf-8"))
        bundle = json.loads((source / "policies.json").read_text(encoding="utf-8"))
        kind, *features = subprocess.check_output([binary, "--features"], text=True).split()
        if (
            kind != bundle["kind"]
            or features != bundle["features"]
            or set(bundle["models"]) != set(index["rules"])
        ):
            raise ValueError("Incompatible model bundle")
        bank = folder / "bank.sqlite3"
        with closing(sqlite3.connect(bank)) as db:
            db.execute("CREATE TABLE policies (rule TEXT PRIMARY KEY, weights TEXT NOT NULL)")
            for label, model in bundle["models"].items():
                weights = model["weights"]
                if len(weights) != len(features) or not all(
                    math.isfinite(v) and abs(v) <= 1e6 for v in weights
                ):
                    raise ValueError(f"Bad weights for {label}")
                db.execute("INSERT INTO policies VALUES (?,?)", (label, " ".join(map(str, weights))))
            db.execute(
                """CREATE TABLE puzzles (
                rule TEXT, size INTEGER, pid INTEGER, mines INTEGER, tokens TEXT, colored INTEGER,
                PRIMARY KEY(rule,size,pid)) WITHOUT ROWID"""
            )
            db.executemany(
                "INSERT INTO puzzles VALUES(?,?,?,?,?,?)",
                records(source / "game_data/puzzle/all_puzzles_dedup.txt"),
            )
            db.execute("CREATE INDEX puzzles_by_id ON puzzles(pid)")
            groups = db.execute("SELECT rule,size,count(*) FROM puzzles GROUP BY rule,size").fetchall()
            count = sum(row[2] for row in groups)
            if count != index["indexed_records"] or {(r, n) for r, n, _ in groups} != {
                (r, n) for r in index["rules"] for n in range(5, 9)
            }:
                raise ValueError("Bank coverage differs from puzzle_index.json")
            db.commit()
            rule, n, pid, mines, tokens, _ = db.execute(
                "SELECT * FROM puzzles WHERE rule='V' AND size=5 LIMIT 1"
            ).fetchone()
            subprocess.run(
                [binary],
                text=True,
                input=f"{rule} {n} {mines} {tokens} {'.'*(n*n)} show\n",
                check=True,
                stdout=subprocess.PIPE,
                timeout=10,
            )
        binary.replace(dest / binary.name)
        bank.replace(dest / bank.name)
        print(
            f"mines: {count} records, {len(groups)} rule/size pairs, {len(bundle['models'])} models in {dest}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local MinesweeperAI directory")
    args = parser.parse_args()
    install(args.source.resolve(), ROOT / "build/mines")

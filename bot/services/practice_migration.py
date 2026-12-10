"""Retire practice points and invalidate images that contain obsolete scores."""
from __future__ import annotations

import json

from bot.services.paths import runtime_data_dir
from bot.services.submission import repair_rank_stats

PRACTICE_DATA_DIR = runtime_data_dir()
PRACTICE_SCHEMA_VERSION = 1


def upgrade_practice_data(*, force: bool = False) -> dict[str, int | bool]:
    """Preserve solved counts, permissions, stars, statements and reference assets."""
    stats_changed = repair_rank_stats()
    marker = PRACTICE_DATA_DIR / "practice_schema.json"
    try:
        version = json.loads(marker.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        version = None
    removed = 0
    if force or version != PRACTICE_SCHEMA_VERSION:
        for directory in (PRACTICE_DATA_DIR / "solutions", PRACTICE_DATA_DIR / "submissions/ranklist"):
            if directory.is_dir():
                for path in directory.rglob("*.png"):
                    path.unlink()
                    removed += 1
        marker.parent.mkdir(parents=True, exist_ok=True)
        temporary = marker.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps({"version": PRACTICE_SCHEMA_VERSION}) + "\n", encoding="utf-8")
            temporary.replace(marker)
        finally:
            temporary.unlink(missing_ok=True)
    return {"stats_changed": stats_changed, "removed_images": removed}

import json
from pathlib import Path

from bot.services import practice_migration as migration
from bot.services import submission


def test_upgrade_removes_points_and_score_images_but_preserves_user_data(monkeypatch, tmp_path):
    monkeypatch.setattr(migration, "PRACTICE_DATA_DIR", tmp_path)
    monkeypatch.setattr(submission, "USER_STATS_PATH", tmp_path / "submissions/users.json")
    stats = submission.USER_STATS_PATH
    stats.parent.mkdir()
    stats.write_text(json.dumps({"rating_base": 0, "users": {
        "123": {"rating": 42, "ratings": {"cf": 42},
                "source_solved_counts": {"cf": {"easy": 2}},
                "source_counts": {"cf": {"easy": 3}},
                "history": [{"old_rating": 40, "new_rating": 42, "delta": 2}]},
    }}))
    preserved = [
        "stars/stars.sqlite3", "group_config/groups.json", "group_config/private.json",
        "tutorials/images/diagram.png", "codeforces/rendered/1A/combined.png",
        "atcoder/rendered/abc001_a/combined.png", "codeforces/states/easy.json",
        "submissions/references.sqlite3",
    ]
    removed = ["solutions/cf-1A/old.png", "submissions/ranklist/ranklist.png"]
    for name in preserved + removed:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"keep")
    result = migration.upgrade_practice_data()
    assert result == {"stats_changed": True, "removed_images": 2}
    assert all((tmp_path / name).read_bytes() == b"keep" for name in preserved)
    assert not any((tmp_path / name).exists() for name in removed)
    saved = stats.read_text()
    assert "rating" not in saved.lower() and "delta" not in saved.lower()
    assert json.loads(saved)["users"]["123"]["total_solved"] == 2
    fresh_image = tmp_path / "solutions/cf-1A/new.png"
    fresh_image.write_bytes(b"new")
    assert migration.upgrade_practice_data()["removed_images"] == 0
    assert fresh_image.read_bytes() == b"new"

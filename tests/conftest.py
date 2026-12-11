"""Keep profile lookups isolated from real user data during offline tests."""
import pytest
from unittest.mock import AsyncMock
from bot.services import user_names
from bot.services import contest_store,contest_booklet,contest_render,contest_problems
from bot.services import submission
from bot.services import avatars

@pytest.fixture(autouse=True)
def isolate_user_profiles(monkeypatch,tmp_path):
    # Offline tests must never consume the real subscription or contact Codex.
    monkeypatch.setenv("GPT_ENABLED","false")
    monkeypatch.setenv('AI_PROXY_AUTOSTART','false')
    monkeypatch.setenv('CONTEST_FLASH_FIRST_ENABLED','false')
    monkeypatch.setattr(avatars,'download_avatars',AsyncMock(return_value={}))
    monkeypatch.setattr(user_names,"PROFILE_DB_PATH",tmp_path/"names.sqlite3")
    monkeypatch.setattr(contest_store,"CONTEST_DB_PATH",tmp_path/"contests.sqlite3")
    monkeypatch.setattr(contest_booklet,"BOOKLET_DIR",tmp_path/"booklets")
    monkeypatch.setattr(contest_render,"BOARD_DIR",tmp_path/"boards")
    monkeypatch.setattr(contest_problems,"ASSET_DIR",tmp_path/"assets")
    monkeypatch.setattr(submission,'USER_STATS_PATH',tmp_path/'users.json')

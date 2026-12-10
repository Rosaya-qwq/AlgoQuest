"""Tests never use a developer's real GPT subscription by default."""
import pytest


@pytest.fixture(autouse=True)
def disable_real_gpt(monkeypatch):
    monkeypatch.setenv("GPT_ENABLED", "false")

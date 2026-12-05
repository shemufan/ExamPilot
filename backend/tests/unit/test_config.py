import pytest
from pydantic import ValidationError

from app.config import ROOT, Settings


def test_example_environment_loads_without_changing_offline_policy():
    settings = Settings(_env_file=ROOT / ".env.example")
    assert settings.embedding_local_files_only is True
    assert settings.ai_max_concurrency == 3


def test_compose_string_environment_is_accepted(monkeypatch):
    monkeypatch.setenv("EMBEDDING_LOCAL_FILES_ONLY", "true")
    monkeypatch.setenv("AI_MAX_CONCURRENCY", "3")
    settings = Settings(_env_file=None)
    assert settings.embedding_local_files_only is True
    assert settings.ai_max_concurrency == 3


def test_model_downloads_are_not_enabled_by_configuration(monkeypatch):
    monkeypatch.setenv("EMBEDDING_LOCAL_FILES_ONLY", "false")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)

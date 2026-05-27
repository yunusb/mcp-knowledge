from __future__ import annotations

import json

from company_kb_mcp.adapters.config.default_paths import platform_cache_dir, platform_config_path, platform_data_dir
from company_kb_mcp.adapters.telemetry.logger import Logger
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.domain.errors import SafeError, to_safe_error
from company_kb_mcp.domain.models import LoggingConfig, SearchFilters


def test_default_paths_are_platform_specific(monkeypatch) -> None:
    monkeypatch.setattr("platform.system", lambda: "Linux")

    assert ".config" in str(platform_config_path())
    assert ".cache" in str(platform_cache_dir())
    assert ".local" in str(platform_data_dir())


def test_disabled_vector_index_is_persistent_port_noop() -> None:
    vector = DisabledVectorIndex()

    assert vector.is_enabled() is False
    assert vector.search([], SearchFilters(), 5) == []
    assert vector.upsert([]) is None
    assert vector.delete([]) is None
    assert vector.flush() is None
    assert vector.load() is None
    assert vector.close() is None


def test_safe_error_serialization_and_unexpected_redaction() -> None:
    assert SafeError("X", "message", "details", "act").to_dict()["suggestedAction"] == "act"
    safe = to_safe_error(RuntimeError("Authorization Bearer abc"))

    assert safe.code == "UNEXPECTED_ERROR"
    assert "[redacted]" in (safe.safe_details or "")


def test_logger_writes_structured_logs_to_stdout_by_default(capsys) -> None:
    logger = Logger(LoggingConfig(level="debug"))

    logger.info("Test event", {"token": "short-secret", "nested": {"password": "also-secret"}})

    payload = json.loads(capsys.readouterr().out)
    assert payload["level"] == "info"
    assert payload["message"] == "Test event"
    assert payload["data"]["token"] == "[redacted]"
    assert payload["data"]["nested"]["password"] == "[redacted]"


def test_logger_can_write_structured_logs_to_file(tmp_path, capsys) -> None:
    log_file = tmp_path / "company-kb.log"
    logger = Logger(LoggingConfig(level="debug", log_file=str(log_file)))

    logger.error("File event", {"project": "gitlab-org/cli"})

    assert capsys.readouterr().out == ""
    payload = json.loads(log_file.read_text(encoding="utf-8"))
    assert payload["level"] == "error"
    assert payload["message"] == "File event"
    assert payload["data"]["project"] == "gitlab-org/cli"


def test_logger_can_write_to_stderr(capsys) -> None:
    logger = Logger(LoggingConfig(level="debug"), stream="stderr")

    logger.warn("Stderr event")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["level"] == "warning"

from __future__ import annotations

from company_kb_mcp.adapters.config.default_paths import platform_cache_dir, platform_config_path, platform_data_dir
from company_kb_mcp.adapters.vector.disabled import DisabledVectorIndex
from company_kb_mcp.domain.errors import SafeError, to_safe_error
from company_kb_mcp.domain.models import SearchFilters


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

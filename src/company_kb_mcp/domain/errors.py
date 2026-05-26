from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SafeError:
    code: str
    message: str
    safe_details: str | None = None
    suggested_action: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.safe_details:
            data["safeDetails"] = self.safe_details
        if self.suggested_action:
            data["suggestedAction"] = self.suggested_action
        return data


class CompanyKbError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        safe_details: str | None = None,
        suggested_action: str | None = None,
    ) -> None:
        super().__init__(message)
        self.safe_error = SafeError(code, message, safe_details, suggested_action)


def to_safe_error(error: BaseException) -> SafeError:
    if isinstance(error, CompanyKbError):
        return error.safe_error
    return SafeError(
        code="UNEXPECTED_ERROR",
        message="Unexpected company-kb error.",
        safe_details=redact_tokenish(str(error)),
    )


def redact_tokenish(value: str) -> str:
    redacted = value
    for marker in ("PRIVATE-TOKEN", "Authorization", "Bearer", "token="):
        if marker in redacted:
            redacted = redacted.replace(marker, "[redacted]")
    return redacted

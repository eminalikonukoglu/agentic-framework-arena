"""Structured logging with redaction for sensitive secrets.

C2 kapanışı: ``ARENA_LOG_FILE`` tanımlıysa yapılandırılmış olaylar KALICI bir
JSONL dosyasına da akar (önceki davranış yalnız stdout'tu — süreç ölünce olay
iz kayboluyordu). Redaksiyon işlemcisi dosyaya da uygulanır; gizli anahtarlar
log'a asla düşmez.
"""

import os
import re
import sys
from pathlib import Path
from typing import Any, MutableMapping
import structlog

# Regex patterns matching API keys, tokens and secrets
SECRET_PATTERNS = [
    re.compile(r"sk-[a-zA-Z0-9_-]{20,}", re.IGNORECASE),
    re.compile(r"bearer\s+[a-zA-Z0-9_\-\.]{20,}", re.IGNORECASE),
    re.compile(r"AIzaSy[a-zA-Z0-9_-]{30,40}", re.IGNORECASE),
]

# Kalıcı sink tutamağı: flush/close için module düzeyinde tutulur (GC'ye kurban gitmesin).
_LOG_FILE_HANDLE: Any = None


def redact_secrets_processor(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Structlog processor that masks sensitive tokens with [REDACTED]."""
    for key, value in list(event_dict.items()):
        if isinstance(value, str):
            redacted = value
            for pattern in SECRET_PATTERNS:
                redacted = pattern.sub("[REDACTED]", redacted)
            event_dict[key] = redacted
    return event_dict


class _Tee:
    """Aynı yazımı birden çok akışa iletir (stdout + kalıcı dosya)."""

    def __init__(self, *streams: Any) -> None:
        self._streams = streams

    def write(self, data: str) -> int:
        written = 0
        for stream in self._streams:
            try:
                stream.write(data)
                written = len(data)
            except (OSError, ValueError):
                pass  # dosya/akış hatası konsol çıktısını bozmasın
        return written

    def flush(self) -> None:
        for stream in self._streams:
            try:
                stream.flush()
            except (OSError, ValueError):
                pass


def configure_logging(log_level: str = "INFO", *, log_file: str | None = None) -> None:
    """Configure global structlog formatting, redaction and the durable sink.

    ``log_file`` (veya ``ARENA_LOG_FILE`` env'i) verilirse JSON olaylar bu
    dosyaya da eklenir — stdout ile birlikte (Tee). Dosya açılamazsa konsol
    çıktısı etkilenmez (best-effort dayanıklılık, koşuyu düşürmez).
    """
    global _LOG_FILE_HANDLE
    target = (log_file or os.environ.get("ARENA_LOG_FILE", "") or "").strip()
    streams: list[Any] = [sys.stdout]
    if target:
        try:
            path = Path(target)
            path.parent.mkdir(parents=True, exist_ok=True)
            if _LOG_FILE_HANDLE is None:
                _LOG_FILE_HANDLE = path.open("a", encoding="utf-8")
                streams.append(_LOG_FILE_HANDLE)
            elif not _LOG_FILE_HANDLE.closed:
                streams.append(_LOG_FILE_HANDLE)
        except OSError:
            pass  # kalıcı sink açılamadı: yalnız stdout ile devam
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_secrets_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(structlog.stdlib, log_level.upper(), 20)
        ),
        logger_factory=structlog.PrintLoggerFactory(file=_Tee(*streams)),
    )


def get_logger(name: str = "arena") -> structlog.BoundLogger:
    """Get a structured logger instance."""
    return structlog.get_logger(name)

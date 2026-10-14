"""
Structured logging configuration.

Usage:
    from app.core.logging import get_logger
    log = get_logger(__name__)
    log.info("assignment_created", assignment_id=42, user_id=7)

Never log: passwords, tokens, secrets, NAS credentials, or full file paths
containing sensitive context.
"""
from __future__ import annotations

import logging
import sys

import structlog


def configure_logging(debug: bool = False, level: str | int | None = None) -> None:
    """Call once at application startup."""
    if level is not None:
        if isinstance(level, str):
            numeric_level = getattr(logging, level.upper(), logging.INFO)
        else:
            numeric_level = level
    else:
        numeric_level = logging.DEBUG if debug else logging.INFO

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)

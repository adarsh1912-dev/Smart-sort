"""Application logging (separate from user-visible activity history)."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED: set[str] = set()


def get_logger(name: str = "smartsort", log_path: Path | None = None) -> logging.Logger:
    """Return a logger writing to *log_path* (rotating, 1 MB × 3 backups)."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if name not in _CONFIGURED:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
        )
        if log_path is not None:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler: logging.Handler = RotatingFileHandler(
                log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
        else:
            handler = logging.StreamHandler()
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False
        _CONFIGURED.add(name)
    return logger

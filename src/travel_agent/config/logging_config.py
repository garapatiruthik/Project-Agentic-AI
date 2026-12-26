import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        for key in ("server", "tool", "attempt", "duration_ms"):
            if key in record.__dict__:
                payload[key] = record.__dict__[key]
        return json.dumps(payload, ensure_ascii=True)


class _JsonStreamHandler(logging.StreamHandler):
    _travel_agent_json = True


def configure_logging(level: int = logging.INFO) -> None:
    logger = logging.getLogger("travel_agent")
    logger.setLevel(level)
    logger.propagate = False
    if not any(getattr(handler, "_travel_agent_json", False) for handler in logger.handlers):
        handler = _JsonStreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)

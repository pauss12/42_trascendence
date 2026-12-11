"""
Non-blocking log shipping to Logstash (ELK module, see docs/elk_logging.md).

AsyncLogstashHandler puts each log record in an in-memory queue and returns
immediately. A background thread serializes it as JSON and sends it over UDP
to logstash:5000. If Logstash is down or slow, records are silently dropped:
logging must never block or crash a request.
"""

import atexit
import copy
import json
import logging
import queue
import socket
from datetime import UTC, datetime
from logging.handlers import QueueListener

# Attributes every LogRecord has; anything else was passed with extra={...}.
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}

# Stay below the UDP datagram limit (~64KB).
_MAX_DATAGRAM_BYTES = 60_000


def build_payload(record: logging.LogRecord) -> bytes:
    payload = {
        "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
        "level": record.levelname,
        "logger": record.name,
        "message": record.getMessage(),
        "module": record.module,
        "function": record.funcName,
        "line": record.lineno,
        "service": "backend",
    }
    if record.exc_info:
        payload["exception"] = logging.Formatter().formatException(record.exc_info)

    # Extra fields (method, path, status_code, duration_ms, user_id...).
    for key, value in vars(record).items():
        if key not in _STANDARD_ATTRS and isinstance(value, str | int | float | bool | None):
            payload[key] = value

    data = json.dumps(payload, default=str).encode()
    if len(data) > _MAX_DATAGRAM_BYTES:
        payload["message"] = payload["message"][:2000]
        payload.pop("exception", None)
        payload["truncated"] = True
        data = json.dumps(payload, default=str).encode()
    return data


class _UDPSender(logging.Handler):
    """Runs in the background thread: sends the already-built JSON payload."""

    def __init__(self, host: str, port: int):
        super().__init__()
        self.address = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sock.sendto(record.logstash_payload, self.address)
        except Exception:  # noqa: BLE001 - logging must never raise
            pass


class AsyncLogstashHandler(logging.Handler):
    # Plain logging.Handler on purpose: since Python 3.12, dictConfig builds
    # QueueHandler subclasses in a special way (it injects its own queue and
    # listener), which would break this handler's own arguments.

    def __init__(self, host: str, port: int = 5000, queue_size: int = 10_000):
        super().__init__()
        self.queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self.listener = QueueListener(self.queue, _UDPSender(host, port))
        self.listener.start()
        atexit.register(self._stop)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            # Build the JSON here (caller thread) while exc_info is still available.
            record = copy.copy(record)
            record.logstash_payload = build_payload(record)
            record.exc_info = None
            record.exc_text = None
            record.args = None
            self.queue.put_nowait(record)
        except queue.Full:
            pass  # Logstash too slow: drop the record instead of blocking.
        except Exception:  # noqa: BLE001 - logging must never raise
            pass

    def _stop(self) -> None:
        try:
            self.listener.stop()
        except Exception:  # noqa: BLE001
            pass

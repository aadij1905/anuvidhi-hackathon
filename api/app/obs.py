"""Structured JSON logging; every line carries the current LangGraph thread_id."""
import contextvars
import json
import logging
import sys
import time

thread_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("thread_id", default="-")


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {"ts": round(time.time(), 3), "level": r.levelname, "msg": r.getMessage(), "thread_id": thread_id_var.get()}
        out.update(getattr(r, "fields", {}))
        return json.dumps(out, ensure_ascii=False, default=str)


log = logging.getLogger("anuviddhi")
if not log.handlers:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter())
    log.addHandler(h)
    log.setLevel(logging.INFO)
    log.propagate = False


def event(msg: str, **fields) -> None:
    log.info(msg, extra={"fields": fields})

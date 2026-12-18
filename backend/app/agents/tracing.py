"""Terminal tracing with per-request correlation and bounded, safe metadata."""

import json
import logging
from inspect import signature
from contextvars import ContextVar
from functools import wraps
from time import perf_counter

from langchain_core.callbacks import BaseCallbackHandler

from ..locales.loader import t

logger = logging.getLogger("uvicorn.error.ai")
trace_id = ContextVar("ai_trace_id", default="")
SAFE_FIELDS = {"scheduleid", "cardid", "branchid", "course_date", "startdate", "appointid", "status"}


def summary(value):
    if isinstance(value, dict):
        result = {key: str(value[key])[:100] for key in SAFE_FIELDS if key in value}
        result["keys"] = list(value)[:20]
        for key, item in value.items():
            if isinstance(item, list):
                result[key + "_count"] = len(item)
        return result
    if isinstance(value, list):
        return {"count": len(value)}
    return {"type": type(value).__name__}


def event(request_id, stage, **details):
    logger.info("[AI %s] %s %s", request_id, t("agent.trace." + stage),
                json.dumps(details, ensure_ascii=False, default=str))


def trace_method(method):
    """Trace nested client methods only while running an AI request."""
    parameters = signature(method)
    @wraps(method)
    def wrapped(*args, **kwargs):
        request_id = trace_id.get()
        if not request_id:
            return method(*args, **kwargs)
        started = perf_counter()
        name = "FityunClient." + method.__name__
        arguments = parameters.bind(*args, **kwargs).arguments
        safe_arguments = {key: value for key, value in arguments.items() if key in SAFE_FIELDS}
        event(request_id, "method_start", method=name, arguments=summary(safe_arguments))
        try:
            result = method(*args, **kwargs)
        except Exception as exc:
            event(request_id, "method_error", method=name, error_type=type(exc).__name__,
                  elapsed_ms=round((perf_counter() - started) * 1000))
            raise
        event(request_id, "method_end", method=name, result=summary(result),
              elapsed_ms=round((perf_counter() - started) * 1000))
        return result
    return wrapped


class AgentTraceHandler(BaseCallbackHandler):
    def __init__(self, request_id):
        self.request_id = request_id
        self.started = {}

    def _start(self, stage, run_id, **details):
        self.started[run_id] = perf_counter()
        event(self.request_id, stage, run_id=str(run_id), **details)

    def _end(self, stage, run_id, **details):
        started = self.started.pop(run_id, perf_counter())
        event(self.request_id, stage, run_id=str(run_id),
              elapsed_ms=round((perf_counter() - started) * 1000), **details)

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        self._start("model_start", run_id, message_count=sum(len(batch) for batch in messages))

    def on_llm_end(self, response, *, run_id, **kwargs):
        calls = []
        usage = []
        for batch in response.generations:
            for generation in batch:
                message = getattr(generation, "message", None)
                calls.extend(call.get("name") for call in getattr(message, "tool_calls", []))
                usage.append(getattr(message, "usage_metadata", None))
        self._end("model_end", run_id, tools=calls, usage=usage)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._end("model_error", run_id, error_type=type(error).__name__,
                  status_code=getattr(error, "status_code", None))

    def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        self._start("tool_start", run_id, tool=serialized.get("name"), arguments=summary(inputs or {}))

    def on_tool_end(self, output, *, run_id, **kwargs):
        content = getattr(output, "content", output)
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except ValueError:
                content = None
        self._end("tool_end", run_id, result=summary(content))

    def on_tool_error(self, error, *, run_id, **kwargs):
        self._end("tool_error", run_id, error_type=type(error).__name__)

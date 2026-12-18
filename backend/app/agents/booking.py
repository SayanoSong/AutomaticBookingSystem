"""Build an isolated booking agent for each authenticated chat request."""

import json
import logging
from datetime import datetime
from threading import Lock
from time import perf_counter
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware, dynamic_prompt, ModelRequest
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError

from ..clients.openai_chat import get_chat_model
from ..config import settings
from ..locales.loader import t
from .booking_tools import BOOKING_TOOLS, BookingContext, BookingTools
from .tracing import AgentTraceHandler, event, trace_id

logger = logging.getLogger(__name__)
_agent_lock = Lock()
_cached_agent = None
_cached_model = None
_cached_limits = None


@dynamic_prompt
def booking_prompt(request: ModelRequest) -> str:
    return t("agent.system_prompt", now=request.runtime.context.now)


def _compile_agent(model, model_limit: int, tool_limit: int):
    return create_agent(
        model=model, tools=BOOKING_TOOLS, context_schema=BookingContext,
        middleware=[
            booking_prompt,
            ModelCallLimitMiddleware(run_limit=model_limit, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=tool_limit, exit_behavior="error"),
        ],
    )


def get_booking_agent():
    global _cached_agent, _cached_model, _cached_limits
    # Prevent concurrent first requests from compiling the same graph twice.
    with _agent_lock:
        model = get_chat_model()
        limits = (settings.ai_model_call_limit, settings.ai_tool_call_limit)
        if _cached_agent is None or _cached_model is not model or _cached_limits != limits:
            _cached_agent = _compile_agent(model, *limits)
            _cached_model, _cached_limits = model, limits
        return _cached_agent


async def run_booking_agent(client, messages: list[dict], resources: list | None = None) -> str:
    request_id = uuid4().hex[:12]
    token = trace_id.set(request_id)
    started = perf_counter()
    event(request_id, "agent_start", message_count=len(messages))
    try:
        result = await _run_booking_agent(client, messages, request_id, resources)
    except Exception as exc:
        event(request_id, "agent_error", error_type=type(exc).__name__,
              elapsed_ms=round((perf_counter() - started) * 1000))
        raise
    else:
        event(request_id, "agent_end", reply_length=len(result),
              elapsed_ms=round((perf_counter() - started) * 1000))
        return result
    finally:
        trace_id.reset(token)


async def _run_booking_agent(client, messages: list[dict], request_id: str, resources: list | None = None) -> str:
    last_user_message = next((message["content"] for message in reversed(messages) if message["role"] == "user"), "")
    tools = BookingTools(client, user_message=last_user_message, resources=resources)
    context = BookingContext(service=tools, now=datetime.now().astimezone().isoformat())
    agent = get_booking_agent()
    try:
        state = await agent.ainvoke({"messages": messages}, config={
            "recursion_limit": max(40, settings.ai_model_call_limit * 6 + 10),
            "callbacks": [AgentTraceHandler(request_id)],
        }, context=context)
        reply = state["messages"][-1].text.strip() or t("agent.no_reply")
    except (ModelCallLimitExceededError, ToolCallLimitExceededError) as exc:
        event(request_id, "limit_reached", error_type=type(exc).__name__,
              model_limit=settings.ai_model_call_limit, tool_limit=settings.ai_tool_call_limit)
        reply = t("agent.limit_reached")
    except Exception:
        if not tools.attempts and not tools.cancellations and not tools.resources:
            raise
        # Preserve booking outcomes if generating the final answer fails.
        logger.warning(t("agent.reply_failed"))
        reply = t("preview.reply_failed") if tools.resources else t("agent.reply_failed")
    outcomes = [*tools.attempts.values(), *tools.cancellations.values()]
    if outcomes:
        event(request_id, "booking_results", results=[
            {key: value for key, value in result.items() if key != "result"}
            for result in outcomes
        ])
        reply += "\n\n" + t("agent.booking_results") + "\n" + json.dumps(
            outcomes, ensure_ascii=False, default=str,
        )
    return reply

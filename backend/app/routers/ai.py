"""Authenticated, stateless AI chat endpoint."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..agents.booking import run_booking_agent
from ..clients.fityun import FityunClient
from ..config import settings
from ..deps import get_client
from ..locales.loader import t

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["ai"])


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16000, pattern=r"\S")


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=30)


@router.post("/chat")
async def chat(body: ChatRequest, client: FityunClient = Depends(get_client)):
    if not settings.openai_api_key.get_secret_value().strip():
        raise HTTPException(status_code=503, detail=t("ai_not_configured"))
    try:
        resources = []
        content = await run_booking_agent(
            client, [message.model_dump() for message in body.messages], resources=resources
        )
    except Exception as exc:
        # Avoid logging credentials, prompts or provider response bodies.
        logger.error("OpenAI request failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail=t("ai_request_failed")) from exc
    return {"info": {"content": content, "model": settings.openai_model, "resources": resources}}

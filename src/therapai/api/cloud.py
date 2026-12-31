"""Stateless cloud-chat API intended for the Vercel Python Function."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Generator
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from therapai.domain.models import ChatReply
from therapai.domain.safety import assess_message, screen_provider_reply
from therapai.providers.chat import (
    HISTORY_MESSAGES,
    ChatModel,
    CloudProviderNotConfigured,
    StreamingChatModel,
    cloud_chat_provider_from_environment,
)

logger = logging.getLogger(__name__)


class CloudHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8_000)


class CloudChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8_000)
    context_summary: str | None = Field(default=None, max_length=4_000)
    history: list[CloudHistoryMessage] = Field(default_factory=list, max_length=HISTORY_MESSAGES)


class CloudChatResponse(BaseModel):
    content: str
    safety_routed: bool
    reason: str | None = None


def create_cloud_app(chat_model: ChatModel | None = None) -> FastAPI:
    """Build the Vercel API without SQLite, keyring, or desktop dependencies."""

    provider = chat_model or cloud_chat_provider_from_environment()
    expected_token = os.getenv("THERAPAI_API_TOKEN")
    app = FastAPI(
        title="TherapAI Cloud Chat API",
        version="0.1.0",
        description="Stateless provider proxy for the TherapAI desktop application.",
    )

    def authorize(authorization: Annotated[str | None, Header()] = None) -> None:
        if expected_token is None:
            if os.getenv("VERCEL"):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Cloud authentication is not configured.",
                )
            return
        if authorization != f"Bearer {expected_token}":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    def respond(request: CloudChatRequest, *, consume_stream: bool = False) -> CloudChatResponse:
        try:
            history = [(message.role, message.content) for message in request.history]
            reply = assess_message(request.content)
            if reply is None and consume_stream and isinstance(provider, StreamingChatModel):
                assembled = "".join(
                    provider.stream_reply(
                        request.content,
                        request.context_summary,
                        history,
                    )
                )
                if not assembled.strip():
                    raise RuntimeError("The cloud provider returned an empty response.")
                reply = screen_provider_reply(ChatReply(assembled.strip(), safety_routed=False))
            elif reply is None:
                reply = screen_provider_reply(
                    provider.reply(request.content, request.context_summary, history)
                )
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        return CloudChatResponse(
            content=reply.content,
            safety_routed=reply.safety_routed,
            reason=reply.reason,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        configured = not isinstance(provider, CloudProviderNotConfigured)
        return {
            "status": "ok" if configured else "degraded",
            "service": "cloud-chat",
            "provider": "configured" if configured else "not_configured",
        }

    @app.post("/v1/cloud-chat", response_model=CloudChatResponse)
    def cloud_chat(request: CloudChatRequest, _: None = Depends(authorize)) -> CloudChatResponse:
        return respond(request)

    @app.post("/v1/cloud-chat/stream")
    def stream_cloud_chat(
        request: CloudChatRequest, _: None = Depends(authorize)
    ) -> StreamingResponse:
        def event_stream() -> Generator[str]:
            # Start the response promptly so the desktop can distinguish provider work from a
            # dead connection. Generated content remains buffered until the mandatory output
            # safety screen has accepted or replaced the complete reply.
            yield f"event: status\ndata: {json.dumps({'stage': 'generating'})}\n\n"
            # The 200 status is already sent, so failures must travel as an event.
            try:
                reply = respond(request, consume_stream=True)
            except HTTPException as exc:
                yield f"event: error\ndata: {json.dumps({'detail': exc.detail})}\n\n"
                return
            except Exception:
                logger.exception("Unexpected cloud chat stream failure")
                detail = "TherapAI cloud chat failed unexpectedly."
                yield f"event: error\ndata: {json.dumps({'detail': detail})}\n\n"
                return
            yield f"event: final\ndata: {json.dumps(reply.model_dump())}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    return app


app = create_cloud_app()

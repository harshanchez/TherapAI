"""Vercel-compatible FastAPI application factory."""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from therapai.application.service import TherapAIService
from therapai.domain.models import CheckIn, Conversation, Message
from therapai.persistence.sqlite import SQLiteRepository
from therapai.providers.chat import (
    DeterministicWellbeingResponder,
    cloud_chat_provider_from_environment,
)
from therapai.security.encryption import (
    TextCipher,
    development_key_from_environment,
    resolve_data_directory,
)


class CheckInRequest(BaseModel):
    mood: int = Field(ge=1, le=5)
    energy: int = Field(ge=1, le=5)
    stress: int = Field(ge=1, le=5)
    note: str | None = Field(default=None, max_length=2_000)


class CheckInResponse(CheckInRequest):
    id: UUID
    created_at: str


class ConversationRequest(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=120)


class ConversationResponse(BaseModel):
    id: UUID
    created_at: str
    title: str


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8_000)


class MessageResponse(BaseModel):
    id: UUID
    created_at: str
    role: str
    content: str


class ChatResponse(BaseModel):
    content: str
    safety_routed: bool
    reason: str | None = None


def _check_in_response(value: CheckIn) -> CheckInResponse:
    return CheckInResponse(
        id=value.id,
        created_at=value.created_at.isoformat(),
        mood=value.mood,
        energy=value.energy,
        stress=value.stress,
        note=value.note,
    )


def _conversation_response(value: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=value.id, created_at=value.created_at.isoformat(), title=value.title
    )


def _message_response(value: Message) -> MessageResponse:
    return MessageResponse(
        id=value.id,
        created_at=value.created_at.isoformat(),
        role=value.role.value,
        content=value.content,
    )


def build_default_service() -> TherapAIService:
    cipher = development_key_from_environment() or TextCipher.from_keyring()
    repository = SQLiteRepository(resolve_data_directory() / "therapai.sqlite3", cipher)
    chat_mode = os.getenv("THERAPAI_CHAT_MODE", "fake").casefold()
    provider = (
        cloud_chat_provider_from_environment()
        if chat_mode == "cloud"
        else DeterministicWellbeingResponder()
    )
    return TherapAIService(repository, provider)


def create_app(service: TherapAIService | None = None) -> FastAPI:
    active_service = service or build_default_service()
    expected_token = os.getenv("THERAPAI_API_TOKEN")
    app = FastAPI(
        title="TherapAI API",
        version="0.1.0",
        description="Desktop and Vercel-compatible wellbeing API boundary.",
    )

    def authorize(
        authorization: Annotated[str | None, Header()] = None,
    ) -> None:
        if expected_token is None:
            return
        if authorization != f"Bearer {expected_token}":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "mode": os.getenv("THERAPAI_CHAT_MODE", "fake")}

    @app.get("/v1/product")
    def product_contract(_: None = Depends(authorize)) -> dict[str, object]:
        return {
            "name": "TherapAI",
            "minimum_age": 18,
            "language": "en",
            "camera_microphone_mvp": "desktop_local_only",
            "chat_history": "encrypted_local_retained",
            "voice_transcripts": "transcribed_locally_then_purged",
        }

    @app.post("/v1/check-ins", response_model=CheckInResponse, status_code=status.HTTP_201_CREATED)
    def create_check_in(request: CheckInRequest, _: None = Depends(authorize)) -> CheckInResponse:
        return _check_in_response(
            active_service.create_check_in(
                request.mood, request.energy, request.stress, request.note
            )
        )

    @app.get("/v1/check-ins", response_model=list[CheckInResponse])
    def list_check_ins(_: None = Depends(authorize)) -> list[CheckInResponse]:
        return [_check_in_response(item) for item in active_service.list_check_ins()]

    @app.post(
        "/v1/conversations",
        response_model=ConversationResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def create_conversation(
        request: ConversationRequest, _: None = Depends(authorize)
    ) -> ConversationResponse:
        return _conversation_response(active_service.create_conversation(request.title))

    @app.get("/v1/conversations", response_model=list[ConversationResponse])
    def list_conversations(_: None = Depends(authorize)) -> list[ConversationResponse]:
        return [_conversation_response(item) for item in active_service.list_conversations()]

    @app.get("/v1/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
    def list_messages(conversation_id: UUID, _: None = Depends(authorize)) -> list[MessageResponse]:
        return [_message_response(item) for item in active_service.list_messages(conversation_id)]

    def reply_or_error(conversation_id: UUID, request: MessageRequest) -> ChatResponse:
        try:
            reply = active_service.send_message(conversation_id, request.content)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        return ChatResponse(
            content=reply.content, safety_routed=reply.safety_routed, reason=reply.reason
        )

    @app.post("/v1/conversations/{conversation_id}/messages", response_model=ChatResponse)
    def send_message(
        conversation_id: UUID,
        request: MessageRequest,
        _: None = Depends(authorize),
    ) -> ChatResponse:
        return reply_or_error(conversation_id, request)

    @app.post("/v1/conversations/{conversation_id}/messages/stream")
    def stream_message(
        conversation_id: UUID,
        request: MessageRequest,
        _: None = Depends(authorize),
    ) -> StreamingResponse:
        def event_stream() -> Generator[str]:
            reply = reply_or_error(conversation_id, request)
            yield f"data: {json.dumps(reply.model_dump())}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    @app.post("/v1/privacy/purge-transcripts")
    def purge_transcripts(_: None = Depends(authorize)) -> dict[str, int]:
        return {"purged": active_service.purge_transcripts()}

    @app.get("/v1/privacy/export")
    def export_data(_: None = Depends(authorize)) -> dict[str, object]:
        return active_service.export_data()

    @app.delete("/v1/privacy/all", status_code=status.HTTP_204_NO_CONTENT)
    def delete_all(_: None = Depends(authorize)) -> None:
        active_service.delete_all()

    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("therapai.api.app:app", host="127.0.0.1", port=8765, reload=False)

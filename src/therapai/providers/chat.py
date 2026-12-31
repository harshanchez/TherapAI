"""Chat provider contract and a safe deterministic development implementation."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Generator, Iterable, Iterator, Sequence
from dataclasses import dataclass
from http.client import HTTPException
from math import ceil
from time import monotonic, sleep
from typing import Never, Protocol, runtime_checkable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from therapai.domain.models import ChatReply
from therapai.providers.prompts import THERAPAI_SYSTEM_PROMPT
from therapai.security.secrets import load_local_secrets

ChatHistory = Sequence[tuple[str, str]]
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_DEFAULT_MODEL = "gemini-helium"
GEMINI_FALLBACK_MODEL = "gemini-3.5-flash-lite"
GROQ_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_DEFAULT_MODEL = "openai/gpt-oss-120b"
MODEL_LABELS = {
    "gemini-helium": "Gemini Helium",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "openai/gpt-oss-120b": "GPT-OSS 120B on Groq",
}
# Groq's edge refuses Python's default "Python-urllib" client name with HTTP 403.
CLIENT_NAME = "TherapAI/1.0"

# About twenty exchanges. The size limit keeps long messages inside free-tier allowances.
HISTORY_MESSAGES = 40
HISTORY_CHARACTERS = 16_000

# A model that timed out is likely to be overloaded, and trying it again would delay every reply.
REST_AFTER_TIMEOUT_SECONDS = 600

logger = logging.getLogger(__name__)


class ChatTimeoutError(RuntimeError):
    """A chat service took too long, so asking it again soon would only cost more time."""


def recent_history(history: ChatHistory) -> list[tuple[str, str]]:
    """Return the newest whole messages that fit, oldest first."""

    kept: list[tuple[str, str]] = []
    room = HISTORY_CHARACTERS
    for role, content in reversed(history):
        if role not in {"user", "assistant"} or not content.strip():
            continue
        room -= len(content)
        if room < 0 or len(kept) == HISTORY_MESSAGES:
            break
        kept.append((role, content))
    return kept[::-1]


class ChatModel(Protocol):
    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        """Return text only. The caller owns persistence and all device actions."""
        ...


@runtime_checkable
class StreamingChatModel(ChatModel, Protocol):
    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> Iterator[str]: ...


class DeterministicWellbeingResponder:
    """A deliberately bounded development fallback, not a model or clinical service."""

    label = "Offline companion"

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        lowered = user_text.casefold()
        if any(word in lowered for word in ("anxious", "anxiety", "overwhelmed", "stress")):
            reply = (
                "That sounds like a lot to hold. Would a small reset help? Try one slow breath in for "
                "four counts, pause, then breathe out for six. If you want, tell me what feels most "
                "pressing right now."
            )
        elif any(word in lowered for word in ("sad", "lonely", "down", "tired")):
            reply = (
                "I'm glad you shared that. You do not have to solve everything at once. What is one "
                "kind, manageable thing you could do in the next ten minutes: water, a short stretch, "
                "or reaching out to someone you trust?"
            )
        elif any(word in lowered for word in ("angry", "frustrated", "upset")):
            reply = (
                "It makes sense to pause when the feeling is intense. Before deciding what to do, see "
                "whether you can name what happened and what you need most: space, clarity, or support."
            )
        else:
            reply = (
                "Thank you for checking in. I can help you reflect, notice patterns, or choose a small "
                "wellbeing action. What would feel most useful to focus on right now?"
            )
        return ChatReply(reply, safety_routed=False)


class OllamaChatProvider:
    """Local-only Ollama chat adapter with automatic installed-model discovery."""

    DEFAULT_URL = "http://127.0.0.1:11434"
    _PREFERRED_MODEL_PREFIXES = (
        "qwen3",
        "qwen2.5",
        "gemma3",
        "llama3.2",
        "deepseek-r1",
    )

    def __init__(self, base_url: str, model: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model

    @property
    def model(self) -> str:
        return self._model

    @classmethod
    def from_values(cls, base_url: str, model: str) -> OllamaChatProvider:
        normalized_url = base_url.strip().rstrip("/")
        normalized_model = model.strip()
        parsed = urlparse(normalized_url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("The local AI URL must be a loopback HTTP address.")
        if not normalized_model:
            raise ValueError("A local Ollama model name is required.")
        return cls(normalized_url, normalized_model)

    @classmethod
    def discover(cls, timeout: float = 0.8) -> OllamaChatProvider | None:
        """Return a provider for an installed local model, without downloading anything."""

        base_url = os.getenv("THERAPAI_OLLAMA_URL", cls.DEFAULT_URL).strip().rstrip("/")
        preferred_model = os.getenv("THERAPAI_OLLAMA_MODEL", "").strip()
        try:
            candidate = cls.from_values(base_url, preferred_model or "discovery-placeholder")
        except ValueError:
            return None
        request = Request(f"{candidate._base_url}/api/tags", method="GET")
        try:
            with urlopen(request, timeout=timeout) as response:  # noqa: S310
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            return None

        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            return None
        names = [
            item.get("name") or item.get("model")
            for item in models
            if isinstance(item, dict)
            and isinstance(item.get("name") or item.get("model"), str)
        ]
        names = [name for name in names if isinstance(name, str) and name.strip()]
        if not names:
            return None

        selected = next((name for name in names if name == preferred_model), None)
        if selected is None and preferred_model:
            selected = next((name for name in names if name.startswith(preferred_model)), None)
        if selected is None:
            selected = next(
                (
                    name
                    for prefix in cls._PREFERRED_MODEL_PREFIXES
                    for name in names
                    if name.casefold().startswith(prefix)
                ),
                names[0],
            )
        return cls(candidate._base_url, selected)

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": THERAPAI_SYSTEM_PROMPT,
            }
        ]
        if context_summary:
            messages.append({"role": "system", "content": context_summary})
        messages.extend(
            {"role": role, "content": content}
            for role, content in recent_history(conversation_history)
        )
        messages.append({"role": "user", "content": user_text})
        payload = json.dumps(
            {
                "model": self._model,
                "messages": messages,
                "stream": False,
                "options": {"temperature": 0.5},
            }
        ).encode("utf-8")
        request = Request(
            f"{self._base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=90) as response:  # noqa: S310
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("The local AI engine is unavailable.") from exc
        try:
            content = data["message"]["content"]
        except (IndexError, KeyError, TypeError) as exc:
            raise RuntimeError("The local AI engine returned an invalid response.") from exc
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("The local AI engine returned an empty response.")
        return ChatReply(content.strip(), safety_routed=False)


class CloudProviderNotConfigured:
    """Explicit production placeholder until the owner configures hosted AI credentials."""

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        raise RuntimeError(
            "Cloud chat is not configured. Use local fallback mode or configure the Vercel provider."
        )


class OpenAICompatibleChatProvider:
    """Bounded OpenAI-compatible adapter with optional Gemini latency controls."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 25,
        max_output_tokens: int | None = None,
        thinking_level: str | None = None,
        reasoning_effort: str | None = None,
        retry_attempts: int = 0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._thinking_level = thinking_level
        self._reasoning_effort = reasoning_effort
        self._retry_attempts = retry_attempts

    @property
    def label(self) -> str:
        return MODEL_LABELS.get(self._model, self._model)

    @property
    def _service_name(self) -> str:
        host = urlparse(self._base_url).hostname or ""
        if host.endswith("groq.com"):
            return "Groq"
        return "Gemini" if host.endswith("googleapis.com") else "The chat service"

    @classmethod
    def from_environment(cls) -> ChatModel:
        return cloud_chat_provider_from_environment()

    @classmethod
    def from_environment_prefix(cls, prefix: str) -> OpenAICompatibleChatProvider | None:
        """Build one OpenAI-compatible provider from a consistently named env group."""

        base_url = os.getenv(f"{prefix}_BASE_URL")
        api_key = os.getenv(f"{prefix}_KEY")
        model = os.getenv(f"{prefix}_MODEL")
        if not any((base_url, api_key, model)):
            return None
        if not (base_url and api_key and model):
            return None
        return cls.from_values(base_url, api_key, model)

    @classmethod
    def from_values(
        cls,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 25,
        max_output_tokens: int | None = None,
        thinking_level: str | None = None,
        reasoning_effort: str | None = None,
        retry_attempts: int = 0,
    ) -> OpenAICompatibleChatProvider:
        normalized_url = base_url.strip()
        normalized_key = api_key.strip()
        normalized_model = model.strip()
        if not (normalized_url and normalized_key and normalized_model):
            raise ValueError("Provider URL, model, and API key are all required.")
        if not normalized_url.startswith(("https://", "http://")):
            raise ValueError("Provider URL must begin with https:// or http://.")
        if retry_attempts < 0:
            raise ValueError("Retry attempts cannot be negative.")
        return cls(
            normalized_url,
            normalized_key,
            normalized_model,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
            thinking_level=thinking_level,
            reasoning_effort=reasoning_effort,
            retry_attempts=retry_attempts,
        )

    def _messages(
        self,
        user_text: str,
        context_summary: str | None,
        conversation_history: ChatHistory,
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": THERAPAI_SYSTEM_PROMPT,
            }
        ]
        if context_summary:
            messages.append({"role": "system", "content": context_summary})
        messages.extend(
            {"role": role, "content": content}
            for role, content in recent_history(conversation_history)
        )
        messages.append({"role": "user", "content": user_text})
        return messages

    def _payload(
        self,
        user_text: str,
        context_summary: str | None,
        conversation_history: ChatHistory,
        *,
        stream: bool,
    ) -> bytes:
        return self._payload_for_messages(
            self._messages(user_text, context_summary, conversation_history),
            stream=stream,
        )

    def _payload_for_messages(
        self,
        messages: Sequence[dict[str, str]],
        *,
        stream: bool,
    ) -> bytes:
        payload: dict[str, object] = {
            "model": self._model,
            "messages": list(messages),
            "stream": stream,
        }
        if self._max_output_tokens is not None:
            payload["max_completion_tokens"] = self._max_output_tokens
        if self._reasoning_effort is not None:
            payload["reasoning_effort"] = self._reasoning_effort
        if self._thinking_level is not None:
            payload["extra_body"] = {
                "google": {
                    "thinking_config": {
                        "thinking_level": self._thinking_level,
                        "include_thoughts": False,
                    }
                }
            }
        return json.dumps(payload).encode("utf-8")

    @staticmethod
    def _stopped_for_length(finish_reason: object) -> bool:
        return isinstance(finish_reason, str) and finish_reason.casefold() in {
            "length",
            "max_tokens",
        }

    @staticmethod
    def _continuation_messages(
        messages: Sequence[dict[str, str]],
        partial_content: str,
    ) -> list[dict[str, str]]:
        return [
            *messages,
            {"role": "assistant", "content": partial_content},
            {
                "role": "user",
                "content": (
                    "Continue exactly where the previous response stopped. Finish the current "
                    "sentence and thought without repeating any earlier text."
                ),
            },
        ]

    def _request(self, payload: bytes) -> Request:
        return Request(
            f"{self._base_url}/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": CLIENT_NAME,
            },
            method="POST",
        )

    def _raise_provider_error(self, exc: Exception) -> Never:
        name = self._service_name
        if isinstance(exc, HTTPError):
            if exc.code in {401, 403}:
                message = f"{name} rejected the API key or project permissions."
            elif exc.code == 429:
                message = f"{name}'s current rate limit or quota has been reached."
            elif exc.code == 400:
                message = f"{name} rejected the model request configuration."
            elif exc.code >= 500:
                message = f"{name} is temporarily unavailable (HTTP {exc.code})."
            else:
                message = f"{name} returned HTTP {exc.code}."
        elif self._is_timeout(exc):
            raise ChatTimeoutError(
                f"{name} did not begin responding within {self._timeout_seconds:.0f} seconds."
            ) from exc
        else:
            message = f"The network connection to {name} is unavailable."
        raise RuntimeError(message) from exc

    @staticmethod
    def _is_timeout(exc: Exception) -> bool:
        return isinstance(exc, TimeoutError) or (
            isinstance(exc, URLError) and isinstance(exc.reason, TimeoutError)
        )

    @classmethod
    def _is_transient_error(cls, exc: Exception) -> bool:
        """Identify quick failures worth one retry before another model is used.

        A timeout has already spent the user's patience, and a used-up quota
        will not return in a second, so the next model answers instead.
        """

        if isinstance(exc, HTTPError):
            return exc.code == 408 or exc.code >= 500
        return isinstance(exc, URLError) and not cls._is_timeout(exc)

    def _open_with_retries(self, request: Request):  # type: ignore[no-untyped-def]
        """Open a request with bounded backoff before failover changes the model."""

        for attempt in range(self._retry_attempts + 1):
            try:
                return urlopen(request, timeout=self._timeout_seconds)  # noqa: S310
            except (HTTPError, URLError, TimeoutError) as exc:
                if attempt >= self._retry_attempts or not self._is_transient_error(exc):
                    self._raise_provider_error(exc)
                delay_seconds = float(2**attempt)
                logger.warning(
                    "Transient failure for model %s (attempt %d/%d); retrying in %.0fs",
                    self._model,
                    attempt + 1,
                    self._retry_attempts + 1,
                    delay_seconds,
                )
                sleep(delay_seconds)
        raise AssertionError("Retry loop must return or raise.")

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        messages = self._messages(user_text, context_summary, conversation_history)
        return ChatReply(self._complete(messages), safety_routed=False)

    def ask(self, instructions: str, text: str) -> str:
        """Answer one request that is not part of a conversation, without the TherapAI persona."""

        return self._complete(
            [{"role": "system", "content": instructions}, {"role": "user", "content": text}]
        )

    def _complete(self, messages: list[dict[str, str]]) -> str:
        assembled = ""
        for continuation_attempt in range(2):
            request = self._request(self._payload_for_messages(messages, stream=False))
            try:
                with self._open_with_retries(request) as response:
                    data = json.loads(response.read().decode("utf-8"))
            except (HTTPError, URLError, TimeoutError) as exc:
                self._raise_provider_error(exc)
            try:
                choice = data["choices"][0]
                content = choice["message"]["content"]
                finish_reason = choice.get("finish_reason")
            except (IndexError, KeyError, TypeError) as exc:
                raise RuntimeError(
                    "The configured cloud provider returned an invalid chat response."
                ) from exc
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("The configured cloud provider returned empty chat content.")
            assembled += content
            if not self._stopped_for_length(finish_reason):
                return assembled.strip()
            if continuation_attempt == 0:
                messages = self._continuation_messages(messages, assembled)
        raise RuntimeError(
            f"{self._service_name} could not finish its response within the output limit."
        )

    def _stream_messages(
        self,
        messages: Sequence[dict[str, str]],
    ) -> Generator[str, None, tuple[str | None, str]]:
        """Yield one request's deltas and return its finish reason and visible content."""

        request = self._request(self._payload_for_messages(messages, stream=True))
        received_content = False
        chunks: list[str] = []
        finish_reason: str | None = None
        try:
            with self._open_with_retries(request) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8").strip()
                    if not line.startswith("data:"):
                        continue
                    encoded_event = line.removeprefix("data:").strip()
                    if encoded_event == "[DONE]":
                        break
                    try:
                        event = json.loads(encoded_event)
                        choice = event["choices"][0]
                        delta = choice.get("delta", {})
                        content = delta.get("content")
                        event_finish_reason = choice.get("finish_reason")
                    except (IndexError, KeyError, TypeError, json.JSONDecodeError) as exc:
                        raise RuntimeError(
                            f"{self._service_name} returned an invalid streaming response."
                        ) from exc
                    if isinstance(event_finish_reason, str):
                        finish_reason = event_finish_reason
                    if isinstance(content, str) and content:
                        received_content = True
                        chunks.append(content)
                        yield content
        except (HTTPError, URLError, TimeoutError) as exc:
            self._raise_provider_error(exc)
        if not received_content:
            raise RuntimeError(f"{self._service_name} returned an empty streaming response.")
        return finish_reason, "".join(chunks)

    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> Iterator[str]:
        """Yield visible text deltas from an OpenAI-compatible SSE response."""

        messages = self._messages(user_text, context_summary, conversation_history)
        assembled = ""
        for continuation_attempt in range(2):
            finish_reason, visible_content = yield from self._stream_messages(messages)
            assembled += visible_content
            if not self._stopped_for_length(finish_reason):
                return
            if continuation_attempt == 0:
                messages = self._continuation_messages(messages, assembled)
        raise RuntimeError(
            f"{self._service_name} could not finish its response within the output limit."
        )


def gemini_chat_provider(
    api_key: str,
    model: str | None = None,
    *,
    timeout_seconds: float = 12,
) -> OpenAICompatibleChatProvider:
    """Create the direct desktop Gemini adapter from a secret already held in memory."""

    normalized_key = api_key.strip()
    if not normalized_key:
        raise ValueError("A Gemini API key is required.")
    return OpenAICompatibleChatProvider.from_values(
        GEMINI_OPENAI_BASE_URL,
        normalized_key,
        model or os.getenv("THERAPAI_GEMINI_MODEL", GEMINI_DEFAULT_MODEL),
        timeout_seconds=timeout_seconds,
        # Thinking tokens share the completion budget. A larger ceiling prevents a low-thinking
        # request from exhausting the budget in the middle of a visible sentence; normal concise
        # responses still stop naturally and therefore do not become slower.
        max_output_tokens=1_024,
        thinking_level="low",
        # Retry only before any streaming text is shown. Once a provider emits text,
        # switching models could duplicate or contradict a visible response.
        retry_attempts=1,
    )


def groq_chat_provider(api_key: str) -> OpenAICompatibleChatProvider:
    """Create the optional backup that answers when Gemini is overloaded or out of quota."""

    return OpenAICompatibleChatProvider.from_values(
        GROQ_OPENAI_BASE_URL,
        api_key,
        os.getenv("THERAPAI_GROQ_MODEL", GROQ_DEFAULT_MODEL),
        timeout_seconds=12,
        max_output_tokens=1_024,
        reasoning_effort="low",
    )


@dataclass(frozen=True)
class ProviderFallback:
    """Which backup answered, and why the model before it could not."""

    answered_by: str
    error: str

    @property
    def reason(self) -> str:
        return f"provider_fallback:{self.answered_by}:{self.error}"


class FailoverChatProvider:
    """Try configured providers in order without sending twice after a successful response.

    A provider that timed out rests for a while: the others are asked first, and it is asked only
    when none of them can answer.
    """

    def __init__(self, providers: Iterable[ChatModel]) -> None:
        self._providers = tuple(providers)
        self._last_fallback: ProviderFallback | None = None
        # When each resting provider may be asked first again, by its position.
        self._resting: dict[int, float] = {}
        if not self._providers:
            raise ValueError("At least one chat provider is required.")

    @property
    def providers(self) -> tuple[ChatModel, ...]:
        return self._providers

    @property
    def last_fallback(self) -> ProviderFallback | None:
        return self._last_fallback

    def _in_order(self) -> tuple[list[tuple[int, ChatModel]], RuntimeError | None]:
        """Return who to ask, resting ones last, and why the first choice is not asked first."""

        now = monotonic()
        resting = [at for at in range(len(self._providers)) if self._resting.get(at, 0) > now]
        awake = [at for at in range(len(self._providers)) if at not in resting]
        reason = None
        if awake and 0 in resting:
            name = getattr(self._providers[0], "label", "The first model")
            minutes = ceil((self._resting[0] - now) / 60)
            reason = RuntimeError(
                f"{name} was too slow, so it is skipped for {minutes} more "
                f"minute{'' if minutes == 1 else 's'}."
            )
        return [(at, self._providers[at]) for at in awake + resting], reason

    def _note_failure(self, at: int, error: RuntimeError) -> None:
        if isinstance(error, ChatTimeoutError):
            self._resting[at] = monotonic() + REST_AFTER_TIMEOUT_SECONDS

    @staticmethod
    def _fallback(provider: ChatModel, error: RuntimeError) -> ProviderFallback:
        return ProviderFallback(getattr(provider, "label", "A backup model"), str(error))

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        self._last_fallback = None
        providers, last_error = self._in_order()
        for at, provider in providers:
            try:
                reply = provider.reply(user_text, context_summary, conversation_history)
                self._resting.pop(at, None)
                if last_error is None:
                    return reply
                self._last_fallback = self._fallback(provider, last_error)
                return ChatReply(
                    reply.content,
                    reply.safety_routed,
                    reason=self._last_fallback.reason,
                )
            except RuntimeError as exc:
                self._note_failure(at, exc)
                last_error = exc
        detail = f" Last error: {last_error}" if last_error else ""
        raise RuntimeError(f"All configured chat providers are unavailable.{detail}") from last_error

    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> Iterator[str]:
        self._last_fallback = None
        providers, last_error = self._in_order()
        for at, provider in providers:
            emitted = False
            try:
                if isinstance(provider, StreamingChatModel):
                    for chunk in provider.stream_reply(
                        user_text,
                        context_summary,
                        conversation_history,
                    ):
                        emitted = True
                        yield chunk
                else:
                    reply = provider.reply(user_text, context_summary, conversation_history)
                    emitted = True
                    yield reply.content
                self._resting.pop(at, None)
                if last_error is not None:
                    self._last_fallback = self._fallback(provider, last_error)
                return
            except RuntimeError as exc:
                self._note_failure(at, exc)
                if emitted:
                    raise RuntimeError("The streamed response was interrupted.") from exc
                last_error = exc
        detail = f" Last error: {last_error}" if last_error else ""
        raise RuntimeError(f"All configured chat providers are unavailable.{detail}") from last_error


def stays_on_this_pc(model: ChatModel) -> bool:
    """Whether a provider answers without sending anything away from this computer."""

    if isinstance(model, FailoverChatProvider):
        return all(stays_on_this_pc(provider) for provider in model.providers)
    return isinstance(model, (DeterministicWellbeingResponder, OllamaChatProvider))


def local_chat_provider() -> tuple[ChatModel, str]:
    """Build the stable desktop provider chain without contacting any cloud service."""

    ollama = OllamaChatProvider.discover()
    fallback = DeterministicWellbeingResponder()
    if ollama is None:
        return fallback, "Offline companion · built-in"
    return FailoverChatProvider((ollama, fallback)), f"Local AI · {ollama.model}"


def desktop_chat_provider_from_secrets() -> tuple[ChatModel, str]:
    """Use Gemini, then Groq when its key is saved; local chat stays an explicit choice."""

    try:
        secrets = load_local_secrets()
    except RuntimeError:
        return CloudProviderNotConfigured(), "Gemini secrets file unreadable"
    api_key = secrets.get("GEMINI_API_KEY")
    if not api_key:
        return CloudProviderNotConfigured(), "Gemini not configured"
    primary_model = os.getenv("THERAPAI_GEMINI_MODEL", GEMINI_DEFAULT_MODEL)
    fallback_model = os.getenv("THERAPAI_GEMINI_FALLBACK_MODEL", GEMINI_FALLBACK_MODEL)
    primary = gemini_chat_provider(api_key, primary_model, timeout_seconds=8)
    groq_key = secrets.get("GROQ_API_KEY")
    backups = [groq_chat_provider(groq_key)] if groq_key else []
    provider = FailoverChatProvider(
        (primary, *backups, gemini_chat_provider(api_key, fallback_model))
    )
    return provider, f"{primary.label} · cloud"


def test_gemini_connection_from_secrets() -> None:
    """Exercise one minimal, unpersisted request without exposing the configured key."""

    try:
        api_key = load_local_secrets().get("GEMINI_API_KEY")
    except RuntimeError as exc:
        raise RuntimeError("The user-only secrets file could not be read.") from exc
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from the user-only secrets file.")
    provider = gemini_chat_provider(api_key)
    reply = provider.reply(
        "This is a private connection diagnostic. Reply with exactly READY and nothing else."
    )
    if not reply.content.strip():
        raise RuntimeError("Gemini returned an empty connection-test response.")


def cloud_chat_provider_from_environment() -> ChatModel:
    """Load Gemini first and an optional Groq fallback from Vercel environment variables."""

    providers = [
        provider
        for prefix in ("THERAPAI_CLOUD_PROVIDER", "THERAPAI_CLOUD_FALLBACK")
        if (provider := OpenAICompatibleChatProvider.from_environment_prefix(prefix)) is not None
    ]
    if not providers:
        return CloudProviderNotConfigured()
    if len(providers) == 1:
        return providers[0]
    return FailoverChatProvider(providers)


class VercelChatGateway:
    """Desktop-side client for TherapAI's stateless Vercel cloud-chat endpoint.

    It receives only the public endpoint and temporary application credential. A hosted-provider key
    remains a Vercel environment variable and never enters the desktop package.
    """

    def __init__(self, endpoint: str, token: str | None = None) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._token = token

    @classmethod
    def from_environment(cls) -> ChatModel:
        endpoint = os.getenv("THERAPAI_CLOUD_API_URL")
        if not endpoint:
            return CloudProviderNotConfigured()
        return cls.from_values(endpoint, os.getenv("THERAPAI_DESKTOP_API_TOKEN", ""))

    @classmethod
    def from_values(cls, endpoint: str, token: str) -> VercelChatGateway:
        """Configure the desktop with its own API endpoint, never a model-provider key."""

        normalized_endpoint = endpoint.strip()
        normalized_token = token.strip()
        if not normalized_endpoint:
            raise ValueError("TherapAI Cloud URL is required.")
        if not normalized_endpoint.startswith(("https://", "http://")):
            raise ValueError("TherapAI Cloud URL must begin with https:// or http://.")
        if not normalized_token:
            raise ValueError("A development access token is required for this cloud deployment.")
        return cls(normalized_endpoint, normalized_token)

    def reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> ChatReply:
        payload = json.dumps(
            {
                "content": user_text,
                "context_summary": context_summary,
                "history": [
                    {"role": role, "content": content}
                    for role, content in recent_history(conversation_history)
                ],
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(
            f"{self._endpoint}/v1/cloud-chat",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=30) as response:  # noqa: S310
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError(
                "TherapAI cloud chat is unavailable. You can return to local fallback mode."
            ) from exc
        try:
            content = data["content"]
            safety_routed = data["safety_routed"]
            reason = data.get("reason")
        except (AttributeError, KeyError, TypeError) as exc:
            raise RuntimeError("TherapAI cloud chat returned an invalid response.") from exc
        if not isinstance(content, str) or not isinstance(safety_routed, bool):
            raise RuntimeError("TherapAI cloud chat returned invalid response fields.")
        return ChatReply(content=content, safety_routed=safety_routed, reason=reason)

    def stream_reply(
        self,
        user_text: str,
        context_summary: str | None = None,
        conversation_history: ChatHistory = (),
    ) -> Iterator[str]:
        """Receive the safety-buffered result over the Vercel SSE connection."""

        payload = json.dumps(
            {
                "content": user_text,
                "context_summary": context_summary,
                "history": [
                    {"role": role, "content": content}
                    for role, content in recent_history(conversation_history)
                ],
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(
            f"{self._endpoint}/v1/cloud-chat/stream",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=35) as response:  # noqa: S310
                event_name = "message"
                for raw_line in response:
                    line = raw_line.decode("utf-8").strip()
                    if line.startswith("event:"):
                        event_name = line.removeprefix("event:").strip()
                        continue
                    if not line.startswith("data:"):
                        if not line:
                            event_name = "message"
                        continue
                    if event_name not in {"final", "error"}:
                        continue
                    try:
                        event = json.loads(line.removeprefix("data:").strip())
                        if event_name == "error":
                            raise RuntimeError(f"TherapAI cloud chat: {event['detail']}")
                        content = event["content"]
                    except (KeyError, TypeError, json.JSONDecodeError) as exc:
                        raise RuntimeError(
                            "TherapAI cloud chat returned an invalid stream."
                        ) from exc
                    if not isinstance(content, str) or not content.strip():
                        raise RuntimeError("TherapAI cloud chat returned empty streamed content.")
                    yield content
                    return
        except (HTTPException, OSError) as exc:
            # URLError, TimeoutError, and dropped connections are all OSError subclasses.
            raise RuntimeError(
                "TherapAI cloud chat is unavailable. You can return to local fallback mode."
            ) from exc
        raise RuntimeError("TherapAI cloud chat ended before returning a validated response.")

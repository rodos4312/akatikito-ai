"""Lightweight, 100% pure-Python OpenAI-compatible client shim for Android (Chaquopy).

Zero Rust / pydantic-core / jiter dependencies. Supports chat.completions.create
(streaming SSE and non-streaming, including tool_calls, reasoning_content, usage)
and models.list() across DeepSeek, Gemini, Anthropic, OpenAI, OpenRouter, Ollama.
"""
from __future__ import annotations

import json
import socket
import ssl
import urllib.error
import urllib.request
from types import SimpleNamespace
from typing import Any, Iterator


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class APIError(Exception):
    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class APIStatusError(APIError):
    pass


_OPTIONAL_FIELDS = frozenset({
    "tool_calls", "reasoning_content", "content", "function_call", "refusal",
    "usage", "finish_reason", "id", "name", "arguments", "type", "role",
    "prompt_tokens", "completion_tokens", "total_tokens", "prompt_tokens_details",
    "cached_tokens", "completion_tokens_details", "reasoning_tokens", "delta", "message",
})


class _Obj(SimpleNamespace):
    def __getattr__(self, name: str) -> Any:
        if name in _OPTIONAL_FIELDS:
            return None
        raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")

    def model_dump(self) -> dict[str, Any]:
        return _to_dict(self)


_RAW_DICT_KEYS = frozenset({"reasoning_details", "model_extra"})


def _to_obj(val: Any) -> Any:
    if isinstance(val, dict):
        return _Obj(**{
            k: (v if k in _RAW_DICT_KEYS else _to_obj(v))
            for k, v in val.items()
        })
    if isinstance(val, list):
        return [_to_obj(x) for x in val]
    return val


def _to_dict(val: Any) -> Any:
    if isinstance(val, SimpleNamespace):
        return {k: _to_dict(v) for k, v in vars(val).items()}
    if isinstance(val, list):
        return [_to_dict(x) for x in val]
    return val


class _StreamResponse:
    def __init__(self, resp):
        self._resp = resp

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self) -> None:
        try:
            self._resp.close()
        except Exception:
            pass

    def __iter__(self) -> Iterator[Any]:
        try:
            for raw_line in self._resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except ValueError:
                    continue
                yield _to_obj(data)
        finally:
            self.close()


class _Completions:
    def __init__(self, client: "OpenAI"):
        self._client = client

    def create(self, **kwargs: Any) -> Any:
        stream = bool(kwargs.get("stream", False))
        timeout = kwargs.pop("timeout", None) or self._client.timeout
        extra_body = kwargs.pop("extra_body", None)
        extra_headers = kwargs.pop("extra_headers", None)
        payload = {k: v for k, v in kwargs.items() if v is not None}
        if isinstance(extra_body, dict):
            payload.update(extra_body)
        url = self._client.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
        }
        if isinstance(extra_headers, dict):
            for hk, hv in extra_headers.items():
                if hv is not None:
                    headers[str(hk)] = str(hv)
        if self._client.api_key:
            headers["Authorization"] = f"Bearer {self._client.api_key}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())
        except (TimeoutError, socket.timeout) as exc:
            raise APIError(f"Timeout σύνδεσης με το μοντέλο AI ({timeout}s).") from exc
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw)
            except ValueError:
                body = {"message": raw}
            raise APIStatusError(f"HTTP {exc.code}: {raw[:300]}", status_code=exc.code, body=body) from exc
        except urllib.error.URLError as exc:
            raise APIError(f"Connection error: {exc.reason}") from exc

        if stream:
            return _StreamResponse(resp)
        try:
            raw = resp.read().decode("utf-8", errors="replace")
            return _to_obj(json.loads(raw))
        finally:
            resp.close()


class _Chat:
    def __init__(self, client: "OpenAI"):
        self.completions = _Completions(client)


class _Models:
    def __init__(self, client: "OpenAI"):
        self._client = client

    def list(self) -> Any:
        url = self._client.base_url.rstrip("/") + "/models"
        headers = {"Accept": "application/json"}
        if self._client.api_key:
            headers["Authorization"] = f"Bearer {self._client.api_key}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._client.timeout, context=_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            raise APIStatusError(f"HTTP {exc.code}: {raw[:300]}", status_code=exc.code) from exc
        items = data.get("data") if isinstance(data, dict) else []
        return _Obj(data=[_to_obj(x) for x in (items or [])])


class OpenAI:
    def __init__(
        self,
        *,
        api_key: str = "",
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 60.0,
        max_retries: int = 0,
        **_extra: Any,
    ):
        self.api_key = str(api_key or "")
        self.base_url = str(base_url or "https://api.openai.com/v1")
        self.timeout = float(timeout or 60.0)
        self.max_retries = int(max_retries or 0)
        self.chat = _Chat(self)
        self.models = _Models(self)

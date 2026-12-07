"""Μοντέλο: μιλάει με κάθε OpenAI-compatible υπηρεσία (DeepSeek, OpenRouter, Ollama)."""

from __future__ import annotations

import copy
import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .config import Config
from .streaming import StreamReply, StreamAssemblyError, usage_of


# Status codes που αξίζουν retry (προσωρινό πρόβλημα)
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_RETRYABLE_ERRORS = ("Connection", "Timeout", "ServiceUnavailable", "InternalServer")


class ModelError(RuntimeError):
    pass


class ModelStopped(ModelError):
    pass


def _interruptible_wait(seconds: float, should_stop=None) -> None:
    """Sleep up to `seconds` in 0.2s slices, raising ModelStopped promptly when `should_stop()` is True."""
    deadline = time.monotonic() + max(0.0, float(seconds or 0.0))
    while True:
        if callable(should_stop) and should_stop():
            raise ModelStopped("Διακόπηκε από τον χρήστη.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.2, remaining))


def _provider_detail(exc: Exception) -> str:
    """Το πραγματικό μήνυμα του παρόχου (π.χ. 'Insufficient balance') αν το στέλνει."""
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        for key in ("error", "message", "detail"):
            value = body.get(key)
            if isinstance(value, dict):
                value = value.get("message") or value.get("type") or value
            if value and isinstance(value, str):
                return value
    return ""


def describe_error(exc: Exception) -> str:
    name = type(exc).__name__
    detail = _provider_detail(exc)
    return f"{name}: {exc}" + (f" — {detail}" if detail else "")


class OpenAIModel:
    # Active source continuity is independent of whether a model emits reasoning.
    keeps_active_history = True
    requires_completion_evidence = True

    def __init__(self, config: Config) -> None:
        from urllib.parse import urlsplit
        from .credential_pool import CREDENTIAL_POOL, resolve_pool_keys

        host = (urlsplit(config.base_url or "").hostname or "").lower()
        effective_key = config.api_key or ("local" if host in ("127.0.0.1", "localhost", "::1") else "")
        if not effective_key:
            raise ModelError(
                "Λείπει το API key. Βάλε AKATIKITO_API_KEY ή διάλεξε κλειδί στο παράθυρο."
            )
        from openai import OpenAI  # τοπικό import: δεν φορτώνεται άδικα

        from .model_guards import EmptyResponseTracker, RateLimitCooldown

        self.config = config
        self._active_stream = None
        self._key_pool = resolve_pool_keys(config, effective_key)
        scope = f"{config.base_url or ''}|{config.model or ''}"
        active_key = CREDENTIAL_POOL.pick(self._key_pool, scope) or (self._key_pool[0] if self._key_pool else effective_key)
        self._active_api_key = active_key
        self._client = OpenAI(base_url=config.base_url, api_key=active_key, max_retries=0)
        self._cooldown = RateLimitCooldown()
        self._empty_guard = EmptyResponseTracker()

    @property
    def preserves_tool_reasoning(self) -> bool:
        from .reasoning_policy import supports_interleaved_reasoning

        return supports_interleaved_reasoning(self.config)

    def _load_model_limits(self) -> tuple[int, int]:
        from .model_limits import resolve_cached_limits

        identity = (self.config.base_url, self.config.model)
        if getattr(self, "_limits_identity", None) != identity:
            self._limits_identity = identity
            base = self.config.base_url or ""
            key = hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
            cache: dict = {}
            should_fetch = "nano-gpt.com" in base or "openrouter.ai" in base
            if should_fetch:
                try:
                    list_models(base, self.config.api_key, timeout=8)
                except Exception:
                    pass  # An unavailable catalogue never prevents use of a configured model.
            try:
                cp = _models_cache_path()
                if cp.is_file():
                    cache = json.loads(cp.read_text(encoding="utf-8") or "{}")
            except (OSError, json.JSONDecodeError):
                cache = {}
            limits = resolve_cached_limits(cache, key, self.config.model)
            self._context_window_tokens = limits.context_tokens
            self._max_output_tokens = limits.max_output_tokens
        return self._context_window_tokens, getattr(self, "_max_output_tokens", 0)

    @property
    def context_window_tokens(self) -> int:
        return self._load_model_limits()[0]

    @property
    def max_output_tokens(self) -> int:
        return self._load_model_limits()[1]

    def _request_messages(self, messages):
        from .reasoning_policy import shape_wire_messages

        return shape_wire_messages(self.config, messages)

    def _pool_scope(self) -> str:
        return f"{self.config.base_url or ''}|{self.config.model or ''}"

    def _rotate_pool_key(self, exc: Exception, rotated_count: list[int]) -> bool:
        from .credential_pool import CREDENTIAL_POOL
        from .model_retry import extract_retry_after, extract_status, is_hard_quota

        pool = getattr(self, "_key_pool", [])
        if len(pool) <= 1 or rotated_count[0] >= len(pool) - 1:
            return False
        next_key = CREDENTIAL_POOL.mark_failure(
            pool, getattr(self, "_active_api_key", ""), self._pool_scope(),
            status=extract_status(exc), hard_quota=is_hard_quota(exc), retry_after=extract_retry_after(exc),
        )
        if not next_key:
            return False
        rotated_count[0] += 1
        self._active_api_key = next_key
        from openai import OpenAI

        self._client = OpenAI(base_url=self.config.base_url, api_key=next_key, max_retries=0)
        return True

    def _try_auto_recover(self, exc: Exception, max_attempts: int, retry_fn, should_stop):
        from .credential_pool import auto_recover_schedule, is_auto_recover_eligible, sleep_auto_recover

        if not is_auto_recover_eligible(exc):
            return None
        for delay in auto_recover_schedule(self.config, max_attempts):
            sleep_auto_recover(_interruptible_wait, delay, should_stop)
            try:
                return retry_fn()
            except Exception as next_exc:  # quality: allow BLE001 — επανεκκίνηση για οποιοδήποτε σφάλμα SDK/δικτύου παρόχου
                if not is_auto_recover_eligible(next_exc):
                    break
        return None

    @staticmethod
    def _protocol_payload(choice):
        # Do not strip, rewrite, summarize or join signed/opaque protocol fields.
        extra = getattr(choice, "model_extra", None) or {}
        if not isinstance(extra, dict):
            extra = {}
        raw = getattr(choice, "reasoning_content", None)
        if raw is None:
            raw = extra.get("reasoning_content")
        if raw is None:
            raw = getattr(choice, "reasoning", None)
        if raw is None:
            raw = extra.get("reasoning")
        payload = {"reasoning_content":raw} if isinstance(raw,str) else {}
        details = getattr(choice, "reasoning_details", None)
        if details is None:
            details = extra.get("reasoning_details")
        if isinstance(details,list):
            payload["reasoning_details"] = copy.deepcopy(details)
        return payload

    @staticmethod
    def _is_retryable(exc: Exception) -> bool:
        """Κρίνει αν το σφάλμα αξίζει να ξαναπροσπαθήσουμε."""
        status = getattr(exc, "status_code", None)
        if status is None:
            # Το OpenAI SDK βάζει το status σε nested response.
            body = getattr(exc, "response", None)
            if body is not None:
                status = getattr(body, "status_code", None)
        if status == 429:
            detail = (_provider_detail(exc) + " " + str(exc)).casefold()
            hard_limits = ("weekly included input token limit exceeded", "daily included input token limit exceeded",
                           "monthly included input token limit exceeded", "insufficient_quota", "quota_exceeded",
                           "insufficient balance")
            if any(marker in detail for marker in hard_limits):
                return False
        if isinstance(status, int) and status in _RETRYABLE_STATUS:
            return True
        name = type(exc).__name__
        if any(word in name for word in _RETRYABLE_ERRORS):
            return True
        return False

    def _format_error(self, exc: Exception) -> str:
        """Φτιάχνει το μήνυμα σφάλματος με συμβουλές ανάλογα με την περίπτωση."""
        message = describe_error(exc)
        status = getattr(exc, "status_code", None)
        if "Connection" in type(exc).__name__:
            message += (
                f" — Δεν έφτασα στη διεύθυνση {self.config.base_url}. "
                "Έλεγξε internet/πληκτρολόγησε σωστή διεύθυνση και ξαναδοκίμασε."
            )
        if status == 402 and "nano-gpt.com" in (self.config.base_url or ""):
            message += (
                " — Το κλειδί σου χρεώνει στο υπόλοιπο, όχι στη συνδρομή. "
                "Άνοιξε nano-gpt.com/api → το κλειδί → Billing → «Subscription first»."
            )
        return message

    def _kwargs(self, messages, tools, cache_key):
        kwargs: dict[str, Any] = {
            "model": self.config.model,
            "messages": self._request_messages(messages),
            "tools": tools or None,
            "tool_choice": "auto" if tools else None,
            "temperature": self.config.temperature,
        }
        # Το prompt_cache_key το καταλαβαίνει μόνο το OpenAI API· αλλού (DeepSeek κ.ά.)
        # το caching είναι αυτόματο και θα απέρριπτε το άγνωστο πεδίο.
        if cache_key and "openai.com" in (self.config.base_url or ""):
            kwargs["extra_body"] = {"prompt_cache_key": cache_key}

        from .reasoning_policy import apply_reasoning_kwargs
        from .request_metrics import record as _record_request_size

        apply_reasoning_kwargs(self.config, kwargs)
        _record_request_size(kwargs.get("messages") or [], kwargs.get("tools"))
        return kwargs

    def _get_fallback_client(self, verdict):
        if not verdict.fallback:
            return None
        from .model_retry import build_fallback_config

        fb_cfg = build_fallback_config(self.config)
        if fb_cfg is None:
            return None
        identity = (fb_cfg.base_url, fb_cfg.model, fb_cfg.api_key)
        fb_client = getattr(self, "_fallback_model", None)
        cached_id = getattr(self, "_fallback_identity", None)
        if fb_client is None or (cached_id is not None and cached_id != identity):
            fb_client = OpenAIModel(fb_cfg)
            self._fallback_model = fb_client
            self._fallback_identity = identity
        on_fb = getattr(self, "on_fallback", None)
        if callable(on_fb):
            try:
                on_fb(fb_cfg.model, verdict.message)
            except Exception:
                pass
        return fb_client

    def _try_fallback_chat(self, messages, tools, cache_key, verdict):
        fb_client = self._get_fallback_client(verdict)
        if fb_client is None:
            return None
        return fb_client.chat(messages, tools=tools, cache_key=cache_key)

    _supports_reasoning_stream = True

    def _try_fallback_stream(self, messages, tools, cache_key, on_delta, should_stop, verdict, on_reasoning=None):
        fb_client = self._get_fallback_client(verdict)
        if fb_client is None:
            return None
        kw = {"tools": tools, "cache_key": cache_key, "on_delta": on_delta, "should_stop": should_stop}
        if on_reasoning is not None and getattr(fb_client, "_supports_reasoning_stream", False):
            kw["on_reasoning"] = on_reasoning
        return fb_client.chat_stream(messages, **kw)

    def _maybe_arm_cooldown(self, exc: Exception | None) -> None:
        from .model_retry import extract_retry_after, extract_status

        cd = getattr(self, "_cooldown", None)
        if cd is not None and extract_status(exc) == 429:
            cd.arm(extract_retry_after(exc))

    def _cooldown_verdict(self):
        from .model_retry import Verdict

        cd = getattr(self, "_cooldown", None)
        if cd is None or not cd.active():
            return None
        rem = int(cd.remaining())
        return Verdict(False, True, message=f"Ο κύριος πάροχος είναι σε cooldown ({rem}s μετά από 429)· χρήση fallback.")

    def _check_empty_and_fallback(self, reply: dict, usage: dict, fallback_fn):
        cd = getattr(self, "_cooldown", None)
        if cd is not None:
            cd.reset()
        eg = getattr(self, "_empty_guard", None)
        identity = (str(self.config.base_url or ""), str(self.config.model or ""))
        if eg is not None and eg.record(identity, reply, usage):
            from .model_retry import Verdict

            fb = fallback_fn(Verdict(False, True, message="Συνεχόμενες κενές απαντήσεις από τον κύριο πάροχο· χρήση fallback."))
            if fb is not None:
                eg.reset()
                return fb
        return reply, usage

    def _chat_once(self, messages, tools, cache_key, kwargs, *, on_delta=None, on_reasoning=None):
        from .deepseek_shield import sanitize_or_rescue_dsml_reply
        from .model_adapters import detect_protocol, dispatch_native_adapter

        proto = detect_protocol(self.config)
        if proto != "openai":
            rep, usg = dispatch_native_adapter(
                proto, self.config, self._active_api_key, messages, tools, on_delta=on_delta, on_reasoning=on_reasoning
            )
            return sanitize_or_rescue_dsml_reply(rep, tools), usg
        response = self._client.chat.completions.create(**kwargs)
        choice = response.choices[0].message
        calls = [{"id": c.id, "name": c.function.name, "arguments": c.function.arguments} for c in (choice.tool_calls or [])]
        reply = {"content": choice.content or "", "tool_calls": calls, "reasoning": self._reasoning_of(choice), **self._protocol_payload(choice)}
        return sanitize_or_rescue_dsml_reply(reply, tools), usage_of(response.usage)

    def chat(
        self, messages: list[dict], tools: list[dict] | None = None, cache_key: str | None = None
    ) -> tuple[dict, dict]:
        from .model_retry import Verdict, classify, extract_retry_after, extract_status

        cd_verdict = self._cooldown_verdict()
        if cd_verdict is not None:
            fb_cd = self._try_fallback_chat(messages, tools, cache_key, cd_verdict)
            if fb_cd is not None:
                return fb_cd

        kwargs = self._kwargs(messages, tools, cache_key)
        last_exc: Exception | None = None
        last_verdict = Verdict(False, False)
        max_attempts = max(1, int(self.config.model_retry_attempts))
        rotated = [0]
        attempt = 0
        while attempt < max_attempts:
            try:
                reply, usage = self._chat_once(messages, tools, cache_key, kwargs)
                return self._check_empty_and_fallback(reply, usage, lambda v: self._try_fallback_chat(messages, tools, cache_key, v))
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if self._rotate_pool_key(exc, rotated):
                    continue
                if self._recover_rejected_field(exc, False, attempt, max_attempts, kwargs):
                    continue
                attempt += 1
                last_verdict = classify(
                    extract_status(exc), exc, attempt, max_attempts=max_attempts,
                    base_delay=self.config.model_retry_delay, backoff=self.config.model_retry_backoff,
                    retry_after=extract_retry_after(exc),
                )
                if not last_verdict.retry:
                    break
                if last_verdict.wait > 0:
                    _interruptible_wait(last_verdict.wait, getattr(self, "_should_stop", None))

        fb_result = self._try_fallback_chat(messages, tools, cache_key, last_verdict)
        if fb_result is not None:
            self._maybe_arm_cooldown(last_exc)
            return fb_result
        recovered = self._try_auto_recover(last_exc, max_attempts, lambda: self._chat_once(messages, tools, cache_key, kwargs), getattr(self, "_should_stop", None))
        if recovered is not None:
            return recovered
        prefix = f"{last_verdict.message} " if last_verdict.message else ""
        raise ModelError(prefix + self._format_error(last_exc)) from last_exc

    def cancel_stream(self):
        stream = getattr(self, "_active_stream", None)
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass  # The reader reports cancellation; never retry a partially read stream.

    def _handle_stream_failure(
        self, exc, received, attempt, attempts, messages, tools, cache_key, on_delta, should_stop, on_reasoning=None
    ):
        from .model_retry import classify, extract_retry_after, extract_status

        if received:
            detail = describe_error(exc)
            cause = exc.__cause__
            if cause is not None:
                detail += f" ({type(cause).__name__}: {cause})"
            raise ModelError("Η ροή διακόπηκε πριν ολοκληρωθεί: " + detail) from exc
        if isinstance(exc, StreamAssemblyError):
            raise ModelError(self._format_error(exc)) from exc
        verdict = classify(
            extract_status(exc),
            exc,
            attempt + 1,
            max_attempts=attempts,
            base_delay=self.config.model_retry_delay,
            backoff=self.config.model_retry_backoff,
            retry_after=extract_retry_after(exc),
        )
        if verdict.retry:
            if verdict.wait > 0:
                _interruptible_wait(verdict.wait, should_stop)
            return None
        fb_result = self._try_fallback_stream(
            messages, tools, cache_key, on_delta, should_stop, verdict, on_reasoning=on_reasoning
        )
        if fb_result is not None:
            self._maybe_arm_cooldown(exc)
            return fb_result
        prefix = f"{verdict.message} " if verdict.message else ""
        raise ModelError(prefix + self._format_error(exc)) from exc

    @staticmethod
    def _consume_stream(stream, assembled, on_delta, on_reasoning, should_stop, received_flag):
        for chunk in stream:
            received_flag[0] = True
            if should_stop():
                raise ModelStopped("Η ροή σταμάτησε από τον χρήστη.")
            text = assembled.feed(chunk)
            if assembled.last_reasoning and on_reasoning:
                on_reasoning(assembled.last_reasoning)
            if text and on_delta:
                on_delta(text)

    def _recover_rejected_field(self, exc: Exception, received: bool, attempt: int, attempts: int, kwargs: dict) -> bool:
        from .model_retry import extract_status
        from .reasoning_policy import recover_rejected_reasoning_kwargs

        detail = _provider_detail(exc) + " " + str(exc)
        return recover_rejected_reasoning_kwargs(self.config, detail, extract_status(exc), received, attempt, attempts, kwargs)

    @staticmethod
    def _strip_rejected_stream_option(exc: Exception, received: bool, attempt: int, attempts: int, kwargs: dict) -> bool:
        if received or attempt + 1 >= attempts or getattr(exc, "status_code", None) not in (400, 422):
            return False
        detail = (_provider_detail(exc) + " " + str(exc)).casefold()
        if not any(word in detail for word in ("unsupported", "not supported", "unknown", "unrecognized", "not permitted")):
            return False
        if "stream_options" in detail and "stream_options" in kwargs:
            kwargs.pop("stream_options")
            return True
        if "stream" in detail and kwargs.get("stream"):
            kwargs.pop("stream")
            kwargs.pop("stream_options", None)
            return True
        return False

    def _run_stream_once(self, proto, messages, tools, cache_key, kwargs, on_delta, on_reasoning, should_stop, received_flag):
        if proto != "openai":
            reply, usage = self._chat_once(messages, tools, cache_key, kwargs, on_delta=on_delta, on_reasoning=on_reasoning)
            return self._check_empty_and_fallback(
                reply, usage,
                lambda v: self._try_fallback_stream(messages, tools, cache_key, on_delta, should_stop, v, on_reasoning=on_reasoning),
            )
        stream = self._client.chat.completions.create(**kwargs)
        self._active_stream = stream
        if should_stop():
            raise ModelStopped("Η ροή σταμάτησε από τον χρήστη.")
        if not kwargs.get("stream"):
            from .deepseek_shield import sanitize_or_rescue_dsml_reply

            choice = stream.choices[0].message
            calls = [{"id": c.id, "name": c.function.name, "arguments": c.function.arguments} for c in (choice.tool_calls or [])]
            rep = {"content": choice.content or "", "tool_calls": calls,
                   "reasoning": self._reasoning_of(choice), **self._protocol_payload(choice)}
            return sanitize_or_rescue_dsml_reply(rep, tools), usage_of(stream.usage)
        assembled = StreamReply()
        self._consume_stream(stream, assembled, on_delta, on_reasoning, should_stop, received_flag)
        if should_stop():
            raise ModelStopped("Η ροή σταμάτησε από τον χρήστη.")
        from .deepseek_shield import sanitize_or_rescue_dsml_reply

        return self._check_empty_and_fallback(
            sanitize_or_rescue_dsml_reply(assembled.reply(), tools), assembled.usage,
            lambda v: self._try_fallback_stream(messages, tools, cache_key, on_delta, should_stop, v, on_reasoning=on_reasoning),
        )

    def chat_stream(self, messages, tools=None, cache_key=None, on_delta=None, should_stop=None, on_reasoning=None):
        """One streamed completion. Retry only before any response chunk was received."""
        from .model_adapters import detect_protocol

        should_stop = should_stop or (lambda: False)
        cd_verdict = self._cooldown_verdict()
        if cd_verdict is not None:
            fb_cd = self._try_fallback_stream(
                messages, tools, cache_key, on_delta, should_stop, cd_verdict, on_reasoning=on_reasoning
            )
            if fb_cd is not None:
                return fb_cd
        proto = detect_protocol(self.config)
        kwargs = self._kwargs(messages, tools, cache_key)
        kwargs.update(stream=True, stream_options={"include_usage": True},
                      timeout=max(1.0, float(self.config.model_stream_timeout)))
        attempts = max(1, self.config.model_retry_attempts)
        rotated, last_exc = [0], None
        for attempt in range(attempts):
            received_flag = [False]
            try:
                if should_stop():
                    raise ModelStopped("Η ροή σταμάτησε από τον χρήστη.")
                return self._run_stream_once(proto, messages, tools, cache_key, kwargs, on_delta, on_reasoning, should_stop, received_flag)
            except ModelStopped:
                raise
            except Exception as exc:
                last_exc = exc
                received = received_flag[0]
                if should_stop():
                    raise ModelStopped("Η ροή σταμάτησε από τον χρήστη.") from exc
                if not received and self._rotate_pool_key(exc, rotated):
                    continue
                if self._strip_rejected_stream_option(exc, received, attempt, attempts, kwargs):
                    continue
                if self._recover_rejected_field(exc, received, attempt, attempts, kwargs):
                    continue
                try:
                    fb_res = self._handle_stream_failure(
                        exc, received, attempt, attempts, messages, tools, cache_key, on_delta, should_stop, on_reasoning=on_reasoning
                    )
                except ModelError:
                    rec = None if received else self._try_auto_recover(
                        exc, attempts, lambda: self._chat_once(messages, tools, cache_key, self._kwargs(messages, tools, cache_key)), should_stop
                    )
                    if rec is not None:
                        return rec
                    raise
                if fb_res is not None:
                    return fb_res
            finally:
                stream = self._active_stream
                self._active_stream = None
                if stream is not None and callable(getattr(stream, "close", None)):
                    try:
                        stream.close()
                    except Exception:
                        pass
        raise ModelError(self._format_error(last_exc) if last_exc else "Δεν ολοκληρώθηκε η κλήση μοντέλου.")

    @staticmethod
    def _reasoning_of(choice: Any) -> str:
        """Η «σκέψη» του μοντέλου, όταν τη δίνει (π.χ. deepseek-reasoner, GLM, nano-gpt)."""
        raw = getattr(choice, "reasoning_content", None)
        if raw is None:
            raw = getattr(choice, "reasoning", None)
        if raw is None:
            extra = getattr(choice, "model_extra", None) or {}
            if isinstance(extra, dict):
                raw = extra.get("reasoning_content") or extra.get("reasoning")
        return str(raw or "").strip()


class ScriptedModel:
    """Για δοκιμές χωρίς δίκτυο: απαντάει με προκαθορισμένη σειρά."""

    def __init__(self, script: list[dict]) -> None:
        self.script = list(script)
        self.calls = 0
        self.seen: list[list[dict]] = []

    def chat(
        self, messages: list[dict], tools: list[dict] | None = None, cache_key: str | None = None
    ) -> tuple[dict, dict]:
        self.seen.append(list(messages))
        step = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        reply = {
            "content": step.get("content", ""),
            "reasoning": step.get("reasoning", ""),
            "tool_calls": [
                {"id": f"call_{i}", "name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}
                for i, c in enumerate(step.get("tool_calls", []))
            ],
        }
        return reply, {"prompt_tokens": 20, "completion_tokens": 10, "cache_hit_tokens": 0, "cache_miss_tokens": 0}


def tool_call(name: str, **arguments: Any) -> dict:
    """Βοηθητικό για τα scripted σενάρια."""
    return {"name": name, "arguments": arguments}


# --------------------------------------------------------------------------- πάροχοι

PROVIDERS: dict[str, str] = {
    "DeepSeek": "https://api.deepseek.com/v1",
    "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "Anthropic (Claude)": "https://api.anthropic.com/v1",
    "OpenAI": "https://api.openai.com/v1",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "NanoGPT (συνδρομή)": "https://api.nano-gpt.com/api/subscription/v1",
    "NanoGPT (credits)": "https://api.nano-gpt.com/api/v1",
    "Z.ai (GLM)": "https://api.z.ai/api/paas/v4",
    "Ollama (τοπικό)": "http://localhost:11434/v1",
    "Custom": "",
}

# Έτοιμες προτάσεις μοντέλων ώστε να μη χρειάζεται πληκτρολόγηση.
# Όπου δεν είμαστε σίγουροι για ονόματα, το αφήνουμε κενό: το «Φόρτωση μοντέλων»
# φέρνει την αληθινή λίστα από τον πάροχο.
PROVIDER_MODELS: dict[str, list[str]] = {
    "DeepSeek": ["deepseek-chat", "deepseek-reasoner", "deepseek-flash"],
    "Google Gemini": ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.0-flash"],
    "Anthropic (Claude)": ["claude-sonnet-4-20250514", "claude-3-7-sonnet-20250219", "claude-3-5-haiku-20241022"],
    "OpenAI": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    "OpenRouter": [],
    "NanoGPT (συνδρομή)": ["deepseek-ai/DeepSeek-V3.1", "qwen/qwen3.5-32b"],
    "NanoGPT (credits)": [],
    "Z.ai (GLM)": ["glm-4.6", "glm-4.5", "glm-4.5-air"],
    "Ollama (τοπικό)": [],
    "Custom": [],
}

PROVIDER_HINTS: dict[str, str] = {
    "DeepSeek": "deepseek-reasoner δείχνει και τη σκέψη του βήμα-βήμα.",
    "Google Gemini": "Κλειδί από aistudio.google.com (Google AI Studio).",
    "Anthropic (Claude)": "Κλειδί από console.anthropic.com (OpenAI-compatible API).",
    "OpenAI": "Θέλει κλειδί από platform.openai.com.",
    "OpenRouter": "Πάτα «Φόρτωση μοντέλων» για τη λίστα (π.χ. deepseek/deepseek-chat).",
    "NanoGPT (συνδρομή)": "Χρεώνει στη μηνιαία συνδρομή σου. Δείχνω μόνο όσα καλύπτει.",
    "NanoGPT (credits)": "Πληρώνεις με υπόλοιπο (pay-as-you-go) — δείχνει όλα τα μοντέλα.",
    "Z.ai (GLM)": "Κλειδί από z.ai. Αν έχεις πακέτο coding, άλλαξε τη διεύθυνση σε "
    "https://api.z.ai/api/coding/paas/v4 με «Custom».",
    "Ollama (τοπικό)": "Δεν θέλει κλειδί — άφησέ το κενό. Θέλει ανοιχτό ollama serve.",
    "Custom": "Οποιαδήποτε υπηρεσία μιλάει τη γλώσσα του OpenAI (…/v1).",
}


def _models_cache_path() -> Path:
    path = Path(__file__).resolve().parents[1] / "data" / "cache" / "models.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


_MODELS_TTL_SECONDS = 24 * 3600


def _fetch_detailed(base_url: str, api_key: str, timeout: float) -> list[dict]:
    """Λίστα μοντέλων με λεπτομέρειες (χωρίς το openai SDK, για να περάσουμε ?detailed=true)."""
    import urllib.request

    # Ο κατάλογος είναι ο ίδιος για συνδρομή και credits — δείχνει πάντα το api/v1.
    root = "https://api.nano-gpt.com/api/v1" if "nano-gpt.com" in (base_url or "") else base_url.rstrip("/")
    url = root.rstrip("/") + "/models?detailed=true"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"} if api_key else {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    items = payload.get("data") if isinstance(payload, dict) else None
    return items if isinstance(items, list) else []


def _fetch_provider_models(base_url: str, api_key: str, timeout: float, nano: bool) -> list[dict]:
    from .model_limits import extract_item_limits
    from .vision_detect import extract_item_vision

    if nano:
        raw = _fetch_detailed(base_url, api_key, timeout)
        out_nano: list[dict] = []
        for item in raw:
            if not item.get("id"):
                continue
            row = {
                "id": str(item.get("id") or ""),
                "included": bool((item.get("subscription") or {}).get("included")),
                "available": item.get("available") is not False,
                "context_length": extract_item_limits(item)[0],
                "max_output_tokens": extract_item_limits(item)[1],
            }
            vis = extract_item_vision(item)
            if vis is not None:
                row["supports_vision"] = vis
            out_nano.append(row)
        return out_nano
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key or "not-needed", timeout=timeout)
    response = client.models.list()
    models = []
    for item in response.data:
        mid = getattr(item, "id", "")
        if not mid:
            continue
        ctx_len, max_out = extract_item_limits(item)
        row = {"id": mid, "included": True, "available": True}
        if ctx_len:
            row["context_length"] = ctx_len
        if max_out:
            row["max_output_tokens"] = max_out
        vis = extract_item_vision(item)
        if vis is not None:
            row["supports_vision"] = vis
        models.append(row)
    return models


def list_models(
    base_url: str,
    api_key: str = "",
    timeout: float = 15.0,
    force: bool = False,
    only_subscription: bool = True,
) -> list[str]:
    """Λίστα μοντέλων με τοπική cache 24 ωρών.

    Για το NanoGPT κρατά μόνο όσα καλύπτει η μηνιαία συνδρομή (αυτά που έχουν
    ``subscription.included = true``), γιατί τα υπόλοιπα θέλουν pay-as-you-go
    υπόλοιπο και γυρίζουν 402.
    """
    nano = "nano-gpt.com" in (base_url or "")
    cache_path = _models_cache_path()
    cache: dict = {}
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            cache = {}

    key = hashlib.sha1(base_url.encode("utf-8")).hexdigest()[:12]
    entry = cache.get(key) if isinstance(cache, dict) else None
    fresh = (
        isinstance(entry, dict)
        and time.time() - float(entry.get("at") or 0) < _MODELS_TTL_SECONDS
        and bool(entry.get("detailed")) == nano
        and entry.get("schema") == 4
    )
    if force or not fresh:
        models = _fetch_provider_models(base_url, api_key, timeout, nano)
        if isinstance(cache, dict):
            cache[key] = {"at": time.time(), "models": models, "detailed": nano, "schema": 4}
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        entry = cache[key]

    items = [item for item in ((entry or {}).get("models") or []) if isinstance(item, dict)]
    usable = [item for item in items if item.get("available", True)]
    # Φιλτράρουμε μόνο στη διεύθυνση της συνδρομής· στο «credits» θέλεις να βλέπεις όλα.
    if "nano-gpt.com" in (base_url or "") and "/subscription/" in (base_url or "") and only_subscription:
        usable = [item for item in usable if item.get("included")]
    ids = {str(item.get("id")) for item in usable if item.get("id")}
    return sorted(ids, key=lambda name: (_priority(name), name.lower()))


# Τα γνωστά/δυνατά μοντέλα πρώτα στη λίστα — δεν κρύβεται τίποτα, απλώς δεν ψάχνεις
# μέσα σε 280 ονόματα για το deepseek.
_PREFERRED = (
    "deepseek",
    "qwen",
    "glm",
    "claude",
    "gpt-",
    "gemini",
    "kimi",
    "minimax",
    "mistral",
    "llama",
    "grok",
)


def _priority(model_id: str) -> int:
    lower = model_id.lower()
    return 0 if any(word in lower for word in _PREFERRED) else 1

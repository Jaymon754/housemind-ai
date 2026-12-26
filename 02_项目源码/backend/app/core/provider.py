"""Safe, per-request provider telemetry. Never store prompts, replies or credentials."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import time


_collector: ContextVar[list[dict] | None] = ContextVar("provider_calls", default=None)


@contextmanager
def collect_calls():
    records = []
    token = _collector.set(records)
    try:
        yield records
    finally:
        _collector.reset(token)


def _count(value):
    return value if type(value) is int and value >= 0 else None


def complete(client, stage: str, *, record_to=None, **options):
    """Request bounded non-thinking output from the official DeepSeek models only."""
    url = str(getattr(client, "base_url", "")).rstrip("/")
    if url in {"https://api.deepseek.com", "https://api.deepseek.com/v1"} and options["model"] in {
        "deepseek-flash", "deepseek-v4-flash", "deepseek-v4-pro",
    }:
        options["extra_body"] = {"thinking": {"type": "disabled"}}
    calls = _collector.get() if record_to is None else record_to
    record = {"stage": stage, "model": options["model"], "result": "error"}
    start = time.perf_counter()
    try:
        response = client.chat.completions.create(**options)
        usage = getattr(response, "usage", None)
        record.update(
            result="received",
            input_tokens=_count(getattr(usage, "prompt_tokens", None)),
            output_tokens=_count(getattr(usage, "completion_tokens", None)),
            total_tokens=_count(getattr(usage, "total_tokens", None)),
            cache_hit_tokens=_count(getattr(usage, "prompt_cache_hit_tokens", None)),
        )
        # Indicative CNY range, DeepSeek published off-peak / peak tariff on 2026-12-26.
        # Never estimate an unknown endpoint or silently treat missing counters as free.
        hits, incoming, outgoing = record["cache_hit_tokens"], record["input_tokens"], record["output_tokens"]
        if (url in {"https://api.deepseek.com", "https://api.deepseek.com/v1"}
                and options["model"] in {"deepseek-flash", "deepseek-v4-pro"} and None not in (hits, incoming, outgoing)
                and hits <= incoming and incoming + outgoing == record["total_tokens"]):
            cached, regular, output = (0.15, 4.5, 13.5) if options["model"] == "deepseek-v4-pro" else (0.02, 1, 4)
            low = (hits * cached + (incoming-hits) * regular + outgoing * output) / 1_000_000
            record["tariff_cny"] = [round(low, 8), round(low * 2, 8)]
        return response
    except Exception as exc:
        status = _count(getattr(exc, "status_code", None))
        if status in {400, 401, 402, 403, 404, 408, 422, 429, 500, 503}:
            record["result"] = "http_" + str(status)
        elif isinstance(exc, TimeoutError) or type(exc).__name__ == "APITimeoutError":
            record["result"] = "timeout"
        elif type(exc).__name__ == "APIConnectionError":
            record["result"] = "connection"
        raise
    finally:
        record["elapsed_ms"] = round((time.perf_counter() - start) * 1000)
        if calls is not None:
            calls.append(record)

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .config import Settings, estimate_cost, get_settings

T = TypeVar("T", bound=BaseModel)


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    fn: Callable[[dict], str]


@dataclass
class Trace:
    calls: list[dict] = field(default_factory=list)
    tool_calls: list[dict] = field(default_factory=list)

    def record(self, step: str, model: str, usage: Any, latency_s: float) -> None:
        tin, tout = int(usage.input_tokens), int(usage.output_tokens)
        self.calls.append({
            "step": step, "model": model, "input_tokens": tin, "output_tokens": tout,
            "latency_s": round(latency_s, 2), "cost_usd": estimate_cost(model, tin, tout),
        })

    def totals(self) -> dict:
        return {
            "llm_calls": len(self.calls),
            "input_tokens": sum(c["input_tokens"] for c in self.calls),
            "output_tokens": sum(c["output_tokens"] for c in self.calls),
            "cost_usd": round(sum(c["cost_usd"] for c in self.calls), 5),
            "llm_seconds": round(sum(c["latency_s"] for c in self.calls), 2),
            "tool_calls": len(self.tool_calls),
        }

    def to_dict(self) -> dict:
        return {"calls": self.calls, "tool_calls": self.tool_calls, "totals": self.totals()}


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def structured(self, *, step: str, model: str, system: str, user: str, schema: type[T], trace: Trace,
                   max_tokens: int = 4096) -> T: ...

    def agent_loop(self, *, step: str, model: str, system: str, user: str, tools: list[ToolSpec],
                   final_schema: type[T], max_tool_calls: int, trace: Trace,
                   on_tool_call: Callable[[str, dict], None] | None = None, max_tokens: int = 4096) -> T: ...

    def stream_text(self, *, step: str, model: str, system: list[str], messages: list[dict], trace: Trace,
                    max_tokens: int = 2048) -> Iterator[str]: ...


def _submit_tool(schema: type[BaseModel], name: str) -> dict:
    return {
        "name": name,
        "description": f"Submit your final answer as a {schema.__name__} object.",
        "input_schema": schema.model_json_schema(),
    }


def make_client(settings: Settings | None = None) -> anthropic.Anthropic:
    """Anthropic client: the direct Anthropic API if ANTHROPIC_API_KEY is set, otherwise the MIT Parley gateway."""
    s = settings or get_settings()
    if s.anthropic_api_key:
        return anthropic.Anthropic(api_key=s.anthropic_api_key, max_retries=3, timeout=90.0)
    if s.parley_api_key:
        return anthropic.Anthropic(api_key=s.parley_api_key, base_url=s.parley_base_url, max_retries=3, timeout=90.0)
    raise LLMError("No model key is set. Add ANTHROPIC_API_KEY or PARLEY_API_KEY to backend/.env.")


class ParleyLLM:
    """Claude via the Anthropic API or the MIT Parley gateway (same API shape)."""

    def __init__(self, client: Any = None, settings: Settings | None = None) -> None:
        self.client = client if client is not None else make_client(settings)

    def _create(self, step: str, trace: Trace, **kwargs):
        t0 = time.monotonic()
        resp = self.client.messages.create(**kwargs)
        trace.record(step, kwargs["model"], resp.usage, time.monotonic() - t0)
        return resp

    def structured(self, *, step, model, system, user, schema, trace, max_tokens=4096):
        tool = _submit_tool(schema, "submit")
        messages: list[dict] = [{"role": "user", "content": user}]
        error = ""
        for _attempt in range(2):
            resp = self._create(step, trace, model=model, system=system, max_tokens=max_tokens,
                                messages=messages, tools=[tool], tool_choice={"type": "tool", "name": "submit"})
            block = next((b for b in resp.content if b.type == "tool_use" and b.name == "submit"), None)
            if block is not None:
                try:
                    return schema.model_validate(block.input)
                except ValidationError as exc:
                    error = str(exc)
                feedback = {"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                            "content": f"Invalid input: {error}. Call submit again with corrected input."}
            else:
                error = "model did not call submit"
                feedback = {"type": "text", "text": "You must call the submit tool."}
            messages = [*messages, {"role": "assistant", "content": resp.content},
                        {"role": "user", "content": [feedback]}]
        raise LLMError(f"{step}: output failed validation after retry: {error}")

    def agent_loop(self, *, step, model, system, user, tools, final_schema, max_tool_calls, trace,
                   on_tool_call=None, max_tokens=4096):
        submit = _submit_tool(final_schema, "submit_memo")
        defs = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        by_name = {t.name: t for t in tools}
        messages: list[dict] = [{"role": "user", "content": user}]
        used, retried = 0, False
        for _turn in range(max_tool_calls + 4):
            can_use_tools = used < max_tool_calls
            resp = self._create(
                step, trace, model=model, system=system, max_tokens=max_tokens, messages=messages,
                tools=[*defs, submit],
                tool_choice={"type": "any"} if can_use_tools else {"type": "tool", "name": "submit_memo"},
            )
            uses = [b for b in resp.content if b.type == "tool_use"]
            final = next((b for b in uses if b.name == "submit_memo"), None)
            results: list[dict] = []
            if final is not None:
                try:
                    return final_schema.model_validate(final.input)
                except ValidationError as exc:
                    if retried:
                        raise LLMError(f"{step}: final answer failed validation after retry: {exc}") from exc
                    retried = True
                    for b in uses:
                        msg = (f"Invalid input: {exc}. Call submit_memo again with corrected input."
                               if b is final else "Not executed.")
                        results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True, "content": msg})
            else:
                for b in uses:
                    if b.name not in by_name:
                        out = f"Unknown tool '{b.name}'."
                    elif used >= max_tool_calls:
                        out = "Tool budget exhausted. Call submit_memo now."
                    else:
                        used += 1
                        args = dict(b.input)
                        try:
                            out = str(by_name[b.name].fn(args))
                        except Exception as exc:  # report to the model, keep going
                            out = f"Tool error: {type(exc).__name__}: {exc}"
                        trace.tool_calls.append({"step": step, "tool": b.name, "input": args, "output_chars": len(out)})
                        if on_tool_call:
                            on_tool_call(b.name, args)
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": out[:12000]})
                if not uses:
                    results.append({"type": "text", "text": "Call a research tool or submit_memo."})
            messages = [*messages, {"role": "assistant", "content": resp.content}, {"role": "user", "content": results}]
        raise LLMError(f"{step}: agent loop did not finish")

    def stream_text(self, *, step, model, system, messages, trace, max_tokens=2048):
        """Stream a plain-text reply. The last system block is cached, so follow-up turns reuse it."""
        blocks = [{"type": "text", "text": t} for t in system]
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
        t0 = time.monotonic()
        with self.client.messages.stream(model=model, max_tokens=max_tokens, system=blocks, messages=messages) as stream:
            yield from stream.text_stream
            final = stream.get_final_message()
        trace.record(step, model, final.usage, time.monotonic() - t0)

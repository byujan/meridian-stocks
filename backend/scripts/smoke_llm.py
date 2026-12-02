"""Check model access (Anthropic API or Parley) and confirm model IDs.

Usage (from backend/): uv run python scripts/smoke_llm.py
"""
from app.config import get_settings
from app.llm import LLMError, make_client

s = get_settings()
try:
    client = make_client(s)
except LLMError as exc:
    raise SystemExit(str(exc))
print("Using", "Anthropic API" if s.anthropic_api_key else f"Parley ({s.parley_base_url})")

try:
    print("Models offered:", [m.id for m in client.models.list(limit=100).data])
except Exception as exc:  # Parley may not expose the models endpoint
    print("Model listing unavailable:", type(exc).__name__)

for model in dict.fromkeys([s.fast_model, s.strong_model]):
    reply = client.messages.create(
        model=model, max_tokens=20, messages=[{"role": "user", "content": "Reply with the word OK."}]
    )
    print(f"{model} -> {reply.content[0].text.strip()!r} (in={reply.usage.input_tokens}, out={reply.usage.output_tokens})")


# --- Forced tool_choice and nested schemas: the capabilities the real pipeline depends on ---
from pydantic import BaseModel  # noqa: E402

from app.agents.schemas import SentimentBatch  # noqa: E402
from app.llm import ParleyLLM, ToolSpec, Trace  # noqa: E402


class Item(BaseModel):
    name: str


class Box(BaseModel):
    items: list[Item]


llm = ParleyLLM()

print("\nstructured() with forced tool_choice (SentimentBatch):")
try:
    print(llm.structured(step="smoke", model=s.fast_model, system="Rate sentiment.",
                         user="[n0] Company beats earnings.", schema=SentimentBatch, trace=Trace()))
except Exception as exc:
    print(f"FAILED: {type(exc).__name__}: {exc}")

print("\nagent_loop() with a tool and a nested final schema (Box of Items):")
trace = Trace()
try:
    echo = ToolSpec(name="echo", description="Echo the given text back.",
                    input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
                    fn=lambda args: str(args.get("text", "")))
    print(llm.agent_loop(step="smoke", model=s.strong_model, system="Call echo once with 'hello', then submit a Box "
                         "containing one item named after the echoed text.", user="Go.", tools=[echo],
                         final_schema=Box, max_tool_calls=1, trace=trace))
    print("trace totals:", trace.totals())
except Exception as exc:
    print(f"FAILED: {type(exc).__name__}: {exc}")

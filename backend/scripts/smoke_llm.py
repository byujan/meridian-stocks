"""Check Parley access and confirm model IDs.

Usage (from backend/): uv run python scripts/smoke_llm.py
"""
import anthropic

from app.config import get_settings

s = get_settings()
if not s.parley_api_key:
    raise SystemExit("PARLEY_API_KEY is missing from backend/.env")

client = anthropic.Anthropic(api_key=s.parley_api_key, base_url=s.parley_base_url)

try:
    print("Models offered:", [m.id for m in client.models.list(limit=100).data])
except Exception as exc:  # Parley may not expose the models endpoint
    print("Model listing unavailable:", type(exc).__name__)

for model in dict.fromkeys([s.fast_model, s.strong_model]):
    reply = client.messages.create(
        model=model, max_tokens=20, messages=[{"role": "user", "content": "Reply with the word OK."}]
    )
    print(f"{model} -> {reply.content[0].text.strip()!r} (in={reply.usage.input_tokens}, out={reply.usage.output_tokens})")

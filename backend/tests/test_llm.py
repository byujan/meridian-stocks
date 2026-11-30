from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from app.llm import LLMError, ParleyLLM, ToolSpec, Trace


class Answer(BaseModel):
    value: int


def tool_use(name, input, id="t1"):
    return NS(type="tool_use", id=id, name=name, input=input)


def response(*blocks, inp=100, out=20):
    return NS(content=list(blocks), usage=NS(input_tokens=inp, output_tokens=out), stop_reason="tool_use")


class FakeClient:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


def test_structured_returns_validated_model_and_traces_cost():
    client = FakeClient([response(tool_use("submit", {"value": 7}), inp=1_000_000, out=0)])
    trace = Trace()
    out = ParleyLLM(client=client).structured(
        step="s", model="claude-haiku-4-5", system="sys", user="u", schema=Answer, trace=trace
    )
    assert out == Answer(value=7)
    req = client.requests[0]
    assert req["tool_choice"] == {"type": "tool", "name": "submit"}
    assert req["tools"][0]["input_schema"]["properties"]["value"]["type"] == "integer"
    assert trace.totals()["cost_usd"] == pytest.approx(1.0) and trace.totals()["llm_calls"] == 1


def test_structured_retries_once_with_validation_error():
    client = FakeClient([response(tool_use("submit", {"value": "x"})), response(tool_use("submit", {"value": 3}))])
    out = ParleyLLM(client=client).structured(step="s", model="m", system="", user="u", schema=Answer, trace=Trace())
    assert out.value == 3
    retry_msg = client.requests[1]["messages"][-1]["content"][0]
    assert retry_msg["type"] == "tool_result" and retry_msg["is_error"] is True


def test_structured_gives_up_after_second_failure():
    client = FakeClient([response(tool_use("submit", {})), response(tool_use("submit", {}))])
    with pytest.raises(LLMError):
        ParleyLLM(client=client).structured(step="s", model="m", system="", user="u", schema=Answer, trace=Trace())


def test_agent_loop_enforces_tool_budget():
    calls = []
    lookup = ToolSpec("lookup", "look something up", {"type": "object", "properties": {"q": {"type": "string"}}},
                      lambda args: calls.append(args) or "result text")
    client = FakeClient([
        response(tool_use("lookup", {"q": "a"}, id="a1")),
        response(tool_use("lookup", {"q": "b"}, id="a2")),       # over budget: not executed
        response(tool_use("submit_memo", {"value": 5}, id="a3")),
    ])
    seen, trace = [], Trace()
    out = ParleyLLM(client=client).agent_loop(
        step="lead", model="m", system="", user="u", tools=[lookup], final_schema=Answer,
        max_tool_calls=1, trace=trace, on_tool_call=lambda n, a: seen.append(n),
    )
    assert out.value == 5
    assert calls == [{"q": "a"}] and seen == ["lookup"]
    assert client.requests[0]["tool_choice"] == {"type": "any"}
    assert client.requests[1]["tool_choice"] == {"type": "tool", "name": "submit_memo"}
    assert [t["name"] for t in client.requests[1]["tools"]] == ["lookup", "submit_memo"]
    budget_msg = client.requests[2]["messages"][-1]["content"][0]["content"]
    assert "budget" in budget_msg.lower()
    assert trace.totals()["tool_calls"] == 1


def test_agent_loop_coerces_none_tool_output_to_string():
    nothing = ToolSpec("nothing", "returns None", {"type": "object", "properties": {}}, lambda a: None)
    client = FakeClient([response(tool_use("nothing", {}, id="n1")), response(tool_use("submit_memo", {"value": 2}))])
    out = ParleyLLM(client=client).agent_loop(step="lead", model="m", system="", user="u", tools=[nothing],
                                               final_schema=Answer, max_tool_calls=3, trace=Trace())
    assert out.value == 2
    assert client.requests[1]["messages"][-1]["content"][0]["content"] == "None"


def test_agent_loop_reports_tool_errors_to_model():
    boom = ToolSpec("boom", "fails", {"type": "object", "properties": {}}, lambda a: 1 / 0)
    client = FakeClient([response(tool_use("boom", {}, id="b1")), response(tool_use("submit_memo", {"value": 1}))])
    ParleyLLM(client=client).agent_loop(step="lead", model="m", system="", user="u", tools=[boom],
                                         final_schema=Answer, max_tool_calls=3, trace=Trace())
    assert "Tool error: ZeroDivisionError" in client.requests[1]["messages"][-1]["content"][0]["content"]


def test_missing_key_raises(monkeypatch):
    monkeypatch.setenv("PARLEY_API_KEY", "")
    from app.config import get_settings
    get_settings.cache_clear()
    with pytest.raises(LLMError):
        ParleyLLM()

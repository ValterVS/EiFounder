import asyncio
import json

import httpx
import pytest
from openai import AsyncOpenAI

from eifounder.founder.engine import (
    TOOL_NAME,
    Completion,
    Delta,
    OpenAIProvider,
    responses_request,
)


@pytest.mark.parametrize("case", ["valid", "invalid", "refused", "incomplete", "failed"])
def test_official_responses_sse_contract_offline(case):
    def wire(event, **body):
        return f"event: {event}\ndata: {json.dumps(dict(type=event, **body))}\n\n"

    async def check():
        candidate = {
            "topic": "hypothesis",
            "nature": "unvalidated",
            "title": "Demanda",
            "content": "O público pode pagar por entrega",
            "target_id": None,
            "decision_id": None,
            "evidence_ids": [],
        }
        output = [
            {
                "type": "function_call",
                "name": TOOL_NAME,
                "status": "completed",
                "arguments": json.dumps({"proposals": [candidate]}) if case != "invalid" else "{",
                "id": "fc_offline",
                "call_id": "call_offline",
            }
        ]
        if case == "refused":
            output.append(
                {
                    "type": "message",
                    "id": "msg_offline",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "refusal", "refusal": "Unavailable"}],
                }
            )
        status = case if case in {"incomplete", "failed"} else "completed"

        def http_handler(request):
            assert request.method == "POST" and request.url.path == "/v1/responses"
            data = json.loads(request.content)
            assert data["store"] is False and data["stream"] is True
            assert data["max_output_tokens"] == 500
            assert data["service_tier"] == "default"
            assert data["model"] == "gpt-6.1-terra"
            assert data["tools"][0]["strict"] is True
            assert data["parallel_tool_calls"] is False
            stream = wire("response.output_text.delta", delta="Primeiro ")
            stream += wire("response.output_text.delta", delta="segundo")
            stream += wire(
                "response." + status,
                response={
                    "id": "resp_offline",
                    "status": status,
                    "output": output,
                    "usage": {
                        "input_tokens": 42,
                        "output_tokens": 11,
                        "total_tokens": 53,
                        "input_tokens_details": {"cached_tokens": 3},
                        "output_tokens_details": {"reasoning_tokens": 2},
                    },
                },
            )
            return httpx.Response(
                200, content=stream.encode(), headers={"Content-Type": "text/event-stream"}
            )

        request = responses_request("gpt-6.1-terra", {"business": {"journey": "idea"}}, 500)
        async with AsyncOpenAI(
            api_key="offline-only",
            max_retries=0,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(http_handler)),
        ) as client:
            result = [item async for item in OpenAIProvider(client).events(request)]
        assert result[:2] == [Delta("Primeiro "), Delta("segundo")]
        terminal = result[2]
        assert isinstance(terminal, Completion)
        assert terminal.failed == (case in {"refused", "incomplete", "failed"})
        assert terminal.usage.input_tokens == 42 and terminal.usage.output_tokens == 11
        assert terminal.usage.cached_tokens == 3
        assert terminal.usage.provider_id == "resp_offline"
        assert len(terminal.candidates) == int(case == "valid")

    asyncio.run(check())

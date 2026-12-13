"""Claude via the official Anthropic SDK."""

import json
from typing import Any

import anthropic

from app.ai.types import (
    Effort,
    ModelError,
    ServerToolSpec,
    StepResult,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
)

# Models that accept the server-side refusal fallback.
_FALLBACK_MODELS = {
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _usage(raw: Any) -> Usage:
    server = getattr(raw, "server_tool_use", None)
    return Usage(
        input_tokens=raw.input_tokens or 0,
        output_tokens=raw.output_tokens or 0,
        cache_read_tokens=getattr(raw, "cache_read_input_tokens", 0) or 0,
        web_searches=(getattr(server, "web_search_requests", 0) or 0) if server else 0,
    )


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str):
        self.client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=3)

    def user_message(self, text: str) -> dict[str, Any]:
        return {"role": "user", "content": [{"type": "text", "text": text}]}

    def tool_results_message(self, results: list[ToolResult]) -> dict[str, Any]:
        return {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": r.call.id,
                    "content": r.content,
                    "is_error": r.is_error,
                }
                for r in results
            ],
        }

    def _extra(self, model: str) -> dict[str, Any]:
        if model in _FALLBACK_MODELS:
            return {"betas": [_FALLBACK_BETA], "fallbacks": "default"}
        return {}

    async def step(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec],
        server_tools: list[ServerToolSpec],
        effort: Effort,
        max_tokens: int = 16000,
    ) -> StepResult:
        tool_defs: list[dict[str, Any]] = [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
        ]
        for st in server_tools:
            kind = "web_search_20260318" if st.kind == "web_search" else "web_fetch_20260318"
            tool_defs.append({"type": kind, "name": st.kind, "max_uses": st.max_uses})
        try:
            response = await self.client.beta.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,  # type: ignore[arg-type]
                tools=tool_defs,  # type: ignore[arg-type]
                output_config={"effort": effort},
                **self._extra(model),
            )
        except anthropic.APIStatusError as exc:
            raise ModelError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("Could not reach the Anthropic API") from exc

        blocks = [b.model_dump(mode="json", exclude_none=True) for b in response.content]
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        citations: list[dict[str, str]] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
                for c in getattr(block, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if url:
                        citations.append({"url": url, "title": getattr(c, "title", "") or url})
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input or {})))

        stop_map = {
            "end_turn": "end",
            "tool_use": "tool_use",
            "pause_turn": "pause",
            "max_tokens": "max_tokens",
            "refusal": "refusal",
            "stop_sequence": "end",
        }
        stop = stop_map.get(response.stop_reason or "end_turn", "end")
        return StepResult(
            assistant_message={"role": "assistant", "content": blocks},
            text="".join(text_parts).strip(),
            tool_calls=calls,
            usage=_usage(response.usage),
            stop=stop,  # type: ignore[arg-type]
            served_model=response.model,
            citations=citations,
        )

    async def generate_json(
        self, *, model: str, system: str, prompt: str, schema: dict[str, Any], effort: Effort
    ) -> tuple[dict[str, Any], Usage, str]:
        try:
            response = await self.client.beta.messages.create(
                model=model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                **self._extra(model),
            )
        except anthropic.APIStatusError as exc:
            raise ModelError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelError("Could not reach the Anthropic API") from exc
        if response.stop_reason == "refusal":
            raise ModelError("The model declined this request")
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            return json.loads(text), _usage(response.usage), response.model
        except json.JSONDecodeError as exc:
            raise ModelError("The model returned invalid JSON") from exc

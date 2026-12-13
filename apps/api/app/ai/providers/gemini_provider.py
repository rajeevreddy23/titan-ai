"""Gemini via its REST generateContent endpoint."""

import json
import uuid
from typing import Any

import httpx

from app.ai.schema import gemini_schema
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

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def user_message(self, text: str) -> dict[str, Any]:
        return {"role": "user", "parts": [{"text": text}]}

    def tool_results_message(self, results: list[ToolResult]) -> dict[str, Any]:
        return {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": r.call.name,
                        "response": {"error" if r.is_error else "content": r.content},
                    }
                }
                for r in results
            ],
        }

    async def _call(self, model: str, body: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=180) as client:
            resp = await client.post(
                f"{BASE}/{model}:generateContent", json=body, headers={"x-goog-api-key": self.api_key}
            )
        if resp.status_code >= 400:
            raise ModelError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")
        data: dict[str, Any] = resp.json()
        return data

    @staticmethod
    def _usage(data: dict[str, Any]) -> Usage:
        meta = data.get("usageMetadata", {})
        return Usage(
            input_tokens=meta.get("promptTokenCount", 0),
            output_tokens=meta.get("candidatesTokenCount", 0) + meta.get("thoughtsTokenCount", 0),
            cache_read_tokens=meta.get("cachedContentTokenCount", 0),
        )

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
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": messages,
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        declarations = [
            {"name": t.name, "description": t.description, "parameters": gemini_schema(t.input_schema)}
            for t in tools
        ]
        tool_list: list[dict[str, Any]] = []
        if declarations:
            tool_list.append({"functionDeclarations": declarations})
        if any(s.kind == "web_search" for s in server_tools):
            tool_list.append({"googleSearch": {}})
        if tool_list:
            body["tools"] = tool_list
        data = await self._call(model, body)
        candidates = data.get("candidates") or []
        if not candidates:
            reason = data.get("promptFeedback", {}).get("blockReason", "no candidates")
            raise ModelError(f"Gemini returned no answer ({reason})")
        content = candidates[0].get("content", {"role": "model", "parts": []})
        content.setdefault("role", "model")
        text = "".join(p.get("text", "") for p in content.get("parts", []) if not p.get("thought"))
        calls = [
            ToolCall(
                id=str(uuid.uuid4()), name=p["functionCall"]["name"], input=p["functionCall"].get("args", {})
            )
            for p in content.get("parts", [])
            if "functionCall" in p
        ]
        finish = candidates[0].get("finishReason", "STOP")
        stop = "tool_use" if calls else ("max_tokens" if finish == "MAX_TOKENS" else "end")
        if finish in {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"}:
            stop = "refusal"
        citations = [
            {"url": c["web"]["uri"], "title": c["web"].get("title", c["web"]["uri"])}
            for c in candidates[0].get("groundingMetadata", {}).get("groundingChunks", [])
            if "web" in c
        ]
        return StepResult(
            assistant_message=content,
            text=text.strip(),
            tool_calls=calls,
            usage=self._usage(data),
            stop=stop,  # type: ignore[arg-type]
            served_model=model,
            citations=citations,
        )

    async def generate_json(
        self, *, model: str, system: str, prompt: str, schema: dict[str, Any], effort: Effort
    ) -> tuple[dict[str, Any], Usage, str]:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": gemini_schema(schema),
            },
        }
        data = await self._call(model, body)
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text), self._usage(data), model
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise ModelError("Gemini returned invalid JSON") from exc

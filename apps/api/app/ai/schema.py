"""Turn Pydantic schemas into the strict JSON Schema form that structured outputs need."""

from typing import Any

from pydantic import BaseModel


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("title", None)
            node.pop("default", None)
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(schema)
    return schema


def gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Gemini function declarations accept an OpenAPI subset: drop unsupported keys and inline refs."""
    defs = schema.get("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return clean(defs[node["$ref"].split("/")[-1]])
            return {
                k: clean(v)
                for k, v in node.items()
                if k not in {"additionalProperties", "$defs", "title", "default", "maxLength", "minLength"}
            }
        if isinstance(node, list):
            return [clean(i) for i in node]
        return node

    result = clean(schema)
    assert isinstance(result, dict)
    return result

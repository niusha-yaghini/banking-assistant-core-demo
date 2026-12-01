"""Provider JSON schemas with inline branches for Ollama's grammar."""


def inline_schema(schema: dict) -> dict:
    definitions = schema.get("$defs", {})

    def visit(value):
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            return visit(definitions[value["$ref"].removeprefix("#/$defs/")])
        return {
            ("anyOf" if key == "oneOf" else key): visit(item)
            for key, item in value.items() if key not in {"$defs", "discriminator"}
        }

    return visit(schema)

from .contracts import TASK_SLOT_MODELS, ToolDefinition, ToolName
from .planner_schema import inline_schema


def define_tool(name: ToolName, description: str) -> ToolDefinition:
    schema = inline_schema(TASK_SLOT_MODELS[name].model_json_schema())
    schema.pop("title", None)
    for property_schema in schema["properties"].values():
        property_schema.pop("title", None)
        variants = property_schema.get("anyOf")
        if variants == [{"type": "string"}, {"type": "null"}]:
            property_schema["type"] = ["string", "null"]
            del property_schema["anyOf"]
    return ToolDefinition(name=name, description=description, parameters=schema)


TOOLS_CATALOG = (
    define_tool("balance", "Select a balance inquiry. References are verbatim user mentions, such as کارتم."),
    define_tool("installment_payment", "Select loan installment payment. Copy any mentioned loan, installment and source."),
    define_tool("money_transfer", "Select a transfer. Copy the amount expression and any mentioned source or recipient."),
)

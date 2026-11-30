from .contracts import TOOL_ARGUMENT_MODELS, ToolDefinition, ToolName


def define_tool(name: ToolName, description: str) -> ToolDefinition:
    schema = TOOL_ARGUMENT_MODELS[name].model_json_schema()
    schema.pop("title", None)
    for property_schema in schema["properties"].values():
        property_schema.pop("title", None)
        variants = property_schema.get("anyOf")
        if variants == [{"type": "string"}, {"type": "null"}]:
            property_schema["type"] = ["string", "null"]
            del property_schema["anyOf"]
    return ToolDefinition(name=name, description=description, parameters=schema)


TOOLS_CATALOG = (
    define_tool("balance", "Retrieve the user's account or card balance."),
    define_tool("installment_payment", "Handle a user's request to pay a loan installment."),
    define_tool("money_transfer", "Handle a user's request to transfer money."),
)

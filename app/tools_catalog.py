from .contracts import ToolDefinition


TOOLS_CATALOG = (
    ToolDefinition(name="balance", description="Retrieve account balance"),
    ToolDefinition(name="installment_payment", description="Pay a loan installment"),
    ToolDefinition(name="money_transfer", description="Transfer money between accounts or cards"),
)

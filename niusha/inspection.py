"""Build the developer-only projection without exposing resource references."""
import re

IDENTIFIER = re.compile(r"\d(?:[\s\u200c\u2010-\u2015-]*\d){11,}")
CREDENTIAL = re.compile(r"(?i)\bBearer[ \t]+([A-Za-z0-9_.~+/=-]+)")


def masked_text(text: str) -> str:
    def keep_suffix(match):
        digit_positions = [i for i, char in enumerate(match[0]) if char.isdecimal()]
        hidden = set(digit_positions[:-4])
        return "".join("\u2022" if i in hidden else char for i, char in enumerate(match[0]))
    def hide_credential(match):
        start = match.start(1) - match.start()
        return match[0][:start] + "\u2022" * len(match[1])

    return IDENTIFIER.sub(keep_suffix, CREDENTIAL.sub(hide_credential, text))


def entity_details(analysis, source_text):
    normalized = masked_text(analysis.normalized_text)
    return [
        {**entity.model_dump(), "original_value": source_text[slice(*entity.original_span)],
         "normalized_value": normalized[slice(*entity.normalized_span)],
         "extraction_source": "NEURAL", "validation_status": None}
        for entity in analysis.entities
    ]


def task_details(task, source_text):
    result = task.result
    resolution = None
    if result and result.resolved_resource:
        resource = result.resolved_resource
        resolution = {"status": "RESOLVED", "source": "BANKING_MCP",
                      "ownership_validation": "VALIDATED", "kind": resource.kind,
                      "display": masked_text(resource.display),
                      "used_dialogue_selection": task.used_selection}
    elif result and result.status == "CLARIFY":
        resolution = {"status": "UNRESOLVED", "source": "BANKING_MCP",
                      "ownership_validation": None,
                      "options": [masked_text(option.display) for option in result.options]}
    elif result and result.status == "UNAUTHORIZED_RESOURCE":
        resolution = {"status": "REJECTED", "source": "BANKING_MCP",
                      "ownership_validation": "REJECTED"}
    return {"candidate": task.candidate.model_dump(exclude={"resource_hint"}),
            "source_text": source_text[slice(*task.candidate.source_span)],
            "status": task.status, "version": task.version,
            "mcp_ms": task.elapsed_ms, "resolution": resolution,
            "result": result.model_dump(exclude={"options", "resolved_resource", "cards"}) if result else None}

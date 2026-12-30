from enum import StrEnum


class FoundationStatus(StrEnum):
    DISABLED = "disabled"
    INVALID_CONFIGURATION = "invalid_configuration"
    NOT_STARTED = "not_started"
    FOUNDATION_READY = "foundation_ready"
    STORAGE_UNAVAILABLE = "storage_unavailable"

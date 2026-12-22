"""Storage failures with stable public classifications."""

class StorageUnavailable(RuntimeError):
    pass

class NotFound(LookupError):
    pass

class VersionConflict(RuntimeError):
    pass

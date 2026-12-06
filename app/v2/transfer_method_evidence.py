"""Canonical transfer rail labels and evidence status."""

from .contracts import TransferMethod


METHOD_LABELS: dict[TransferMethod, str] = {
    "CARD_TO_CARD": "کارت به کارت",
    "PAYA": "پایا",
    "SATNA": "ساتنا",
    "INTERNAL_TRANSFER": "انتقال داخلی",
}
METHOD_REAFFIRMATION_REQUIRED = "METHOD_REAFFIRMATION_REQUIRED"

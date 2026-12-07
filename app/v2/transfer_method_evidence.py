"""Canonical transfer rail labels and evidence status."""

from .contracts import TransferMethod


METHOD_LABELS: dict[TransferMethod, str] = {
    "CARD_TO_CARD": "کارت به کارت",
    "PAYA": "پایا",
    "SATNA": "ساتنا",
    "INTERNAL_TRANSFER": "انتقال داخلی",
}
# These are explicit names of rails in this mock product, not destination phrases.
METHOD_EVIDENCE_LABELS = {
    method: (label,) for method, label in METHOD_LABELS.items()
}
METHOD_EVIDENCE_LABELS["CARD_TO_CARD"] += ("کارت‌به‌کارت",)
METHOD_EVIDENCE_LABELS["INTERNAL_TRANSFER"] += ("حساب به حساب", "حساب‌به‌حساب")
METHOD_REAFFIRMATION_REQUIRED = "METHOD_REAFFIRMATION_REQUIRED"

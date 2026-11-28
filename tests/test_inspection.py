"""Privacy and span integrity for developer diagnostics."""
from niusha.inspection import masked_text


def test_masking_preserves_offsets_and_does_not_echo_credentials():
    identifier = "۶۰۳۷-۹۹۷۵ ۴۳۲۱ ۱۲۳۴"
    credential = "Bearer 1234567890123456"
    raw = f"{identifier} {credential}"
    masked = masked_text(raw)
    assert len(masked) == len(raw)
    assert identifier not in masked and "۱۲۳۴" in masked
    assert "1234567890123456" not in masked and "3456" not in masked

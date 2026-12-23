"""Decide whether an answer contains the expected values. No LLM judge."""

import re
from datetime import date
from decimal import Decimal

_NUMBER = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\s*(?:ล้าน|million))?", re.IGNORECASE
)
_THAI_MONTHS = """มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน
    กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม""".split()  # noqa: SIM905


def _has_number(text: str, expected: float) -> bool:
    """Within 1, or "32.15 million" rounded to at least two decimals."""
    for whole, fraction, million in _NUMBER.findall(text):
        value = float(whole.replace(",", "") + fraction)
        tolerance = 1.0
        if million:
            value *= 1_000_000
            if len(fraction) > 2:  # includes the dot
                tolerance = 0.5 * 10 ** (6 - len(fraction) + 1)
        if abs(value - expected) <= tolerance:
            return True
    return False


def _has_month(text: str, month: str) -> bool:
    """`month` is "YYYY-MM"; the answer may spell it in English or Thai."""
    year, number = int(month[:4]), int(month[5:])
    thai = _THAI_MONTHS[number - 1]
    forms = [month, f"{date(year, number, 1):%B} {year}"]
    forms += [f"{thai} {y}" for y in (year, year + 543)]
    forms += [f"{thai} ปี {y}" for y in (year, year + 543)]
    return any(form.lower() in text.lower() for form in forms)


def missing(answer: str, rows: list[list]) -> list[str]:
    """The expected cells that the answer does not contain."""
    # shortcut: does not check which number belongs to which name; use structured
    # answers if the model starts swapping them.
    found = []
    for cell in (cell for row in rows for cell in row):
        if isinstance(cell, int | float | Decimal):
            ok = _has_number(answer, float(cell))
        elif re.fullmatch(r"\d{4}-\d{2}", str(cell)):
            ok = _has_month(answer, str(cell))
        else:
            ok = str(cell).lower() in answer.lower()
        if not ok:
            found.append(str(cell))
    return found

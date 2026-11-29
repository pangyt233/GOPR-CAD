"""Mechanical requirement checks and fixed case parameters."""

ROWS = {
    "S360": {"G02": "square"},
    "S363": {"G02": "fillet"},
    "S364": {"G02": "counter"},
    "S368": {"G02": "fixings"},
    "S371": {"G02": "gland"},
    "S374": {"G02": "blind"},
    "S377": {"G02": "flat"},
    "S385": {"G02": "fillet", "G03": "flat"},
    "S387": {"G02": "blind", "G03": "gland", "G04": "fixings"},
    "S389": {"G02": "counter", "G03": "flat"},
    "S392": {"G02": "square", "G03": "gland"},
}

"""Mechanical requirement checks and fixed case parameters."""

ROWS = {
    "R107": ("hex_bar", {"G02": "drill", "G03": "parallel", "G04": "bevel"}),
    "R118": ("round_bar", {"G02": "blind", "G03": "orthogonal", "G04": "groove"}),
    "S351": ("hex_bar", {"G02": "parallel", "G03": "bevel"}),
    "S355": ("hex_bar", {"G02": "blind", "G03": "drill"}),
    "S356": ("round_bar", {"G02": "parallel", "G03": "groove"}),
    "S366": ("round_bar", {"G02": "drill", "G03": "flats", "G04": "groove"}),
    "S373": ("round_bar", {"G02": "through", "G03": "bevel", "G04": "flats"}),
    "S376": ("hex_bar", {"G02": "blind", "G03": "drill", "G04": "parallel"}),
    "S382": ("round_bar", {"G02": "blind", "G03": "drill", "G04": "parallel"}),
    "S386": (
        "round_bar",
        {"G02": "through", "G03": "bevel", "G04": "flats", "G05": "groove"},
    ),
    "S390": (
        "round_bar",
        {"G02": "blind", "G03": "drill", "G04": "bevel", "G05": "flats"},
    ),
    "S393": (
        "round_bar",
        {"G02": "blind", "G03": "drill", "G04": "flats", "G05": "groove"},
    ),
}

"""Mechanical requirement checks and fixed case parameters."""

PRISMS = {
    "S10": (6, 30, 12),
    "S45": (6, 34, 14),
    "S48": (6, 32, 12),
    "D13": (8, 50, 22),
    "D17": (6, 36, 10),
    "D20": (6, 54, 20),
    "R06": (6, 48, 20),
    "T06": (8, 34, 15),
}
BORES = {"S10": 14, "S45": 12, "D13": 26, "D20": 10, "R06": 24, "T06": 16}
IDS = tuple(PRISMS)

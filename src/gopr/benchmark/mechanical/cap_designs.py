"""Mechanical requirement checks and fixed case parameters."""

CAPS = {
    "S34": (18, 7),
    "S37": (13, 5),
    "S39": (20, 8),
    "D15": (18, 6),
    "R19": (13, 6),
    "R20": (18, 6),
    "T21": (16, 6),
    "T36": (15, 6),
}
STOCK = {
    "S34": (32, 6),
    "S37": (24, 18),
    "D15": (30, 30),
    "R19": (28, 12),
    "R20": (34, 6),
    "T36": (36, 5),
}
IDS = tuple(CAPS)
CONNECTED_BY_VALIDITY = {"S34": "C03", "S37": "C04", "R19": "C04", "T21": "C04"}

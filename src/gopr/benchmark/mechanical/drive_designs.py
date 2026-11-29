"""Mechanical requirement checks and fixed case parameters."""

SPLINES = {
    "S42": (28, 50, 22, 8, 3, 18, 0),
    "S46": (32, 60, 26, 10, 3, 20, 4),
    "D06": (36, 58, 29, 6, 4, 24, 0),
    "R24": (30, 54, 24, 6, 4, 18, 0),
    "T27": (34, 66, 28, 8, 3.5, 22, 0),
}
INTERNAL = {"R22": (52, 34, 28, 34, 8, 3, 14), "T08": (58, 36, 32, 38, 10, 3.5, 16)}
IDS = (*SPLINES, *INTERNAL, "S43", "S47")

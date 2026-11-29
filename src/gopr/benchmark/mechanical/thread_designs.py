"""Mechanical requirement checks and fixed case parameters."""

HEADS = {
    "R21": ("round", 32, 36),
    "R23": ("hex", 36, 8),
    "T17": ("hex", 32, 9),
    "T23": ("hex", 36, 14),
}
THREADS = {
    "R21": (20, 24, 2, 16),
    "R23": (24, 22, 2, 14),
    "T14": (18, 42, 2.5, 15),
    "T17": (20, 38, 2, 18),
    "T23": (20, 20, 2, 12),
    "T33": (24, 48, 3, 18),
}
RELIEFS = {"R21": (3, 17), "T33": (3, 20)}
IDS = tuple(THREADS)

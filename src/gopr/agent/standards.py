"""Explicit public tables; no corpus lookup or engineering-size completion."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


TABLE_PATH = Path(__file__).with_name("public") / "iso261_coarse.json"


def coarse_pitch(nominal):
    """Return a default atom only for an explicitly identified nominal diameter.

    The caller must establish its nominal role. In particular an internal
    cylindrical wall diameter is not a nominal major diameter.
    """
    if not isinstance(nominal, dict) or type(nominal.get("value")) not in (int, float):
        return None
    if nominal.get("unit") not in (None, "mm"):
        return None
    data = json.loads(TABLE_PATH.read_text())
    value = nominal["value"]
    # Exact nominal identity: do not round a nearby arbitrary diameter to a row.
    matches = [key for key in data["pitch_by_nominal_diameter"] if float(key) == value]
    if len(matches) != 1:
        return None
    key = matches[0]
    return {
        "value": data["pitch_by_nominal_diameter"][key],
        "unit": "mm",
        "source": "default",
        "origin": "gopr/agent/public/iso261_coarse.json#pitch_by_nominal_diameter/"
        + key,
        "table_sha256": sha256(TABLE_PATH.read_bytes()).hexdigest(),
        "nominal_source": deepcopy(nominal),
    }

"""Lossless JSON forms; raw model text is never changed."""

from copy import deepcopy
import json
from gopr.oplib.errors import LibraryError


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def loads(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result and not same(result[key], value):
                raise ValueError(
                    "conflicting duplicate JSON key: "
                    + key
                    + "; preserve both choices in distinct list entries, never overwrite"
                )
            result[key] = value
        return result

    value = json.loads(text, object_pairs_hook=pairs)
    json.dumps(value, allow_nan=False)
    return value


def container(value, types, path):
    if isinstance(value, str):
        try:
            decoded = loads(value)
        except ValueError as e:
            raise LibraryError(path, "valid JSON container; " + str(e), value) from None
        if isinstance(decoded, types):
            return decoded
    return value


def form_payload(stage, payload):
    p = container(deepcopy(payload), (dict,), stage)
    if not isinstance(p, dict):
        raise LibraryError(stage, "write JSON object", payload)
    expected = {
        "DESIGN": {"features": (list,)},
        "RECALL_COARSE": {"choices": (dict,), "unsupported": (list,)},
        "RECALL_FINE": {"nodes": (list,), "unsupported": (list,)},
        "RELATION": {"edges": (list,), "nodes": (dict,)},
        "PARAM": {"values": (dict,), "override_defaults": (dict,)},
    }[stage]
    for key, types in expected.items():
        if key in p:
            p[key] = container(p[key], types, stage + "." + key)
    if stage == "DESIGN" and isinstance(p.get("features"), list):
        for f in p["features"]:
            if isinstance(f, dict) and "ledger" in f:
                f["ledger"] = container(f["ledger"], (list,), "DESIGN.ledger")
                if isinstance(f["ledger"], list):
                    for a in f["ledger"]:
                        if (
                            isinstance(a, dict)
                            and a.get("kind") == "count"
                            and isinstance(a.get("unit"), str)
                            and a["unit"].casefold() in ("none", "null")
                        ):
                            a["unit"] = None
    return p

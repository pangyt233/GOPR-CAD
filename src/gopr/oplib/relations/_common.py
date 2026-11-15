"""Public relation schema validation, shared by deterministic rules."""

from functools import lru_cache
from pathlib import Path
from ..spec import RelationSpec, load_data


@lru_cache(None)
def spec(name):
    path = Path(__file__).parent / name / "spec.yaml"
    return RelationSpec.parse(load_data(path), str(path))


def parameters(name, raw):
    return spec(name).normalize(raw, name + ".params")

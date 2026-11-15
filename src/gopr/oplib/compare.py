"""Independent solid comparison. Does not certify thread dimensions."""

from .errors import LibraryError


def _volume(shape):
    # CadQuery's default integration can exceed the library's 1e-6 volume
    # acceptance threshold on trimmed curved faces. Tighten the measurement,
    # not the acceptance criterion, including symmetric-difference solids.
    return shape.Volume(1e-9)


def _area(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    properties = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape.wrapped, properties, 1e-9)
    return properties.Mass()


def _measure(shape):
    bb = shape.BoundingBox()
    return {
        "volume": _volume(shape),
        "area": _area(shape),
        "bbox": [bb.xmin, bb.ymin, bb.zmin, bb.xmax, bb.ymax, bb.zmax],
        "valid": shape.isValid(),
        "solids": len(shape.Solids()),
    }


def compare(actual, reference):
    try:
        a, b = _measure(actual), _measure(reference)
        if b["volume"] <= 0 or b["area"] <= 0:
            raise LibraryError(
                "compare.reference", "positive-volume reference solid", b
            )
        difference = _volume(actual.cut(reference)) + _volume(reference.cut(actual))
        errors = {
            "symmetric_difference_volume": difference,
            "volume_relative": abs(a["volume"] - b["volume"]) / b["volume"],
            "area_relative": abs(a["area"] - b["area"]) / b["area"],
            "bbox_max_abs": max(abs(x - y) for x, y in zip(a["bbox"], b["bbox"])),
        }
        passed = (
            a["valid"]
            and b["valid"]
            and a["solids"] == b["solids"] == 1
            and difference <= 1e-5 * b["volume"]
            and errors["volume_relative"] <= 1e-6
            and errors["area_relative"] <= 1e-5
            and errors["bbox_max_abs"] <= 1e-3
        )
        return {
            "actual": a,
            "reference": b,
            "errors": errors,
            "passed": passed,
            "thread_measurement": "NOT EVALUATED",
        }
    except LibraryError:
        raise
    except Exception as exc:
        raise LibraryError(
            "compare", "completed B-rep comparison", type(exc).__name__
        ) from None

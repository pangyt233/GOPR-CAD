"""Select actual edges from surviving feature/instance/port face history.

No analytic face search or ancestral-face fallback: consumed physical ports are
not valid targets. Named edge sets expand public boundary/between definitions.
"""

from dataclasses import dataclass
from ...errors import LibraryError
from ...graph import Reference
from ...spec import keys


@dataclass(frozen=True)
class Selection:
    edge: object
    reference_face: object | None = None


def _same(a, b):
    return a.wrapped.IsSame(b.wrapped)


def _unique(shapes):
    out = []
    for shape in shapes:
        if not any(_same(shape, other) for other in out):
            out.append(shape)
    return out


def available(tracked):
    return sorted(
        {
            f"{s.feature}[{s.instance}].{s.port}"
            for record in tracked.faces
            for s in record.sources
            if s.port is not None
        }
    )


def faces(tracked, text, path="edges.face"):
    ref = Reference.parse(text, path)
    found = [
        record.face
        for record in tracked.faces
        if any(
            s.feature == ref.node
            and s.port == ref.port
            and (ref.instance is None or s.instance == ref.instance)
            for s in record.sources
        )
    ]
    if not found:
        raise LibraryError(
            path,
            "surviving physical face port in current part",
            text,
            available(tracked),
        )
    return _unique(found)


def boundary(group):
    """Boundary of the selected surface union, excluding seams and internal edges.

    TopExp preserves edge occurrences, unlike Shape.Edges() which deduplicates:
    a periodic seam occurs twice and is not a physical boundary.
    """
    import cadquery as cq
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.BRep import BRep_Tool

    counts = []
    for face in group:
        explorer = TopExp_Explorer(face.wrapped, TopAbs_EDGE)
        while explorer.More():
            edge = cq.Shape.cast(explorer.Current())
            explorer.Next()
            if BRep_Tool.Degenerated_s(edge.wrapped):
                continue
            found = next((entry for entry in counts if _same(edge, entry[0])), None)
            if found is None:
                counts.append([edge, 1])
            else:
                found[1] += 1
    return [edge for edge, count in counts if count == 1]


def between(left, right, path="edges.between"):
    if any(_same(a, b) for a in left for b in right):
        raise LibraryError(
            path,
            "distinct current face regions with a shared boundary",
            "coincident face origins",
            ["boundary of one region", "two distinct face ports"],
        )
    a, b = boundary(left), boundary(right)
    return [edge for edge in a if any(_same(edge, other) for other in b)]


def _template(value, ref):
    if isinstance(value, str) and value.startswith("self."):
        index = "" if ref.instance is None else f"[{ref.instance}]"
        return f"{ref.node}{index}." + value[5:]
    if isinstance(value, list):
        return [_template(v, ref) for v in value]
    if isinstance(value, dict):
        return {k: _template(v, ref) for k, v in value.items()}
    return value


def select(tracked, selectors, *, named=None, require_reference=False, path="edges"):
    """Resolve selectors; named(ref) returns the spec's public edge definitions.

    reference_face is resolved independently for each edge. A port split into
    fragments is acceptable only when exactly one fragment adjoins that edge.
    The caller decides whether the operation needs a measurement face.
    """
    if not isinstance(selectors, (list, tuple)) or not selectors:
        raise LibraryError(
            path,
            "one or more boundary/between/named selectors",
            selectors,
            ["boundary", "between", "named"],
        )
    result = []
    for i, raw in enumerate(selectors):
        field = f"{path}[{i}]"
        raw = {"named": raw} if isinstance(raw, str) else raw
        keys(raw, ("boundary", "between", "named", "reference_face"), (), field)
        modes = set(raw) & {"boundary", "between", "named"}
        if len(modes) != 1:
            raise LibraryError(
                field,
                "exactly one edge selector",
                raw,
                ["boundary", "between", "named"],
            )
        mode = next(iter(modes))
        if mode == "named":
            ref = Reference.parse(raw["named"], field + ".named")
            if named is None:
                raise LibraryError(
                    field + ".named",
                    "declared public edge-set definition",
                    raw["named"],
                )
            definition = named(ref)
            if not isinstance(definition, (list, tuple)) or not definition:
                raise LibraryError(
                    field + ".named",
                    "nonempty boundary/between definition",
                    raw["named"],
                )
            expanded = []
            for item in definition:
                if (
                    not isinstance(item, dict)
                    or set(item) - {"boundary", "between"}
                    or len(item) != 1
                ):
                    raise LibraryError(
                        field + ".named",
                        "boundary/between-only public definition",
                        item,
                    )
                item = _template(item, ref)
                if "reference_face" in raw:
                    item["reference_face"] = raw["reference_face"]
                expanded.append(item)
            chosen = select(
                tracked,
                expanded,
                require_reference=require_reference,
                path=field + ".expanded",
            )
        else:
            if mode == "boundary":
                edges = boundary(faces(tracked, raw["boundary"], field + ".boundary"))
            else:
                pair = raw["between"]
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise LibraryError(
                        field + ".between",
                        "two physical face references",
                        pair,
                        available(tracked),
                    )
                edges = between(
                    faces(tracked, pair[0], field + ".between[0]"),
                    faces(tracked, pair[1], field + ".between[1]"),
                    field + ".between",
                )
            if not edges:
                raise LibraryError(
                    field, "nonempty physical edge set", raw, available(tracked)
                )
            reference = (
                faces(tracked, raw["reference_face"], field + ".reference_face")
                if "reference_face" in raw
                else []
            )
            if require_reference and not reference:
                raise LibraryError(
                    field + ".reference_face",
                    "explicit measurement face",
                    None,
                    available(tracked),
                )
            chosen = []
            for edge in edges:
                adjacent = [
                    face
                    for face in reference
                    if any(_same(edge, e) for e in face.Edges())
                ]
                if reference and len(adjacent) != 1:
                    raise LibraryError(
                        field + ".reference_face",
                        "one current adjacent measurement face per edge",
                        {
                            "reference": raw["reference_face"],
                            "adjacent_matches": len(adjacent),
                        },
                        available(tracked),
                    )
                chosen.append(Selection(edge, adjacent[0] if adjacent else None))
        for item in chosen:
            prior = next((old for old in result if _same(old.edge, item.edge)), None)
            if prior is None:
                result.append(item)
            elif (prior.reference_face is None) != (item.reference_face is None) or (
                prior.reference_face is not None
                and not _same(prior.reference_face, item.reference_face)
            ):
                raise LibraryError(
                    field + ".reference_face",
                    "one consistent measurement reference for duplicate edge",
                    raw,
                )
    return tuple(result)


def from_selectors(selectors, context, *, require_reference=False, path="edges"):
    """Resolve public selectors with actual port admission and named expansion."""
    from ...graph import references
    from .._common import parameters, spec

    raw = parameters("edges", {"selectors": selectors})["selectors"]
    expanded = []
    for i, item in enumerate(raw):
        item = {"named": item} if isinstance(item, str) else item
        if "named" not in item:
            expanded.append(item)
            continue
        ref = Reference.parse(item["named"], f"{path}[{i}].named")
        if ref.node not in context.states:
            raise LibraryError(
                path,
                "already resolved feature for named edges",
                ref.node,
                context.states,
            )
        state = context.states[ref.node]
        if ref.instance is not None and ref.instance >= len(state.instances):
            raise LibraryError(
                path,
                "existing instance for named edges",
                ref.instance,
                range(len(state.instances)),
            )
        definition = context.library.ops[state.op].port(ref.port, path)
        if definition["role"] != "edges":
            raise LibraryError(path, "public named edge-set port", ref.port, ["edges"])
        for selector in definition["selectors"]:
            if (
                not isinstance(selector, dict)
                or len(selector) != 1
                or set(selector) - {"boundary", "between"}
            ):
                raise LibraryError(
                    path, "boundary/between-only public edge definition", selector
                )
            selector = _template(selector, ref)
            if "reference_face" in item:
                selector["reference_face"] = item["reference_face"]
            expanded.append(selector)
    normalized = parameters("edges", {"selectors": expanded})
    schema = spec("edges").params["selectors"]
    for field, ref, types, roles in references(normalized["selectors"], schema, path):
        index = "" if ref.instance is None else f"[{ref.instance}]"
        context.bind(
            f"{ref.node}{index}.{ref.port}", types=types, roles=roles, path=field
        )
    try:
        return select(
            context.current,
            normalized["selectors"],
            require_reference=require_reference,
            path=path,
        )
    except LibraryError:
        raise
    except Exception as error:
        raise LibraryError(
            path, "resolved current physical edge targets", type(error).__name__
        ) from None


def for_feature(feature, context):
    """Resolve parsed Graph edge targets; execution remains caller-owned."""
    path = "features." + feature.id + ".relations.edges"
    targets = [r["edges"] for r in feature.relations if "edges" in r]
    if context.library.ops[feature.op].effect != "modify" or len(targets) != 1:
        raise LibraryError(path, "one edges target on a modifier", feature.op)
    return from_selectors(
        targets[0]["selectors"],
        context,
        require_reference=feature.op == "chamfer" and feature.params["angle"] != 45,
        path=path,
    )

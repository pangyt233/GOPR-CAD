"""General engineering vocabulary, separate from spec-generated capabilities.

No task routing, dimension tables, private checks, or inferred model decisions.
"""

USAGE = {
    "block": "USE: plates, rectangular pads and lugs; additive blank or attachment on a planar face.",
    "chamfer": "USE: bevels and edge breaks; select existing boundary edges and their measurement face.",
    "cone": "USE: tapered round bodies and conical transitions; additive blank or attachment on an end face.",
    "cylinder": "USE: round blanks, bosses and shaft segments; supplies material, whereas a bore or bearing seat removes it with hole.",
    "fillet": "USE: edge rounding on existing material; select boundary edges, rather than inventing a fillet placement relation.",
    "flat": "USE: wrench flats cut into a shaft side; repeated flats need an explicit pattern.",
    "groove": "USE: ring grooves, circlip grooves and V-belt grooves; cylindrical-side rings use on_surface, face annuli use on_face. A radial face channel is slot instead.",
    "hole": "USE: bores, bearing seats and counterbores are cuts, not added cylinders; radial/cross/pin holes use on_surface on the cylindrical wall. A tapped bore needs hole plus thread on its bore wall.",
    "pocket": "USE: closed recesses and hex sockets; subtract from a planar entry face using the selected polygonal or rectangular profile.",
    "prism": "USE: polygonal blanks, hex heads and nut bodies; additive material, with separate cuts for a socket or bore.",
    "rib": "USE: triangular stiffening webs between support planes; select their common supporting edge with on_edge.",
    "rod": "USE: bent round bars along connected straight and circular-arc segments; place the entry on a planar face.",
    "slot": "USE: keyways/keyseats and straight channels; bore keyways use on_surface on the bore wall, shaft keyseats use the shaft side. Radial face channels use on_face plus pattern_polar.",
    "sphere": "USE: spherical bosses, caps and ball bodies; additive blank or planar attachment.",
    "spline": "USE: straight-sided shaft splines or mating bore splines; cuts an already sized cylindrical host, rather than adding a shaft extension.",
    "step": "USE: open ledges and rectangular edge notches between support planes; on_edge selects the supporting edge.",
    "thread": "USE: threaded shafts and tapped bores; cuts a correctly sized host cylinder or hole wall using on_surface. The host supplies diameter; thread adds no stud material.",
}


def usage(name, cards):
    if name in USAGE:
        return USAGE[name]
    entry = cards.metadata["ops"][name]
    return "USE: " + entry["meaning"] + " " + entry["boundary"]


def numeric_meaning(name, cards, use_lines=None):
    """Capability text is copied from the registered spec, never hand-authored."""
    spec = cards.library.ops[name]
    parts = [name + " | " + (use_lines or {}).get(name, usage(name, cards))]
    if spec.derived:
        parts.append("host/extent-derived (not inputs): " + ",".join(spec.derived))
    if spec.constraints:
        parts.append("native constraints: " + "; ".join(spec.constraints))
    return " | ".join(parts)

"""Numeric provenance verification and unit normalization (mm / degree).

Atoms use ``source`` = stated/derived/default/chosen. Stated atoms require a
verbatim quote; default atoms require an ``origin`` (a public spec/rule name);
chosen atoms require a one-sentence ``reason``. Lengths normalize to mm and
angles to degree. A unitless value in a stated atom is interpreted in canonical
units when its quote contains a unit, otherwise as a dimensionless number.

``facts`` is a caller-owned flat registry keyed by ``feature.dimension``. It
must contain DESIGN-verified stated atoms or trusted public defaults/derived
rules. Pass ``prompt`` to reverify those quotes during resolution. Direct
stated literals always require prompt; no other prompt numbers are searched.
Verification proves lexical support, not that a quoted noun has the right
engineering meaning. Callers own that semantic binding and the vocabulary.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import math
import re
import unicodedata


SOURCES = ("stated", "derived", "default", "chosen")
OPERATIONS = ("add", "subtract", "multiply", "divide")
_UNITS = {
    "mm": ("mm", Decimal(1)),
    "millimeter": ("mm", Decimal(1)),
    "millimeters": ("mm", Decimal(1)),
    "millimetre": ("mm", Decimal(1)),
    "millimetres": ("mm", Decimal(1)),
    "毫米": ("mm", Decimal(1)),
    "cm": ("mm", Decimal(10)),
    "centimeter": ("mm", Decimal(10)),
    "centimeters": ("mm", Decimal(10)),
    "centimetre": ("mm", Decimal(10)),
    "centimetres": ("mm", Decimal(10)),
    "厘米": ("mm", Decimal(10)),
    "公分": ("mm", Decimal(10)),
    "m": ("mm", Decimal(1000)),
    "meter": ("mm", Decimal(1000)),
    "meters": ("mm", Decimal(1000)),
    "metre": ("mm", Decimal(1000)),
    "metres": ("mm", Decimal(1000)),
    "米": ("mm", Decimal(1000)),
    "公尺": ("mm", Decimal(1000)),
    "degree": ("degree", Decimal(1)),
    "degrees": ("degree", Decimal(1)),
    "deg": ("degree", Decimal(1)),
    "°": ("degree", Decimal(1)),
    "度": ("degree", Decimal(1)),
}
_UNIT_RE = re.compile(
    r"\s*("
    + "|".join(re.escape(x) for x in sorted(_UNITS, key=len, reverse=True))
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_EN_NUMBERS = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve".split(),
        range(1, 13),
    )
)
_ZH_NUMBERS = dict(zip("一 二 三 四 五 六 七 八 九 十 十一 十二".split(), range(1, 13)))
_ZH_NUMBERS["两"] = 2
_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
    r"|(?<![A-Za-z0-9_.])(?:"
    + "|".join(_EN_NUMBERS)
    + r")(?![A-Za-z0-9_]|\.[A-Za-z0-9_.])"
    r"|[零〇一二两三四五六七八九十百千万亿]+",
    re.IGNORECASE,
)
_COMMON_UNIT_SEPARATOR = re.compile(r"\s*(?:[x×*]|by)\s*", re.IGNORECASE)
_DIMENSION_X = re.compile(r"(?<=[0-9])[xX](?=\s*[+-]?[0-9])")
_ANGLE_PROFILE = re.compile(
    r"(?<![A-Za-z0-9_.])L\s*(?P<first>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
    r"\s*[xX×*]\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
    r"\s*[xX×*]\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
)


class ProvenanceError(ValueError):
    """Actionable public error, compatible with the library's data() shape."""

    def __init__(self, path, expected, actual=None, options=()):
        self.path, self.expected = str(path), str(expected)
        self.actual, self.options = actual, tuple(options)
        try:
            actual_text = repr(actual)
        except (ValueError, OverflowError, RecursionError):
            self.actual = {
                "summary": "value exceeds diagnostic representation limits",
                "type": type(actual).__name__,
            }
            actual_text = repr(self.actual)
        super().__init__(
            f"{self.path}: expected {self.expected}; got {actual_text}; "
            f"options: {', '.join(map(str, self.options)) or self.expected}"
        )

    def data(self):
        return {
            "path": self.path,
            "expected": self.expected,
            "actual": deepcopy(self.actual),
            "options": list(self.options),
        }


def _error(path, expected, actual=None, options=()):
    raise ProvenanceError(path, expected, actual, options)


def _object(value, path):
    if not isinstance(value, Mapping):
        _error(path, "a JSON object", value)
    return value


def _keys(atom, allowed, path):
    extra = set(atom) - set(allowed)
    if extra:
        key = sorted(extra, key=str)[0]
        _error(f"{path}.{key}", "a supported field", atom[key], sorted(allowed))


def _number(value, path):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _error(path, "a finite JSON number (not bool)", value)
    if isinstance(value, float) and not math.isfinite(value):
        _error(path, "a finite JSON number", value)
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        _error(path, "a finite JSON number", value)
    if not result.is_finite() or result.copy_abs() > Decimal("1e100"):
        _error(path, "a finite number with magnitude <= 1e100", value)
    return result


def _json_number(value, path):
    summary = (
        {
            "numerator_bits": value.numerator.bit_length(),
            "denominator_bits": value.denominator.bit_length(),
        }
        if isinstance(value, Fraction)
        else str(value)
    )
    if isinstance(value, Fraction):
        if abs(value) > 10**100:
            _error(path, "a finite result with magnitude <= 1e100", summary)
        result = value.numerator if value.denominator == 1 else float(value)
    elif not value.is_finite() or value.copy_abs() > Decimal("1e100"):
        _error(path, "a finite result with magnitude <= 1e100", str(value))
    else:
        result = int(value) if value == value.to_integral_value() else float(value)
    if result == 0 and value != 0:
        _error(path, "a nonzero result representable as a JSON number", summary)
    return result


def _scale(value, factor):
    """Exact power-of-ten unit conversion, independent of Decimal context."""
    parts = value.as_tuple()
    return Decimal((parts.sign, parts.digits, parts.exponent + factor.adjusted()))


def _unit(unit, path):
    if unit is None:
        return None, Decimal(1)
    if not isinstance(unit, str) or unit.casefold() not in _UNITS:
        _error(
            path,
            "a supported length/angle unit or no unit",
            unit,
            ("mm", "cm", "m", "degree", "毫米", "厘米", "米", "度"),
        )
    return _UNITS[unit.casefold()]


def _quote_span(quote, prompt, offset, path):
    if not isinstance(prompt, str):
        _error(path, "the original prompt string", prompt)
    if not isinstance(quote, str) or not quote.strip():
        _error(f"{path}.quote", "a nonempty verbatim prompt excerpt", quote)
    if offset is not None:
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            _error(f"{path}.quote_start", "a nonnegative character offset", offset)
        if prompt[offset : offset + len(quote)] != quote:
            _error(
                f"{path}.quote_start",
                "the start of this exact quote in the prompt",
                offset,
            )
        return offset
    first = prompt.find(quote)
    if first < 0:
        _error(
            f"{path}.quote",
            "an exact substring of the original prompt; do not substitute another quote",
            quote,
        )
    if prompt.find(quote, first + 1) >= 0:
        _error(
            f"{path}.quote",
            "a unique longer excerpt or explicit quote_start; repeated quotes are ambiguous",
            quote,
        )
    return first


def _quantity_base(text):
    return unicodedata.normalize("NFKC", text).replace("−", "-")


def _quantities(quote):
    # Normalization is ONLY for parsing; the evidence string and offset stay exact.
    text = _DIMENSION_X.sub(" × ", _quantity_base(quote))
    # ISO metric designations are explicit millimetre quantities, not free
    # identifiers. Preserve the original evidence while parsing M6 / M6x0.75.
    metric = []
    for designation in re.finditer(
        r"(?<![A-Za-z0-9_])M\s*(?P<diam>[0-9]+(?:\.[0-9]+)?)"
        r"(?:\s*×\s*(?P<pitch>[0-9]+(?:\.[0-9]+)?))?(?![A-Za-z0-9_.])",
        text,
    ):
        for key in ("diam", "pitch"):
            if designation.group(key) is not None:
                metric.append(
                    [
                        Decimal(designation.group(key)),
                        "mm",
                        Decimal(1),
                        designation.start(key),
                        designation.end(key),
                    ]
                )
    # Independent engineering length annotations, never suffixes of part IDs.
    # R/SR give a radius and C a chamfer length; neither supplies a derived
    # diameter or angle. Evidence strings/quote_start remain byte-for-byte input.
    for annotation in re.finditer(
        r"(?<![A-Za-z0-9_.])(?:SR|R|C)\s*(?P<size>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", text
    ):
        value = Decimal(annotation.group("size"))
        if value.copy_abs() > Decimal("1e100"):
            continue
        unit_match = _UNIT_RE.match(text, annotation.end())
        unit, factor = (
            ("mm", Decimal(1))
            if unit_match is None
            else _UNITS[unit_match.group(1).casefold()]
        )
        if unit != "mm":
            continue
        end = unit_match.end() if unit_match else annotation.end()
        if re.match(r"[A-Za-z0-9_]|\.[A-Za-z0-9_.]", text[end:]):
            continue  # Identifier suffix/partial decimal, but a sentence dot is valid.
        if unit_match and re.match(r"\s*(?:[0-9^/·]|\*\s*[A-Za-z])", text[end:]):
            continue
        metric.append([value, unit, factor, annotation.start("size"), end])
    found = []
    for match in _TOKEN_RE.finditer(text):
        if re.search(r"(?:\^|\*\*)\s*[+-]?$", text[: match.start()]):
            continue  # A unit exponent is not an independent stated quantity.
        if re.search(r"[0-9][,/]$", text[: match.start()]) or re.match(
            r"[,/][0-9]", text[match.end() :]
        ):
            continue  # Do not accept fragments of 1,000 / 1,5 / 1/2.
        token = match.group().casefold()
        if token in _EN_NUMBERS:
            value = Decimal(_EN_NUMBERS[token])
        elif token in _ZH_NUMBERS:
            value = Decimal(_ZH_NUMBERS[token])
        else:
            try:
                value = Decimal(token)
            except InvalidOperation:
                continue  # Unsupported Chinese numeral, never match a sub-part.
        if not value.is_finite() or value.copy_abs() > Decimal("1e100"):
            continue
        if (
            match.end() < len(text)
            and text[match.end()] in "零〇一二两三四五六七八九十百千万亿"
        ):
            continue  # Do not treat 2万 as the number 2.
        unit_match = _UNIT_RE.match(text, match.end())
        # The M of a complete metric designation is not a metre suffix on
        # the preceding count. Keep the established compound-unit guards.
        if (
            unit_match
            and unit_match.group(1).casefold() == "m"
            and any(
                q[3] >= unit_match.end() and not text[unit_match.end() : q[3]].strip()
                for q in metric
            )
        ):
            unit_match = None
        if unit_match:
            unit, factor = _UNITS[unit_match.group(1).casefold()]
            end = unit_match.end()
            if re.match(r"\s*(?:[0-9^/·]|\*\s*[A-Za-z])", text[end:]):
                continue  # Compound units such as mm², mm^2 or m/s are unsupported.
        else:
            # Do not interpret a numeric prefix of an identifier as a quantity.
            tail = text[match.end() :]
            if re.match(r"[A-Za-z0-9_.]", tail):
                continue
            unit, factor, end = None, Decimal(1), match.end()
        found.append([value, unit, factor, match.start(), end])
    # Replace overlapping raw tokens, so a metric pitch is not also unitless.
    found = [q for q in found if q[3] not in {m[3] for m in metric}] + metric
    found.sort(key=lambda q: q[3])
    # A trailing length unit applies to a literal dimension chain. Angular
    # suffixes belong to their own operand: a bevel 0.5 x 45° is not 0.5°.
    for index in range(len(found) - 2, -1, -1):
        current, following = found[index], found[index + 1]
        if (
            current[1] is None
            and following[1] == "mm"
            and _COMMON_UNIT_SEPARATOR.fullmatch(text[current[4] : following[3]])
        ):
            current[1:3] = following[1:3]
    return found


def _original_quote_tokens(quote, prompt, offset, quantities):
    """Only veto cropped tokens; never import quantities/units into the quote."""
    left = re.search(r"[\w.+-]*$", prompt[:offset]).group()
    right = re.match(r"[\w.+-]*", prompt[offset + len(quote) :]).group()
    framed = left + quote + right
    contexts = {(q[0], q[3]) for q in _quantities(framed)}
    quoted_base, framed_base = _quantity_base(quote), _quantity_base(framed)
    quoted_x = [m.start() for m in _DIMENSION_X.finditer(quoted_base)]
    framed_x = [m.start() for m in _DIMENSION_X.finditer(framed_base)]
    admitted = set()
    for number, _, _, start, _ in quantities:
        # Undo only the local x -> " × " expansion, then locate the same
        # original numeric start in the normalized, context-framed text.
        local = start - 2 * sum(
            pos + 2 * index + 3 <= start for index, pos in enumerate(quoted_x)
        )
        original = len(_quantity_base(left + quoted_base[:local]))
        contextual = original + 2 * sum(pos < original for pos in framed_x)
        if (number, contextual) in contexts:
            admitted.add((number, start))
    return admitted


def _profile_quote_quantities(quote, prompt, offset, quantities):
    """A literal first leg of L<a>×<b>×<t>, never a standard-table size.

    The complete original chain identifies the engineering token. The entire
    first numeric token must still occur inside the submitted verbatim quote.
    Adjacent source text cannot supply a missing digit or a unit. Ordinary
    identifiers (partL42, L42 alone, IPE100) do not match this grammar.
    """
    original, excerpt = _quantity_base(prompt), _quantity_base(quote)
    begin = len(_quantity_base(prompt[:offset]))
    if original[begin : begin + len(excerpt)] != excerpt:
        return [], set()
    transformed = _DIMENSION_X.sub(" × ", excerpt)
    expansions = [m.start() for m in _DIMENSION_X.finditer(excerpt)]
    added, admitted = [], set()
    for profile in _ANGLE_PROFILE.finditer(original):
        # A suffix or unsupported compound unit makes this a label/unsupported
        # quantity rather than an independent engineering length annotation.
        unit = _UNIT_RE.match(original, profile.end())
        if unit and _UNITS[unit.group(1).casefold()][0] != "mm":
            continue
        if unit and not (begin <= unit.start() and unit.end() <= begin + len(excerpt)):
            continue  # Do not erase a written shared unit by quoting only L<a>.
        end = unit.end() if unit else profile.end()
        if re.match(r"[A-Za-z0-9_]|\.[A-Za-z0-9_.]", original[end:]):
            continue
        if unit and re.match(r"\s*(?:[0-9^/·]|\*\s*[A-Za-z])", original[end:]):
            continue
        start, stop = profile.start("first") - begin, profile.end("first") - begin
        if start < 0 or stop > len(excerpt):
            continue
        value = Decimal(profile.group("first"))
        if value.copy_abs() > Decimal("1e100"):
            continue
        start += 2 * sum(position < start for position in expansions)
        stop += 2 * sum(position < stop for position in expansions)
        quoted_unit, factor = None, Decimal(1)
        # A written trailing unit may propagate only within this quote, using
        # the same dimension-chain rule as ordinary scalar quantities.
        for following in quantities:
            if (
                following[1] == "mm"
                and following[3] >= stop
                and _COMMON_UNIT_SEPARATOR.fullmatch(transformed[stop : following[3]])
            ):
                quoted_unit, factor = following[1:3]
                break
        added.append([value, quoted_unit, factor, start, stop])
        admitted.add((value, start))
    return added, admitted


def verify_stated(atom, prompt, path="value"):
    """Verify only the supplied excerpt, normalize mm/degree, preserve its identity.

    Arabic numerals, English one..twelve and Chinese 一..十二 (including 两)
    are supported. Repeated excerpts require an explicit zero-based quote_start.
    No unit is guessed from another sentence; an explicit requested unit needs
    a compatible unit attached to the quoted quantity (or its x/× chain).
    """
    return _verify_stated(atom, prompt, path)


def _verify_stated(atom, prompt, path, quantities=None):
    atom = _object(atom, path)
    _keys(atom, ("value", "source", "quote", "quote_start", "unit"), path)
    if atom.get("source", "stated") != "stated":
        _error(f"{path}.source", "stated", atom.get("source"), ("stated",))
    value = _number(atom.get("value"), f"{path}.value")
    target_unit, target_factor = _unit(atom.get("unit"), f"{path}.unit")
    canonical = _scale(value, target_factor)
    quote = atom.get("quote")
    offset = _quote_span(quote, prompt, atom.get("quote_start"), path)
    # A verbatim substring may still crop an identifier or number: quoting
    # "10" from "partR10" must not manufacture independent numeric evidence.
    # Adjacent word fragments are used only to veto cropped tokens, never to
    # supply a value/unit missing from the submitted quote. Parsing the frame
    # preserves valid independent R/C/SR/M annotations and dimension chains.
    profile_tokens = set()
    if quantities is None:
        quantities = _quantities(quote)
        profile_quantities, profile_tokens = _profile_quote_quantities(
            quote, prompt, offset, quantities
        )
        existing = {q[3] for q in quantities}
        quantities += [q for q in profile_quantities if q[3] not in existing]
    contextual_tokens = (
        _original_quote_tokens(quote, prompt, offset, quantities) | profile_tokens
    )
    matches = set()
    cropped = False
    for quoted, unit, factor, start, _ in quantities:
        if target_unit is not None and unit != target_unit:
            continue
        if _scale(quoted, factor) == canonical:
            if (quoted, start) in contextual_tokens:
                matches.add(unit)
            else:
                cropped = True
    if not matches:
        if cropped:
            _error(
                f"{path}.quote",
                "original quantity token boundaries, not a cropped identifier or number",
                quote,
                (
                    "Quote a complete independent number/annotation from the original requirement.",
                ),
            )
        hints = ()
        if target_unit is not None and any(
            unit is None and quoted == value
            for quoted, unit, _, _, _ in _quantities(quote)
        ):
            hints = (
                "If this quantity has no written unit, omit unit; the selected field supplies its canonical unit later.",
                "If a unit is written in the requirement, include it in the verbatim quote; do not erase it.",
            )
        _error(
            f"{path}.value",
            "this value and its unit in the supplied quote after unit conversion; fix DESIGN evidence",
            atom.get("value"),
            hints,
        )
    if len(matches) != 1:
        _error(
            f"{path}.unit",
            "an explicit unit or a narrower quote; multiple quantity kinds match",
            atom.get("unit"),
        )
    result = {
        "value": _json_number(canonical, f"{path}.value"),
        "source": "stated",
        "quote": quote,
        "quote_start": offset,
    }
    unit = next(iter(matches))
    if unit is not None:
        result["unit"] = unit
    return result


def _unparsed_numeric_text(text):
    """Keep unsupported numeric notation opaque, never mine its fragments."""
    normalized = _DIMENSION_X.sub(" × ", _quantity_base(text))
    quantities = _quantities(text)
    unparsed = set()
    for match in _TOKEN_RE.finditer(normalized):
        if any(
            start <= match.start() and match.end() <= end
            for _, _, _, start, end in quantities
        ):
            continue
        left = re.search(r"\S*$", normalized[: match.start()]).group()
        right = re.match(r"\S*", normalized[match.end() :]).group()
        surface = (left + match.group() + right).strip("()[]{};:!?.,\"'")
        if surface:
            unparsed.add(surface)
    return unparsed


def verify_constraint_text(item, prompt, path="constraint"):
    """Check quantities in deferred text against its own verbatim evidence.

    This is lexical evidence, not a proof of the relationship's meaning. It
    never evaluates an expression or changes the text, quote or model values.
    """
    quote = item.get("quote")
    offset = _quote_span(quote, prompt, item.get("quote_start"), path)
    # Fractions, digit groups and unsupported compound notation are deliberately
    # not scalar quantities. They must not thereby become an evidence bypass.
    # Preserve an opaque original surface instead of evaluating or coercing it.
    left = re.search(r"\S*$", prompt[:offset]).group()
    right = re.match(r"\S*", prompt[offset + len(quote) :]).group()
    normalize = lambda text: _DIMENSION_X.sub(" × ", _quantity_base(text))
    frame = normalize(left + quote + right)
    begin, end = len(normalize(left)), len(normalize(left + quote))
    for surface in _unparsed_numeric_text(item["text"]):
        supported = any(
            begin <= m.start()
            and m.end() <= end
            and not re.search(r"[\w./+*\-]$|[0-9],$", frame[: m.start()])
            and not re.match(r"[\w./+*\-]|,[0-9]", frame[m.end() :])
            for m in re.finditer(re.escape(surface), frame)
        )
        if not supported:
            _error(
                path + ".text",
                "unsupported numeric notation preserved verbatim in the same original quote, not new numeric fragments",
                item["text"],
                (
                    "Keep the original relative requirement as quoted text; calculate or select a value only in PARAM.",
                ),
            )
    quantities = _quantities(quote)
    profile, profile_tokens = _profile_quote_quantities(
        quote, prompt, offset, quantities
    )
    existing = {q[3] for q in quantities}
    quantities += [q for q in profile if q[3] not in existing]
    admitted = (
        _original_quote_tokens(quote, prompt, offset, quantities) | profile_tokens
    )
    for number, unit, factor, _, _ in _quantities(item["text"]):
        matches = {
            quoted_unit
            for value, quoted_unit, scale, start, _ in quantities
            if (unit is None or unit == quoted_unit)
            and _scale(number, factor) == _scale(value, scale)
            and (value, start) in admitted
        }
        # A literal unitless count wins over an equal metric designation;
        # absent such a count, preserve the existing unique-unit evidence rule.
        if unit is None and None in matches:
            matches = {None}
        if len(matches) != 1:
            _error(
                path + ".text",
                "every quantity in deferred text supported by the same original quote and compatible units",
                item["text"],
                (
                    "Preserve the original relationship; do not insert a calculated or selected number in DESIGN text.",
                    "Include the original quantity and written unit in your verbatim quote; disambiguate repeated excerpts.",
                ),
            )
    return offset


def verify_range(atom, prompt, path="range"):
    """Two original endpoints, not a chosen midpoint or an inferred size.

    Only this interval API shares a written unit across a literal range
    separator. Scalar verification, raw quotation and offsets are unchanged.
    """
    atom = _object(atom, path)
    _keys(atom, ("min", "max", "source", "quote", "quote_start", "unit"), path)
    quote = atom.get("quote")
    _quote_span(quote, prompt, atom.get("quote_start"), path)
    quantities = _quantities(quote)
    text = _DIMENSION_X.sub(" × ", _quantity_base(quote))
    separator = re.compile(r"\s*(?:to|through|[-–—~～]|至|到)\s*", re.IGNORECASE)
    for left, right in zip(quantities, quantities[1:]):
        if separator.fullmatch(text[left[4] : right[3]]):
            if left[1] is None and right[1] is not None:
                left[1:3] = right[1:3]
            elif right[1] is None and left[1] is not None:
                right[1:3] = left[1:3]
    common = {k: v for k, v in atom.items() if k not in ("min", "max")}
    endpoints = {
        key: _verify_stated(
            {**common, "value": atom.get(key)}, prompt, path + "." + key, quantities
        )
        for key in ("min", "max")
    }
    low, high = endpoints["min"], endpoints["max"]
    if low.get("unit") != high.get("unit"):
        _error(
            path + ".unit", "matching endpoint quantity kinds/units", atom.get("unit")
        )
    if _number(low["value"], path + ".min") > _number(high["value"], path + ".max"):
        _error(
            path,
            "min <= max after unit conversion",
            dict(min=low["value"], max=high["value"]),
        )
    result = {k: v for k, v in low.items() if k != "value"}
    result.update(min=low["value"], max=high["value"])
    return result


def verify_bounds(atom, prompt, path="bounds"):
    """Literal two-ended interval or one explicitly inclusive original bound.

    An absent side stays absent: no infinity/null/zero or selected endpoint is
    inserted. Scalars and two-ended intervals retain their existing verifier.
    The one-sided API additionally requires the matching original quantifier
    next to the verified quantity, not merely somewhere else in the quote.
    """
    atom = _object(atom, path)
    _keys(atom, ("min", "max", "source", "quote", "quote_start", "unit"), path)
    sides = [key for key in ("min", "max") if key in atom]
    if len(sides) == 2:
        return verify_range(atom, prompt, path)
    if len(sides) != 1:
        _error(path, "at least one literal min or max endpoint", atom)
    side = sides[0]
    common = {key: value for key, value in atom.items() if key != side}
    checked = verify_stated({**common, "value": atom[side]}, prompt, path + "." + side)
    quote = checked["quote"]
    text = _DIMENSION_X.sub(" × ", _quantity_base(quote))
    quantities = _quantities(quote)
    profile, tokens = _profile_quote_quantities(
        quote, prompt, checked["quote_start"], quantities
    )
    quantities += profile
    admitted = (
        _original_quote_tokens(quote, prompt, checked["quote_start"], quantities)
        | tokens
    )
    before = {
        "min": r"(?:\bat\s+least|\b(?:no|not)\s+less\s+than|\bminimum|>=|≥|至少|不小于|大于等于)",
        "max": r"(?:\bat\s+most|\b(?:no|not)\s+more\s+than|\bmaximum|\bup\s+to|<=|≤|至多|不大于|小于等于)",
    }
    after = {"min": r"(?:or\s+more|minimum|min)", "max": r"(?:or\s+less|maximum|max)"}
    matches = []
    for value, unit, factor, start, end in quantities:
        if (
            (value, start) not in admitted
            or unit != checked.get("unit")
            or _scale(value, factor) != _number(checked["value"], path + "." + side)
        ):
            continue
        left = re.search(
            before[side] + r"\s*(?:Ø|ø|⌀|SR|R|C|M)?\s*$", text[:start], re.IGNORECASE
        )
        right = re.match(
            r"\s+" + after[side] + r"(?![A-Za-z0-9_])", text[end:], re.IGNORECASE
        )
        opposite = "max" if side == "min" else "min"
        conflicting = re.search(
            before[opposite] + r"\s*(?:Ø|ø|⌀|SR|R|C|M)?\s*$",
            text[:start],
            re.IGNORECASE,
        ) or re.match(
            r"\s+" + after[opposite] + r"(?![A-Za-z0-9_])", text[end:], re.IGNORECASE
        )
        # Explicit negation is not the stated inclusive inequality. Unhandled
        # wording remains a quoted deferred constraint, never a guessed bound.
        if left and re.search(
            r"(?:\b(?:not|no)\s*(?:be\s*)?|[<>=!≤≥≠]\s*)$",
            text[: left.start()],
            re.IGNORECASE,
        ):
            left = None
        if right and re.search(
            r"(?:\b(?:not|no)\s*(?:be\s*)?|[<>=!≤≥≠]\s*|\b(?:less|more|greater)\s+than\s*)$",
            text[:start],
            re.IGNORECASE,
        ):
            right = None
        if (left or right) and not conflicting:
            matches.append((start, end))
    if len(set(matches)) != 1:
        _error(
            path + "." + side,
            "one explicit inclusive original "
            + ("lower" if side == "min" else "upper")
            + " bound beside this quantity; otherwise preserve quoted text in constraints",
            atom[side],
        )
    result = {key: value for key, value in checked.items() if key != "value"}
    result[side] = checked["value"]
    return result


def _reason(reason, path):
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or "\n" in reason
        or "\r" in reason
    ):
        _error(path, "one nonempty sentence explaining this choice", reason)
    # Structural check only; it does not certify the engineering justification.
    sentences = [
        part.strip()
        for part in re.split(r"[.!?]+(?:\s+|$)|[。！？]+", reason)
        if part.strip()
    ]
    if len(sentences) != 1 or not any(c.isalnum() for c in reason):
        _error(path, "one sentence explaining this choice", reason)
    return reason.strip()


def _literal(atom, path, prompt, trusted):
    source = atom.get("source")
    if source not in SOURCES or source == "derived":
        _error(
            f"{path}.source",
            "stated, default, or chosen for a literal; derived requires expr",
            source,
            SOURCES,
        )
    if source == "stated":
        if prompt is not None:
            return verify_stated(atom, prompt, path)
        if not trusted:
            _error(
                path,
                "prompt for an inline stated literal, or ref to a verified DESIGN fact",
                atom,
            )
        _keys(atom, ("value", "source", "unit", "quote", "quote_start"), path)
        if not isinstance(atom.get("quote"), str) or not atom["quote"].strip():
            _error(f"{path}.quote", "a verified DESIGN quote", atom.get("quote"))
    elif source == "default":
        _keys(atom, ("value", "source", "unit", "origin"), path)
        if not isinstance(atom.get("origin"), str) or not atom["origin"].strip():
            _error(
                f"{path}.origin",
                "a public spec or rule identifier for the default",
                atom.get("origin"),
            )
    else:
        _keys(atom, ("value", "source", "unit", "reason"), path)
        _reason(atom.get("reason"), f"{path}.reason")
    value = _number(atom.get("value"), f"{path}.value")
    unit, factor = _unit(atom.get("unit"), f"{path}.unit")
    result = deepcopy(dict(atom))
    result["value"] = _json_number(_scale(value, factor), f"{path}.value")
    if unit is None:
        result.pop("unit", None)
    else:
        result["unit"] = unit
    return result


def _result_unit(op, operands, path):
    units = [item.get("unit") for item in operands]
    if op in ("add", "subtract"):
        if len(set(units)) != 1:
            _error(path, "matching units for addition/subtraction", units)
        return units[0]
    if op == "multiply":
        dimensional = [unit for unit in units if unit is not None]
        if len(dimensional) > 1:
            _error(
                path,
                "at most one dimensional factor; compound units are unsupported",
                units,
            )
        return dimensional[0] if dimensional else None
    if units[1] is None:
        return units[0]
    if units[0] == units[1]:
        return None
    _error(path, "division by a dimensionless value or matching units", units)


def resolve_value(atom, facts, path="value", *, prompt=None):
    """Resolve an explicit ref/expression/literal and return its full source tree.

    Examples: {ref: 'plate.width'}; {expr: {op: 'subtract', args: [...]}}.
    Expression arguments are refs, expressions, or source-bearing literals;
    bare numbers are rejected. add/multiply accept >=2 operands and fold in
    supplied order; subtract/divide take exactly 2. No eval or inferred refs.
    Facts are a trusted, caller-validated registry, never a source lookup by value.
    Computed value/inputs may be cached in facts; values are checked by recomputing.
    """
    _object(facts, "facts")
    if not all(isinstance(key, str) for key in facts):
        _error("facts", "a registry with string feature.dimension keys", list(facts))

    def walk(node, here, stack=(), depth=0, trusted=False):
        if depth > 64:
            _error(here, "an expression/reference depth <=64", depth)
        node = _object(node, here)
        if "ref" in node:
            _keys(node, ("ref",), here)
            ref = node["ref"]
            if (
                not isinstance(ref, str)
                or ref.count(".") != 1
                or any(not x or any(c.isspace() for c in x) for x in ref.split("."))
            ):
                _error(f"{here}.ref", "an explicit feature.dimension reference", ref)
            if ref not in facts:
                _error(
                    f"{here}.ref", "a known DESIGN/reference key", ref, sorted(facts)
                )
            if isinstance(facts[ref], Mapping) and set(facts[ref]) & {"min", "max"}:
                _error(
                    f"{here}.ref",
                    "an interval constraint is not a scalar; choose a reasoned value in PARAM",
                    ref,
                )
            if isinstance(facts[ref], Mapping) and "text" in facts[ref]:
                _error(
                    f"{here}.ref",
                    "a quoted text constraint is not a scalar; make explicit PARAM/RELATION decisions",
                    ref,
                )
            if ref in stack:
                _error(
                    f"{here}.ref",
                    "an acyclic reference; correct the derived rule",
                    list(stack + (ref,)),
                )
            resolved = walk(
                facts[ref], f"facts[{ref!r}]", stack + (ref,), depth + 1, True
            )
            result = {
                "value": resolved["value"],
                "source": resolved["source"],
                "ref": ref,
                "provenance": resolved,
            }
            if "unit" in resolved:
                result["unit"] = resolved["unit"]
            return result
        if "expr" not in node:
            return _literal(node, here, prompt, trusted)
        allowed = (
            ("expr", "source", "value", "unit", "inputs")
            if trusted
            else ("expr", "source")
        )
        _keys(node, allowed, here)
        if node.get("source", "derived") != "derived":
            _error(
                f"{here}.source",
                "derived for an expression",
                node.get("source"),
                ("derived",),
            )
        expr = _object(node["expr"], f"{here}.expr")
        _keys(expr, ("op", "args"), f"{here}.expr")
        op, args = expr.get("op"), expr.get("args")
        if op not in OPERATIONS:
            _error(
                f"{here}.expr.op", "a whitelisted arithmetic operation", op, OPERATIONS
            )
        if not isinstance(args, list) or (
            len(args) != 2 if op in ("subtract", "divide") else len(args) < 2
        ):
            _error(
                f"{here}.expr.args",
                "two operands"
                if op in ("subtract", "divide")
                else "at least two operands",
                args,
            )
        if len(args) > 128:
            _error(f"{here}.expr.args", "at most 128 explicit operands", len(args))
        inputs = [
            walk(arg, f"{here}.expr.args[{i}]", stack, depth + 1)
            for i, arg in enumerate(args)
        ]
        unit = _result_unit(op, inputs, f"{here}.expr.args")
        values = [
            Fraction(_number(item["value"], f"{here}.expr.args[{i}]"))
            for i, item in enumerate(inputs)
        ]
        value = values[0]
        for i, operand in enumerate(values[1:], 1):
            if op == "add":
                value += operand
            elif op == "subtract":
                value -= operand
            elif op == "multiply":
                value *= operand
            else:
                if operand == 0:
                    _error(f"{here}.expr.args[{i}]", "a nonzero divisor", 0)
                value /= operand
        result = {
            "value": _json_number(value, here),
            "source": "derived",
            "expr": deepcopy(dict(expr)),
            "inputs": inputs,
        }
        if unit is not None:
            result["unit"] = unit
        if trusted and "value" in node:
            if (
                _number(node["value"], f"{here}.value")
                != _number(result["value"], here)
                or node.get("unit") != unit
            ):
                _error(
                    f"{here}.value",
                    "the recomputed derived value/unit; correct its rule, not the cached value",
                    node["value"],
                )
        return result

    return walk(atom, path)


def validate_dimensions(dimensions, allowed, prompt, path="dimensions"):
    """Validate stated DESIGN dimensions using only the caller's vocabulary.

    ``allowed`` is an iterable of exact names or a mapping whose keys are those
    names. Mapping metadata is not interpreted as hidden dimension knowledge.
    Structural chosen choices belong in a separate caller-owned field.
    """
    _object(dimensions, path)
    if isinstance(allowed, (str, bytes)):
        _error(path, "a caller-provided collection/mapping of dimension names", allowed)
    try:
        names = set(allowed)
    except TypeError:
        _error(path, "a caller-provided collection/mapping of dimension names", allowed)
    if not all(isinstance(name, str) and name for name in names):
        _error(path, "nonempty string dimension names", list(names))
    result = {}
    for name, atom in dimensions.items():
        if name not in names:
            _error(
                f"{path}.{name}",
                "a dimension from the caller-provided vocabulary",
                name,
                sorted(names),
            )
        result[name] = verify_stated(atom, prompt, f"{path}.{name}")
    return result


def apply_value_update(current, replacement, facts, path="value", *, prompt=None):
    """Apply a PARAM numeric write; any stated/derived rewrite is an error.

    Even an identical write or an equivalent value with different evidence is
    rejected. Correct stated facts in DESIGN; correct derived rules/relations.
    Overrides of default values and updates of chosen values must be chosen.
    Neither the old atom, the replacement, nor the facts registry is mutated.
    """
    if current is not None:
        _object(current, path)
        source = current.get("source")
        if source in ("stated", "derived"):
            destination = (
                "DESIGN evidence"
                if source == "stated"
                else "the originating relation/derivation rule"
            )
            _error(
                path,
                f"read-only {source}; revise {destination}, not this PARAM field",
                replacement,
            )
        if source not in ("default", "chosen"):
            _error(f"{path}.source", "a known provenance source", source, SOURCES)
    _object(replacement, path)
    if replacement.get("source") != "chosen":
        _error(
            f"{path}.source",
            "chosen for a PARAM choice or default override, with reason",
            replacement.get("source"),
            ("chosen",),
        )
    return resolve_value(replacement, facts, path, prompt=prompt)

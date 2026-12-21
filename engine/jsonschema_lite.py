"""A small JSON-Schema (draft 2020-12 subset) checker, standard library only.

Supports exactly the keywords website/data/contract_latest_2_1.json uses: type (one or a list, with
"integer" not matching booleans), required, properties, additionalProperties (schema or false), items,
enum, const, pattern, minItems, maxItems, minLength, maxLength, minimum, maximum, anyOf. Notes (NOTES, x-*) are
ignored; any other keyword is an error, so a new limit in the contract can never be skipped in silence (audit 11-3).
Returns a list of "path: problem" strings (empty = valid).
"""
from __future__ import annotations

import re

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "null": lambda v: v is None,
}


KEYWORDS = {"type", "required", "properties", "additionalProperties", "items", "enum", "const", "pattern", "minItems",
            "maxItems", "minLength", "maxLength", "minimum", "maximum", "anyOf"}
NOTES = {"$schema", "$id", "title", "description"}


def check(value, schema: dict, path: str = "$", limit: int = 200) -> list[str]:
    errs: list[str] = []
    _check(value, schema, path, errs, limit)
    return errs


def _check(v, s, path, errs, limit):
    if len(errs) >= limit or not isinstance(s, dict):
        return
    for k in s:
        if k not in KEYWORDS and k not in NOTES and not k.startswith("x-"):
            errs.append(f"{path}: the contract uses the keyword '{k}', which this checker does not know")
    if "anyOf" in s:
        if not any(not check(v, sub, path, 5) for sub in s["anyOf"]):
            errs.append(f"{path}: matches none of the anyOf shapes")
            return
    t = s.get("type")
    if t is not None:
        types = t if isinstance(t, list) else [t]
        if not any(_TYPES[x](v) for x in types if x in _TYPES):
            errs.append(f"{path}: expected {'/'.join(types)}, got {type(v).__name__}")
            return
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: must be {s['const']!r}")
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} not in {s['enum']}")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in s and v < s["minimum"]:
            errs.append(f"{path}: {v} is below the minimum {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            errs.append(f"{path}: {v} is above the maximum {s['maximum']}")
    if isinstance(v, str):
        if "pattern" in s and not re.search(s["pattern"], v):
            errs.append(f"{path}: {v[:40]!r} does not match {s['pattern']}")
        if "maxLength" in s and len(v) > s["maxLength"]:
            errs.append(f"{path}: longer than {s['maxLength']} characters")
        if "minLength" in s and len(v) < s["minLength"]:
            errs.append(f"{path}: shorter than {s['minLength']} characters")
    if isinstance(v, list):
        if "minItems" in s and len(v) < s["minItems"]:
            errs.append(f"{path}: fewer than {s['minItems']} items")
        if "maxItems" in s and len(v) > s["maxItems"]:
            errs.append(f"{path}: more than {s['maxItems']} items")
        if isinstance(s.get("items"), dict):
            for i, x in enumerate(v):
                _check(x, s["items"], f"{path}[{i}]", errs, limit)
    if isinstance(v, dict):
        for k in s.get("required") or []:
            if k not in v:
                errs.append(f"{path}: missing required '{k}'")
        props = s.get("properties") or {}
        for k, x in v.items():
            if k in props:
                _check(x, props[k], f"{path}.{k}", errs, limit)
            elif s.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected key '{k}'")
            elif isinstance(s.get("additionalProperties"), dict):
                _check(x, s["additionalProperties"], f"{path}.{k}", errs, limit)

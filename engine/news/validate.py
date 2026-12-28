"""Stdlib validator for engine/news/schema.json (no jsonschema package).

It supports exactly the JSON Schema keywords the schema uses: type (one or a list), enum, const,
properties, required, additionalProperties (false only), items, minItems, maxItems, minimum,
maximum, minLength, maxLength, pattern, anyOf and local $ref (#/$defs/...). Any other keyword
in the schema is refused when the schema is loaded, so the file can never silently ask for a
check this code does not make.

x-enum-from: the red-flag type enum is filled from engine/scoring.py ADVERSE_EVENT_TYPES plus
"other" when the schema is loaded (imported, never copied).

    python engine/news/validate.py facts_2026-12-07.json      # -> PASS / FAIL lines, exit 0/1
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from scoring import ADVERSE_EVENT_TYPES  # noqa: E402

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.json"
RED_FLAG_TYPES = sorted(ADVERSE_EVENT_TYPES) + ["other"]

_KNOWN = {"type", "enum", "const", "properties", "required", "additionalProperties", "items",
          "minItems", "maxItems", "minimum", "maximum", "minLength", "maxLength", "pattern",
          "anyOf", "$ref", "description", "$defs", "$schema", "$id", "title"}
_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


class SchemaError(Exception):
    """The schema file itself uses something this validator does not support."""


def _prepare(node, path="#"):
    """Fill x-enum-from, drop other x- keys, and refuse unknown keywords."""
    if isinstance(node, list):
        return [_prepare(n, path) for n in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for k, v in node.items():
        if k == "x-enum-from":
            if v != "scoring.ADVERSE_EVENT_TYPES + other":
                raise SchemaError(f"{path}: unknown x-enum-from {v!r}")
            out["enum"] = list(RED_FLAG_TYPES)
            continue
        if k.startswith("x-"):
            continue
        if k not in _KNOWN:
            raise SchemaError(f"{path}: unsupported keyword {k!r}")
        if k == "additionalProperties" and v is not False:
            raise SchemaError(f"{path}: additionalProperties must be false (other values are not enforced)")
        if k in ("properties", "$defs"):
            out[k] = {name: _prepare(sub, f"{path}/{k}/{name}") for name, sub in v.items()}
        elif k in ("items", "anyOf"):
            out[k] = _prepare(v, f"{path}/{k}")
        else:
            out[k] = v
    return out


_CACHE: dict = {}


def load_schema(path: Path | str = SCHEMA_PATH) -> dict:
    key = str(path)
    if key not in _CACHE:
        _CACHE[key] = _prepare(json.loads(Path(path).read_text(encoding="utf-8")))
    return _CACHE[key]


def _resolve(root: dict, ref: str) -> dict:
    if not ref.startswith("#/$defs/"):
        raise SchemaError(f"only local #/$defs refs are supported: {ref}")
    try:
        return root["$defs"][ref[len("#/$defs/"):]]
    except KeyError as e:
        raise SchemaError(f"unknown $ref {ref}") from e


def errors(value, schema: dict, root: dict, path: str = "$", limit: int = 20) -> list[str]:
    """All problems found (up to `limit`), each 'json.path: what is wrong'."""
    out: list[str] = []
    _check(value, schema, root, path, out, limit)
    return out


def _check(v, s, root, path, out, limit):
    if len(out) >= limit:
        return
    if "$ref" in s:
        _check(v, _resolve(root, s["$ref"]), root, path, out, limit)
        return
    if "anyOf" in s:
        if not any(not errors(v, sub, root, path, 1) for sub in s["anyOf"]):
            out.append(f"{path}: matches none of the allowed shapes")
        return
    if "const" in s and v != s["const"]:
        out.append(f"{path}: must be {s['const']!r}")
        return
    if "type" in s:
        types = s["type"] if isinstance(s["type"], list) else [s["type"]]
        if not any(_TYPES[t](v) for t in types):
            out.append(f"{path}: expected {'/'.join(types)}, got {type(v).__name__}")
            return
    if "enum" in s and v not in s["enum"]:
        out.append(f"{path}: {str(v)[:40]!r} is not one of the allowed values")
        return
    if isinstance(v, str):
        if len(v) < s.get("minLength", 0):
            out.append(f"{path}: empty or too short")
        if "maxLength" in s and len(v) > s["maxLength"]:
            out.append(f"{path}: longer than {s['maxLength']} characters")
        if "pattern" in s and not re.search(s["pattern"], v):
            out.append(f"{path}: does not match the expected format")
    if _TYPES["number"](v):
        if "minimum" in s and v < s["minimum"]:
            out.append(f"{path}: below {s['minimum']}")
        if "maximum" in s and v > s["maximum"]:
            out.append(f"{path}: above {s['maximum']}")
    if isinstance(v, list):
        if len(v) < s.get("minItems", 0):
            out.append(f"{path}: fewer than {s['minItems']} items")
        if "maxItems" in s and len(v) > s["maxItems"]:
            out.append(f"{path}: more than {s['maxItems']} items")
        if "items" in s:
            for i, it in enumerate(v):
                _check(it, s["items"], root, f"{path}[{i}]", out, limit)
    if isinstance(v, dict):
        props = s.get("properties", {})
        for k in s.get("required", []):
            if k not in v:
                out.append(f"{path}: missing '{k}'")
        if s.get("additionalProperties") is False:
            for k in v:
                if k not in props:
                    out.append(f"{path}: unexpected field '{str(k)[:40]}'")
        for k, sub in props.items():
            if k in v:
                _check(v[k], sub, root, f"{path}.{k}", out, limit)


def validate_def(value, def_name: str, schema: dict | None = None) -> list[str]:
    """Validate against one named definition, e.g. 'ai_chunk', 'facts_file', 'ai_stock_call'."""
    root = schema or load_schema()
    return errors(value, {"$ref": f"#/$defs/{def_name}"}, root)


def inline(def_name: str, schema: dict | None = None) -> dict:
    """A self-contained copy of one definition with every $ref replaced (the tests compare the schema in the Gemini script with it)."""
    root = schema or load_schema()

    def expand(node):
        if isinstance(node, list):
            return [expand(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return expand(copy.deepcopy(_resolve(root, node["$ref"])))
        return {k: expand(v) for k, v in node.items() if k not in ("$defs", "$schema", "$id")}
    return expand(copy.deepcopy(root["$defs"][def_name]))


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python engine/news/validate.py <facts_YYYY-MM-DD.json>")
        return 2
    try:
        doc = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"FAIL: cannot read {args[0]}: {e}")
        return 1
    errs = validate_def(doc, "facts_file")
    if errs:
        for e in errs:
            print("FAIL:", e)
        return 1
    n = sum(len(v) for v in doc["items"].values())
    print(f"PASS: {args[0]} is a valid {doc['schema_version']} file ({n} items, status {doc['status']}, "
          f"{len(doc.get('extra_sources') or [])} extra source(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())

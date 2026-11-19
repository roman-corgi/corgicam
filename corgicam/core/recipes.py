"""corgidrp recipes recorded in a file's header (Qt-free).

corgidrp's walker stores the recipe it ran as JSON in the image extension header: ``RECIPE`` for a single
recipe, ``RECIPE``, ``RECIPE2`` ... ``RECIPE<N>`` with ``NRECIPES = N`` for a chain (oldest first). Mocks write
a placeholder string ("Mock") there, and some products carry an empty value. :func:`recipes` collects them
all, parsed where they are JSON, and :func:`tokens` lays a parsed recipe out as pretty-printed JSON cut into
typed tokens so a viewer can colour keys, strings, numbers and so on.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

_RECIPE_KEY = re.compile(r"^RECIPE(\d*)$")


@dataclass
class Recipe:
    key: str                     # header keyword, e.g. "RECIPE2"
    hdu: str                     # which header it came from ("SCI", "PRIMARY", ...)
    raw: str                     # the header value as stored
    data: object = None          # the parsed JSON (dict, usually), or None when it is not JSON
    error: str = ""              # why it did not parse, if it did not

    @property
    def ok(self) -> bool:
        return self.data is not None

    @property
    def name(self) -> str:
        if isinstance(self.data, dict) and self.data.get("name"):
            return str(self.data["name"])
        return self.key

    def summary(self) -> str:
        """One line: the recipe's name and, when it has them, how many steps and inputs."""
        if not isinstance(self.data, dict):
            return self.raw.strip()[:60] or "(empty)"
        bits = [self.name]
        steps = self.data.get("steps")
        if isinstance(steps, list):
            bits.append(f"{len(steps)} step" + ("s" if len(steps) != 1 else ""))
        inputs = self.data.get("inputs")
        if isinstance(inputs, list):
            bits.append(f"{len(inputs)} input" + ("s" if len(inputs) != 1 else ""))
        elif isinstance(inputs, str) and inputs:
            bits.append("inputs: " + inputs)
        if self.data.get("template") is True:
            bits.append("template")
        return " · ".join(bits)

    def step_names(self) -> list[str]:
        steps = self.data.get("steps") if isinstance(self.data, dict) else None
        if not isinstance(steps, list):
            return []
        return [str(s.get("name", "?")) if isinstance(s, dict) else str(s) for s in steps]


def _recipe_keys(header) -> list[str]:
    """RECIPE, RECIPE2, ... present in ``header``, in chain order (NRECIPES bounds nothing: stray keys are kept)."""
    found = []
    for key in header:
        m = _RECIPE_KEY.match(str(key))
        if m:
            found.append((int(m.group(1) or 1), str(key)))
    return [k for _, k in sorted(set(found))]


def recipes(headers) -> list[Recipe]:
    """Every recipe in ``headers``: an iterable of (title, astropy Header) pairs, as ``FitsFile.headers()`` gives.

    Empty values are skipped; a value that is not JSON (corgidrp mocks store "Mock") is kept with ``data`` None
    and an ``error`` so the viewer can still show it. The extension header is where corgidrp writes; the
    primary header is read too in case a tool copied the keyword there, but a value seen in an earlier
    header is not repeated.
    """
    out: list[Recipe] = []
    seen: set[str] = set()
    for title, hdr in headers:
        for key in _recipe_keys(hdr):
            raw = hdr.get(key)
            if raw is None:
                continue
            raw = str(raw)
            if not raw.strip() or raw in seen:
                continue
            seen.add(raw)
            try:
                data = json.loads(raw)
                out.append(Recipe(key, title, raw, data))
            except (json.JSONDecodeError, TypeError) as e:
                out.append(Recipe(key, title, raw, None, f"not JSON: {e}"))
    return out


# ---------------------------------------------------------------------------- tokens
# kinds: key, string, number, bool, null, punct, ws
Token = tuple[str, str]


def tokens(obj, indent: int = 2) -> list[Token]:
    """Pretty-printed JSON for ``obj`` as (kind, text) tokens; joining the texts gives ``json.dumps(obj, indent)``."""
    out: list[Token] = []
    _emit(obj, 0, indent, out)
    return out


def _scalar(v) -> Token:
    if v is None:
        return ("null", "null")
    if v is True:
        return ("bool", "true")
    if v is False:
        return ("bool", "false")
    if isinstance(v, (int, float)):
        return ("number", json.dumps(v))
    return ("string", json.dumps(v, ensure_ascii=False))


def _emit(v, depth: int, indent: int, out: list[Token]) -> None:
    pad = " " * (indent * (depth + 1))
    end = " " * (indent * depth)
    if isinstance(v, dict):
        if not v:
            out.append(("punct", "{}"))
            return
        out.append(("punct", "{"))
        for i, (k, item) in enumerate(v.items()):
            out.append(("ws", "\n" + pad))
            out.append(("key", json.dumps(str(k), ensure_ascii=False)))
            out.append(("punct", ": "))
            _emit(item, depth + 1, indent, out)
            if i < len(v) - 1:
                out.append(("punct", ","))
        out.append(("ws", "\n" + end))
        out.append(("punct", "}"))
    elif isinstance(v, (list, tuple)):
        if not v:
            out.append(("punct", "[]"))
            return
        out.append(("punct", "["))
        for i, item in enumerate(v):
            out.append(("ws", "\n" + pad))
            _emit(item, depth + 1, indent, out)
            if i < len(v) - 1:
                out.append(("punct", ","))
        out.append(("ws", "\n" + end))
        out.append(("punct", "]"))
    else:
        out.append(_scalar(v))


def text(obj, indent: int = 2) -> str:
    return "".join(t for _, t in tokens(obj, indent))

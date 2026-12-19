"""Render YAML and remember which lines each named item occupies.

The UI shows the same definition in three formats side by side and highlights it in all of
them at once, so it needs, for every `- name: x` item, its line range in the rendered text.
"""

from __future__ import annotations

import yaml

Span = tuple[int, int]  # 1-based, inclusive


def _scalar(value) -> str:
    if isinstance(value, str) and "\n" in value:
        value = " ".join(value.split())  # folded prose: show it on one line
    out = yaml.safe_dump(value, default_flow_style=True, allow_unicode=True, width=10_000).strip()
    return out[:-4].rstrip() if out.endswith("\n...") or out.endswith(" ...") else out.removesuffix("...").rstrip()


def _flow_list(value: list) -> str | None:
    if all(not isinstance(v, (dict, list)) for v in value):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    return None


class SpanDumper:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.spans: dict[tuple[str, ...], Span] = {}

    def dump(self, doc: dict) -> str:
        self._mapping(doc, 0, ())
        return "\n".join(self.lines) + "\n"

    def _mapping(self, obj: dict, indent: int, path: tuple[str, ...], first_prefix: str | None = None) -> None:
        for i, (key, value) in enumerate(obj.items()):
            pad = first_prefix if (i == 0 and first_prefix is not None) else " " * indent
            if isinstance(value, dict) and value:
                self.lines.append(f"{pad}{key}:")
                self._mapping(value, indent + 2, path + (str(key),))
            elif isinstance(value, list) and value:
                flow = _flow_list(value) if len(value) <= 12 else None
                if flow is not None and len(pad) + len(str(key)) + len(flow) < 110:
                    self.lines.append(f"{pad}{key}: {flow}")
                else:
                    self.lines.append(f"{pad}{key}:")
                    self._sequence(value, indent + 2, path + (str(key),))
            else:
                self.lines.append(f"{pad}{key}: {_scalar(value) if value not in ({}, []) else value}")

    def _sequence(self, items: list, indent: int, path: tuple[str, ...]) -> None:
        for item in items:
            start = len(self.lines) + 1
            if isinstance(item, dict) and item:
                item_path = path + (str(item["name"]),) if "name" in item else path
                self._mapping(item, indent + 2, item_path, first_prefix=" " * indent + "- ")
                if "name" in item:
                    self.spans[item_path] = (start, len(self.lines))
            else:
                self.lines.append(f"{' ' * indent}- {_scalar(item)}")


def dump_with_spans(doc: dict) -> tuple[str, dict[tuple[str, ...], Span]]:
    d = SpanDumper()
    text = d.dump(doc)
    return text, d.spans


def find(spans: dict[tuple[str, ...], Span], *names: str) -> Span | None:
    """First span whose path ends with the given names (keys and item names interleaved)."""
    for path, span in spans.items():
        if path[-len(names):] == names:
            return span
    return None

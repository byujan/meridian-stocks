from typing import Literal

from pydantic import BaseModel

Kind = Literal["price", "fundamental", "news", "filing", "market"]


class Evidence(BaseModel):
    id: str
    kind: Kind
    title: str
    content: str
    date: str | None = None
    url: str | None = None


class EvidenceStore:
    """Every fact an agent may cite. Agents cite IDs; the verifier checks claims against content."""

    def __init__(self) -> None:
        self._items: dict[str, Evidence] = {}

    def add(self, ev: Evidence) -> str:
        base, n, eid = ev.id, 2, ev.id
        while eid in self._items:
            eid, n = f"{base}-{n}", n + 1
        self._items[eid] = ev.model_copy(update={"id": eid})
        return eid

    def get(self, eid: str) -> Evidence | None:
        return self._items.get(eid)

    def has(self, eid: str) -> bool:
        return eid in self._items

    def all(self) -> list[Evidence]:
        return list(self._items.values())

    def by_kind(self, kind: str) -> list[Evidence]:
        return [e for e in self._items.values() if e.kind == kind]

    def render(self, kinds: list[str] | None = None, ids: list[str] | None = None, max_chars: int = 800) -> str:
        items = [
            e for e in self._items.values()
            if (kinds is None or e.kind in kinds) and (ids is None or e.id in ids)
        ]
        blocks = [
            f"[{e.id}]" + (f" ({e.date})" if e.date else "") + f" {e.title}\n{e.content[:max_chars]}" for e in items
        ]
        return "\n\n".join(blocks) or "(no evidence)"

    def to_list(self) -> list[dict]:
        return [e.model_dump() for e in self._items.values()]

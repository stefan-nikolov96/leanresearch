"""Explore public mathematics with Lean Finder or revisit the local library offline."""

from datetime import datetime
import re
from textwrap import shorten

from . import discovery


def find(*queries, root=None, online=True, limit=discovery.DEFAULT_LIMIT):
    """Search distinct questions in order. Only public queries belong in online calls."""
    if not queries or not all(isinstance(q, str) for q in queries):
        raise ValueError("Supply one or more mathematical questions as strings")
    if type(online) is not bool:
        raise ValueError("Expected boolean online")
    library = discovery._library(root)
    searches, errors = [], {}
    for query in dict.fromkeys(q.strip() for q in queries):
        try:
            searches.append(discovery.search(query, cache=library, online=online, limit=limit))
        except (discovery.DiscoveryError, ValueError, OSError) as exc:
            errors[query] = str(exc)
    return Results(searches, errors)


def history(query=None, *, root=None, limit=discovery.DEFAULT_LIMIT):
    """Read recent saved responses, or find saved names locally, exact name first."""
    library = discovery._library(root)
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")
    records = map(discovery.read_search, sorted(library.glob("*.json")))
    searches = [s for s in records if s.version == discovery.VERSION]
    searches.sort(
        key=lambda s: datetime.fromisoformat(s.retrieved_at.replace("Z", "+00:00")), reverse=True
    )
    if query is None:
        return Results(searches[:limit], {})
    exact = discovery._payload(query, discovery.VERSION, limit)["inputs"]
    matches = discovery._rank(searches, discovery._tokens(exact), limit)
    names = [m.hit.formal_name for m in matches]
    if any(h.formal_name == exact for s in searches for h in s.hits):
        names = [exact] + [n for n in names if n != exact][: limit - 1]
    sources = [s for s in searches if any(h.formal_name in names for h in s.hits)]
    return Results(sources, {}, names)


class Results:
    """Group identical declarations without losing any of their ranked sources."""

    def __init__(self, searches, errors, names=None):
        self.searches = searches
        self.errors = errors
        grouped = {}
        for search in searches:
            for hit in search.hits:
                if names is not None and hit.formal_name not in names:
                    continue
                key = (hit.formal_name, hit.kind, hit.type)
                grouped.setdefault(key, []).append(
                    dict(
                        query=search.query,
                        version=search.version,
                        limit=search.limit,
                        retrieved_at=search.retrieved_at,
                        rank=hit.rank,
                        url=hit.url,
                    )
                )
        self.hits = [
            dict(formal_name=name, kind=kind, type=signature, sources=sources)
            for (name, kind, signature), sources in grouped.items()
        ]
        if names is not None:
            self.hits.sort(key=lambda hit: names.index(hit["formal_name"]))

    def compact(self):
        """Preview statements. Each rank pair is [one-based query number, semantic rank]."""
        index = {(s.query, s.limit): i for i, s in enumerate(self.searches, 1)}
        hits = [
            dict(
                formal_name=h["formal_name"],
                preview=shorten(h["type"], width=140, placeholder="…"),
                ranks=[[index[s["query"], s["limit"]], s["rank"]] for s in h["sources"]],
            )
            for h in self.hits
        ]
        return dict(queries=[s.query for s in self.searches], hits=hits, errors=self.errors)

    def expand(self, formal_name):
        """Return full signatures and citations for every variant of one declaration."""
        hits = [h for h in self.hits if h["formal_name"] == formal_name]
        if not hits:
            raise ValueError(f"Unknown declaration: {formal_name}")
        return dict(hits=hits)

    def related(self, formal_name):
        """Show syntactic leads only. Finder does not supply proof terms or dependencies."""
        hits = self.expand(formal_name)["hits"]
        co_hits, known = set(), set()
        for search in self.searches:
            names = {h.formal_name for h in search.hits}
            known.update(names)
            if formal_name in names:
                co_hits.update(names)
        # Match complete identifiers so that Real.f does not imply a reference to Real.
        references = {
            token
            for hit in hits
            for token in re.findall(r"[^\W\d][\w'!?]*(?:\.[\w'!?]+)*", hit["type"])
            if "." in token
            or token in known
            or (token[0].isupper() and len(token) > 1 and token not in {"Type", "Sort", "Prop"})
        }
        return dict(
            type_references=sorted(references - {formal_name}),
            co_hits=sorted(co_hits - {formal_name}),
            proof_dependencies=None,
        )

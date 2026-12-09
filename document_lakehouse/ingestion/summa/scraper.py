"""Summa Theologiae scraping, driven by an explicit query object.

The notebook passed seven positional arguments and rebuilt the session on every
call; this module names the parameters in `SummaQuery`, discovers current
`did` handles dynamically from aquinas.cc's `/api/init` catalog, and keeps the
session on the client so a run reuses one connection and one set of headers.
"""

from dataclasses import dataclass

import requests

from ..fetch import call


@dataclass(frozen=True)
class SummaPart:
    """One Summa Theologiae part discovered from aquinas.cc's catalog."""

    part: str
    part_of_part: str | None
    did_hierarchy: int
    did_lang1: int
    did_lang2: int
    title: str = ""

    @property
    def part_code(self):
        if self.part_of_part is None:
            return self.part
        return f"{self.part_of_part}-{self.part}"


@dataclass(frozen=True)
class SummaQuery:
    """One window of the Summa, and which aquinas.cc cells to read for it.

    A part is either a whole part ("I", "III") or a part of a part
    ("I" of "II" is I-II, "II" of "II" is II-II, "III" of "Sup" is III-Sup).
    When any `did_*` field is `None`, `SummaTheologiae.fetch` resolves it
    dynamically from aquinas.cc's `/api/init` catalog.
    """

    part: str
    part_of_part: str | None = None
    start: int = 0
    length: int = 36
    did_hierarchy: int | None = None
    did_lang1: int | None = None
    did_lang2: int | None = None

    @property
    def part_code(self):
        if self.part_of_part is None:
            return self.part
        return f"{self.part_of_part}-{self.part}"

    @property
    def url(self):
        return f"https://aquinas.cc/la/en/~ST.{self.part_code}"


def _pick_did(docs, lang):
    candidates = [
        doc for doc in docs
        if len(doc) >= 7 and doc[2] == 1 and doc[3] == lang and doc[4] == "text"
    ]
    if not candidates:
        raise ValueError(f"no readable text document found for language {lang!r}")
    candidates.sort(key=lambda doc: (doc[6] is None, doc[6]))
    return candidates[0][0]


class SummaTheologiae:
    """Reads hierarchy, Latin and English cells from the aquinas.cc API."""

    init_url = "https://aquinas.cc/api/init"
    api_url = "https://aquinas.cc/api/data/getCells"

    def __init__(self, session=None):
        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        self._parts_cache = {}

    def discover_parts(self, lang1="la", lang2="en"):
        """Fetch and cache the current Summa Theologiae parts and `did` ids."""
        cache_key = (lang1, lang2)
        if cache_key in self._parts_cache:
            return list(self._parts_cache[cache_key])

        response = call(
            lambda: self.session.get(self.init_url, timeout=30),
            url=self.init_url,
        )
        nav_tree = response.json().get("navTreeRoot", [])

        summa_works = None
        for group in nav_tree:
            if len(group) >= 2 and group[0] == "Summa Theologiae":
                summa_works = group[1]
                break

        if not summa_works:
            raise ValueError("Summa Theologiae group not found in aquinas.cc catalog")

        parts = []
        for work in summa_works:
            wid, title, docs = work[0], work[1], work[2]
            part_code = title.removeprefix("Summa Theologiae ").strip()
            if "-" in part_code:
                part_of_part, part = part_code.split("-", 1)
            else:
                part_of_part, part = None, part_code

            index_dids = [doc[0] for doc in docs if len(doc) >= 5 and doc[4] == "index"]
            did_hierarchy = index_dids[0] if index_dids else -wid
            did_lang1 = _pick_did(docs, lang1)
            did_lang2 = _pick_did(docs, lang2)

            parts.append(
                SummaPart(
                    part=part,
                    part_of_part=part_of_part,
                    did_hierarchy=did_hierarchy,
                    did_lang1=did_lang1,
                    did_lang2=did_lang2,
                    title=title,
                )
            )

        self._parts_cache[cache_key] = tuple(parts)
        return parts

    def resolve_dids(self, part, part_of_part=None, lang1="la", lang2="en"):
        """Return `(did_hierarchy, did_lang1, did_lang2)` for one Summa part."""
        part_code = part if part_of_part is None else f"{part_of_part}-{part}"
        for entry in self.discover_parts(lang1=lang1, lang2=lang2):
            if entry.part_code == part_code:
                return entry.did_hierarchy, entry.did_lang1, entry.did_lang2
        raise KeyError(f"Summa part {part_code!r} not found in aquinas.cc catalog")

    def fetch(self, query):
        """Return `(url, hierarchy, latin, english)` for one window.

        Each response is aquinas.cc's `[total, [[cell_id, text], ...]]` list;
        the window is empty (`[..., []]`) once `start` is past the end.
        """
        did_hierarchy = query.did_hierarchy
        did_lang1 = query.did_lang1
        did_lang2 = query.did_lang2
        if did_hierarchy is None or did_lang1 is None or did_lang2 is None:
            resolved_h, resolved_l1, resolved_l2 = self.resolve_dids(
                query.part, query.part_of_part
            )
            did_hierarchy = resolved_h if did_hierarchy is None else did_hierarchy
            did_lang1 = resolved_l1 if did_lang1 is None else did_lang1
            did_lang2 = resolved_l2 if did_lang2 is None else did_lang2

        self.session.headers["Referer"] = query.url

        bodies = []
        for did in (did_hierarchy, did_lang1, did_lang2):
            response = call(
                lambda did=did: self._post(query, did),
                url=query.url,
            )
            body = response.json()
            if not (isinstance(body, list) and len(body) == 2 and isinstance(body[1], list)):
                raise RuntimeError(
                    f"aquinas.cc returned an error for did={did} ({query.url}): {body}"
                )
            bodies.append(body)

        hierarchy, latin, english = bodies
        return query.url, hierarchy, latin, english

    def _post(self, query, did):
        payload = {
            "did": did,
            "start": query.start,
            "len": query.length,
        }
        return self.session.post(self.api_url, json=payload, timeout=30)

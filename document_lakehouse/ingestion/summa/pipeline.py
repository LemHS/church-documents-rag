"""End-to-end Summa Theologiae scrape: every part, one window at a time."""

import logging

import pandas as pd

from ..failures import attach
from .scraper import SummaQuery, SummaTheologiae

log = logging.getLogger(__name__)


def _resolve_plan(summa, partis, did):
    """Build `(part, part_of_part, did_hierarchy, did_lang1, did_lang2)` tuples."""
    if partis is None:
        discovered = summa.discover_parts()
        if did is None:
            return [
                (
                    entry.part,
                    entry.part_of_part,
                    entry.did_hierarchy,
                    entry.did_lang1,
                    entry.did_lang2,
                )
                for entry in discovered
            ]
        return [
            (
                entry.part,
                entry.part_of_part,
                did["did_hierarchy"][i],
                did["did_lang1"][i],
                did["did_lang2"][i],
            )
            for i, entry in enumerate(discovered)
        ]

    plan = []
    for i, parti in enumerate(partis):
        if len(parti) == 1:
            part, part_of_part = parti[0], None
        else:
            part_of_part, part = parti

        if did is not None:
            did_h = did["did_hierarchy"][i]
            did_l1 = did["did_lang1"][i]
            did_l2 = did["did_lang2"][i]
        else:
            did_h, did_l1, did_l2 = summa.resolve_dids(part, part_of_part)

        plan.append((part, part_of_part, did_h, did_l1, did_l2))
    return plan


def scrape_summa(partis=None, did=None, length=200, max_failures=5, max_windows=None):
    """Scrape the hierarchy, latin and english cell texts of every part.

    When `partis` or `did` is omitted, the parts and their `did_*` handles are
    discovered dynamically from aquinas.cc's `/api/init` catalog.

    `max_windows` stops after that many windows in total — for smoke runs, not
    for a full dataset. A window that fails and is fetched again is recorded in
    `frame.attrs["failures"]`, marked `recovered` once that window comes back.
    """
    dct = {
        "hierarchy": [],
        "latin": [],
        "eng": [],
    }

    failures = []
    start = 0
    tries = 0
    windows = 0

    summa = SummaTheologiae()
    plan = _resolve_plan(summa, partis, did)

    for part, part_of_part, did_h, did_l1, did_l2 in plan:
        if max_windows is not None and windows >= max_windows:
            break

        next_part = False
        while not next_part:
            if max_windows is not None and windows >= max_windows:
                break

            try:
                query = SummaQuery(
                    part=part,
                    part_of_part=part_of_part,
                    start=start,
                    length=length,
                    did_hierarchy=did_h,
                    did_lang1=did_l1,
                    did_lang2=did_l2,
                )
                url, summa_t_hierarchy, summa_t_latin, summa_t_eng = summa.fetch(query)

                for failure in failures:
                    if (failure["part"], failure["part_of_part"], failure["start"]) == (
                        part,
                        part_of_part,
                        start,
                    ):
                        failure["recovered"] = True

                dct["hierarchy"] += list(map(lambda x: x[1], summa_t_hierarchy[1]))
                dct["latin"] += list(map(lambda x: x[1], summa_t_latin[1]))
                dct["eng"] += list(map(lambda x: x[1], summa_t_eng[1]))

                start += length
                windows += 1

                if len(summa_t_hierarchy[1]) == 0:
                    start = 0
                    next_part = True

            except Exception as e:
                failures.append(
                    {
                        "part": part,
                        "part_of_part": part_of_part,
                        "start": start,
                        "reason": "error",
                        "error": str(e),
                        "recovered": False,
                    }
                )
                if tries > max_failures:
                    raise
                else:
                    log.warning(
                        "%s window at %s failed (%s/%s): %s",
                        part,
                        start,
                        tries + 1,
                        max_failures,
                        e,
                    )
                tries += 1
                continue

    return attach(
        pd.DataFrame(dct),
        failures,
        lambda failure: f"{failure['part']}{'-' + failure['part_of_part'] if failure['part_of_part'] else ''} at {failure['start']}",
    )

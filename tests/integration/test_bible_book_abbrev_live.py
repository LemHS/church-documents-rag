"""Live check for `get_bible_book_abbrev`. Opt in with `pytest -m integration`.

Read-only against logos.com. Bounded to the notebook's recorded output
(`bible_books_abbrev.csv`: 509 book/abbreviation pairs).
"""

import pytest

from document_lakehouse.ingestion.bible.scraper import get_bible_book_abbrev

pytestmark = pytest.mark.integration


def test_logos_abbreviations_match_recorded_invariants():
    url, dct = get_bible_book_abbrev()

    assert url == "https://www.logos.com/bible-book-abbreviations"
    assert list(dct.keys()) == ["books", "abbrevs"]
    assert len(dct["books"]) == len(dct["abbrevs"]) == 509

    pairs = list(zip(dct["books"], dct["abbrevs"]))
    assert pairs[:3] == [("Genesis", "Gen"), ("Genesis", "Ge"), ("Genesis", "Gn")]
    assert ("Exodus", "Ex") in pairs
    assert ("Revelation", "Rev") in pairs

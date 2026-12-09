"""Unit tests for `get_bible_book_abbrev`, offline against trimmed logos.com HTML."""

import pytest
import requests

from document_lakehouse.ingestion.bible.scraper import get_bible_book_abbrev

SAMPLE_HTML = """
<html><body>
  <div class="builder-column css-qwv7lr">
    <h4>Genesis</h4>
    <ul>
      <li><strong><span>Most common:</span></strong><span>\xa0Gen.</span></li>
      <li><span>Ge.</span></li>
      <li><span>Gn.</span></li>
      <li>   </li>
    </ul>
  </div>
  <div class="builder-column css-fi5fmq">
    <h4>Exodus\n</h4>
    <ul>
      <li><strong><span>Most common:</span></strong><span>\xa0Ex.</span></li>
      <li><span>Exod.</span></li>
      <li><span>Exo.</span></li>
    </ul>
  </div>
  <div class="builder-column css-qwv7lr">
    <p>Sidebar without a book heading</p>
    <ul><li>ignored</li></ul>
  </div>
</body></html>
"""


def test_parses_books_and_abbreviations_from_both_column_classes(fake_get):
    calls = fake_get(SAMPLE_HTML)

    url, dct = get_bible_book_abbrev()

    assert url == "https://www.logos.com/bible-book-abbreviations"
    assert calls == [url]
    assert dct == {
        "books": ["Genesis", "Genesis", "Genesis", "Exodus", "Exodus", "Exodus"],
        "abbrevs": ["Gen", "Ge", "Gn", "Ex", "Exod", "Exo"],
    }


def test_empty_page_returns_empty_lists(fake_get):
    fake_get("<html><body></body></html>")

    url, dct = get_bible_book_abbrev()

    assert url == "https://www.logos.com/bible-book-abbreviations"
    assert dct == {"books": [], "abbrevs": []}


def test_http_error_propagates(monkeypatch):
    class FailingResponse:
        text = ""

        def raise_for_status(self):
            raise requests.HTTPError("503 Server Error")

    monkeypatch.setattr(requests, "get", lambda url, timeout=None: FailingResponse())

    with pytest.raises(requests.HTTPError, match="503"):
        get_bible_book_abbrev()

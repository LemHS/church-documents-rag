"""Live check for the Summa pipeline, bounded to two windows."""

import pytest

from document_lakehouse.ingestion.summa.pipeline import scrape_summa

pytestmark = pytest.mark.integration


def test_two_windows_of_the_first_part():
    df = scrape_summa(partis=(("I",),), length=20, max_windows=2)

    assert len(df) == 40
    assert "Summa Theologiae" in df["eng"].iloc[0]
    assert "First Part" in df["eng"].iloc[0]
    assert "Question 1" in df["eng"].tolist()

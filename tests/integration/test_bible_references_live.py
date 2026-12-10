"""Integration tests for Bible reference extraction against real church documents."""

import os
from pathlib import Path
import sys

import pytest

pytestmark = pytest.mark.integration

DOCS_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def spark():
    from pyspark.sql import SparkSession

    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

    session = (
        SparkSession.builder
        .master("local[1]")
        .appName("BibleReferencesIntegrationTest")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.execution.pythonUDF.arrow.enabled", "false")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_extract_references_from_real_ccc_and_abbrev(spark):
    from document_lakehouse.processing.bible_references import extract_document_bible_references

    ccc_csv = DOCS_DIR / "ccc_df.csv"
    abbrev_csv = DOCS_DIR / "bible_books_abbrev.csv"

    if not ccc_csv.exists() or not abbrev_csv.exists():
        pytest.skip("Required CSV files not found")

    ccc_df = (
        spark.read
        .option("header", True)
        .option("quote", '"')
        .option("escape", '"')
        .option("multiLine", True)
        .csv(str(ccc_csv))
    )
    abbrev_df = spark.read.option("header", True).csv(str(abbrev_csv))

    relational_df = extract_document_bible_references(
        ccc_df,
        content_col="content",
        id_col="id",
        output_id_col="ccc_id",
        document_type="ccc",
        abbrev_df=abbrev_df,
    )

    rows = relational_df.take(10)
    assert len(rows) > 0
    assert list(relational_df.columns) == [
        "ccc_id",
        "document_type",
        "book",
        "chapter",
        "verse",
        "raw_book",
    ]

    # Verify first row corresponds to known CCC 24 reference (1 Cor 9:22 -> 1 Corinthians)
    first = rows[0]
    assert first["ccc_id"] == "24"
    assert first["document_type"] == "ccc"
    assert first["book"] == "1 Corinthians"
    assert first["chapter"] == "9"
    assert first["verse"] == "22"
    assert first["raw_book"] == "1 Cor"

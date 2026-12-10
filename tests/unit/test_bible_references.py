"""Unit tests for Bible reference extraction and relational table transformations."""

import os
import sys

import pytest

# Ensure Windows finds the correct Python worker for PySpark UDFs
os.environ["PYSPARK_PYTHON"] = sys.executable
os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

from document_lakehouse.processing.bible_references import (
    extract_bible_verses,
    extract_document_bible_references,
    normalize_multiple_bible_ref,
    parse_bible_references,
)


# ============================================================================
# Pure-Python Parsing Tests
# ============================================================================

def test_parse_bible_references_single_verse():
    text = "For by grace you have been saved through faith. See Ephesians 2:8."
    refs = parse_bible_references(text)
    assert refs == [("Ephesians", "2", "8")]


def test_parse_bible_references_multiple_numbered_books():
    text = "Compare 1 Cor 9:22 with 2 Timothy 3:16 and 1 John 1:9."
    refs = parse_bible_references(text)
    assert refs == [
        ("1 Cor", "9", "22"),
        ("2 Timothy", "3", "16"),
        ("1 John", "1", "9"),
    ]


def test_parse_bible_references_handles_non_breaking_spaces_and_dots():
    text = "Patristic text citation: Isaiah\xa01:2 and Mt. 5:3."
    refs = parse_bible_references(text)
    assert refs == [
        ("Isaiah", "1", "2"),
        ("Mt", "5", "3"),
    ]


def test_parse_bible_references_returns_empty_when_no_match():
    assert parse_bible_references("General theological discussion with no references.") == []
    assert parse_bible_references("") == []
    assert parse_bible_references(None) == []


def test_extract_bible_verses_legacy_format():
    text = "Read Gen 1:1 and John 3:16."
    books, chapters, verses = extract_bible_verses(text)
    assert books == "Gen;John"
    assert chapters == "1;3"
    assert verses == "1;16"


def test_extract_bible_verses_empty_text():
    assert extract_bible_verses("") == ("", "", "")
    assert extract_bible_verses(None) == ("", "", "")


# ============================================================================
# PySpark DataFrame Transformation Tests
# ============================================================================

@pytest.fixture(scope="module")
def spark():
    from pyspark.sql import SparkSession

    session = (
        SparkSession.builder
        .master("local[1]")
        .appName("BibleReferencesUnitTest")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.execution.pythonUDF.arrow.enabled", "false")
        .getOrCreate()
    )
    yield session
    session.stop()


def test_extract_document_bible_references_with_abbrevs(spark):
    sample_docs = [
        (1, "God is love (1 Jn 4:8). Also Gen 1:1."),
        (2, "No Scripture quotation in this paragraph."),
    ]
    df = spark.createDataFrame(sample_docs, ["id", "content"])

    abbrevs_data = [
        ("1 John", "1 Jn"),
        ("Genesis", "Gen"),
    ]
    abbrev_df = spark.createDataFrame(abbrevs_data, ["books", "abbrevs"])

    result_df = extract_document_bible_references(
        df,
        content_col="content",
        id_col="id",
        output_id_col="ccc_id",
        document_type="ccc",
        abbrev_df=abbrev_df,
    )

    rows = result_df.collect()
    assert len(rows) == 2

    # Row 1: 1 Jn 4:8 mapped to 1 John
    assert rows[0]["ccc_id"] == 1
    assert rows[0]["document_type"] == "ccc"
    assert rows[0]["book"] == "1 John"
    assert rows[0]["chapter"] == "4"
    assert rows[0]["verse"] == "8"
    assert rows[0]["raw_book"] == "1 Jn"

    # Row 2: Gen 1:1 mapped to Genesis
    assert rows[1]["ccc_id"] == 1
    assert rows[1]["document_type"] == "ccc"
    assert rows[1]["book"] == "Genesis"
    assert rows[1]["chapter"] == "1"
    assert rows[1]["verse"] == "1"
    assert rows[1]["raw_book"] == "Gen"


def test_extract_document_bible_references_custom_columns_and_no_abbrev(spark):
    # Church Fathers shape: fathers_id and contents
    fathers_data = [
        (10, "Epistles of Ignatius", "Remember 1 Cor 9:22."),
    ]
    df = spark.createDataFrame(fathers_data, ["fathers_id", "title", "contents"])

    result_df = extract_document_bible_references(
        df,
        content_col="contents",
        id_col="fathers_id",
        output_id_col="fathers_id",
        document_type="fathers",
        abbrev_df=None,
    )

    rows = result_df.collect()
    assert len(rows) == 1
    assert rows[0]["fathers_id"] == 10
    assert rows[0]["document_type"] == "fathers"
    assert rows[0]["book"] == "1 Cor"
    assert rows[0]["chapter"] == "9"
    assert rows[0]["verse"] == "22"
    assert rows[0]["raw_book"] == "1 Cor"


def test_extract_document_bible_references_generated_id(spark):
    # Summa shape: no primary id column, text in 'eng'
    summa_data = [
        ("Hierarchy A", "As Apostle says in Rom 8:28."),
    ]
    df = spark.createDataFrame(summa_data, ["hierarchy", "eng"])

    result_df = extract_document_bible_references(
        df,
        content_col="eng",
        id_col=None,
        output_id_col="summa_id",
        document_type="summa",
    )

    rows = result_df.collect()
    assert len(rows) == 1
    assert "summa_id" in result_df.columns
    assert rows[0]["book"] == "Rom"
    assert rows[0]["chapter"] == "8"
    assert rows[0]["verse"] == "28"


def test_normalize_multiple_bible_ref_legacy_compatibility(spark):
    data = [
        (100, "Gen;Ex", "1;2", "1;3"),
    ]
    df = spark.createDataFrame(data, ["id", "books", "chapters", "verses"])

    normalized = normalize_multiple_bible_ref(df, id_col="id", output_id_col="ccc_id")
    rows = normalized.collect()

    assert len(rows) == 2
    assert rows[0]["ccc_id"] == 100
    assert rows[0]["bible_book"] == "Gen"
    assert rows[0]["chapter"] == "1"
    assert rows[0]["verse"] == "1"

    assert rows[1]["ccc_id"] == 100
    assert rows[1]["bible_book"] == "Ex"
    assert rows[1]["chapter"] == "2"
    assert rows[1]["verse"] == "3"

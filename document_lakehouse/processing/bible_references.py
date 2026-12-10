"""Bible reference extraction and normalization for church documents.

Provides pure-Python reference parsing and PySpark DataFrame transformations to build
relational bridge tables linking arbitrary church documents (CCC, Canon Law, Summa,
Church Fathers, etc.) to Bible citations (book, chapter, verse), with optional
abbreviation resolution.
"""

from typing import List, Optional, Tuple
import regex as re

from pyspark.sql import DataFrame
from pyspark.sql.functions import (
    arrays_zip,
    coalesce,
    col,
    explode,
    lit,
    monotonically_increasing_id,
    split,
    trim,
    udf,
)
from pyspark.sql.types import ArrayType, StringType, StructField, StructType

# Pattern matching Bible citations like "1 Cor 9:22", "John 3:16", "Gen 1:1"
# Group 1: Book name or abbreviation (e.g. "1 Cor", "Genesis")
# Group 2: Chapter number (e.g. "9")
# Group 3: Verse number (e.g. "22")
BIBLE_REF_PATTERN = re.compile(r"([1-4]\s*[A-Za-z]+(?:\.)?|[A-Za-z]+(?:\.)?)\s*(\d+):(\d+)")

# Struct for a single parsed Bible reference
BIBLE_REF_STRUCT = StructType([
    StructField("raw_book", StringType(), False),
    StructField("chapter", StringType(), False),
    StructField("verse", StringType(), False),
])

# Array of parsed Bible references
BIBLE_REF_ARRAY_SCHEMA = ArrayType(BIBLE_REF_STRUCT)

# Legacy schema for backward compatibility with semicolon-delimited strings
LEGACY_OUT_SCHEMA = StructType([
    StructField("books", StringType(), True),
    StructField("chapters", StringType(), True),
    StructField("verses", StringType(), True),
])


def parse_bible_references(text: Optional[str]) -> List[Tuple[str, str, str]]:
    """Extract all `(raw_book, chapter, verse)` tuples from a text string."""
    if not text:
        return []
    results = []
    for match in BIBLE_REF_PATTERN.finditer(text):
        raw_book = match.group(1).strip().strip(".")
        chapter = match.group(2).strip()
        verse = match.group(3).strip()
        results.append((raw_book, chapter, verse))
    return results


def extract_bible_verses(text: Optional[str]) -> Tuple[str, str, str]:
    """Legacy helper returning semicolon-joined (books, chapters, verses)."""
    refs = parse_bible_references(text)
    if not refs:
        return "", "", ""
    books = [r[0] for r in refs]
    chapters = [r[1] for r in refs]
    verses = [r[2] for r in refs]
    return ";".join(books), ";".join(chapters), ";".join(verses)


# PySpark UDF returning an array of reference structs directly (clean & fast)
extract_bible_references_udf = udf(parse_bible_references, BIBLE_REF_ARRAY_SCHEMA)

# Legacy UDF returning semicolon-joined struct
extract_bible_verses_udf = udf(extract_bible_verses, LEGACY_OUT_SCHEMA)


def normalize_multiple_bible_ref(
    spark_df: DataFrame,
    id_col: str = "id",
    output_id_col: Optional[str] = None,
) -> DataFrame:
    """Unnest semicolon-delimited `books`, `chapters`, `verses` columns.

    Maintained for backward compatibility with notebook cell 45.
    """
    effective_output_id = output_id_col or id_col
    return (
        spark_df
        .withColumn(
            "bible_refs",
            arrays_zip(
                split(col("books"), ";"),
                split(col("chapters"), ";"),
                split(col("verses"), ";"),
            ),
        )
        .withColumn("bible_ref", explode(col("bible_refs")))
        .select(
            col(id_col).alias(effective_output_id),
            trim(col("bible_ref.0")).alias("bible_book"),
            col("bible_ref.1").alias("chapter"),
            col("bible_ref.2").alias("verse"),
        )
        .filter(col("bible_book").isNotNull() & (col("bible_book") != ""))
    )


def extract_document_bible_references(
    df: DataFrame,
    content_col: str = "content",
    id_col: Optional[str] = "id",
    output_id_col: Optional[str] = None,
    document_type: Optional[str] = None,
    abbrev_df: Optional[DataFrame] = None,
) -> DataFrame:
    """Build a normalized relational table linking a church document to Bible verses.

    Parameters
    ----------
    df : DataFrame
        Source PySpark DataFrame (CCC, Canon, Summa, Church Fathers, etc.).
    content_col : str
        Name of the column containing document text (e.g. "content" for CCC/Canon,
        "contents" for Fathers, "eng" for Summa).
    id_col : str, optional
        Name of the column uniquely identifying document rows (e.g. "id", "fathers_id").
        If None, a sequential row ID is generated via `monotonically_increasing_id()`.
    output_id_col : str, optional
        Name of the document identifier column in the output relational table.
        Defaults to `id_col` (or "document_id" if `id_col` is None).
    document_type : str, optional
        Optional document tag (e.g. "ccc", "canon", "summa", "fathers") added
        as a column to distinguish records in unified multi-document tables.
    abbrev_df : DataFrame, optional
        DataFrame mapping abbreviations (`abbrevs`) to canonical book names (`books`).
        If provided, `raw_book` is mapped to canonical `book`, falling back to `raw_book`.

    Returns
    -------
    DataFrame
        Relational table containing:
        - `[output_id_col]` (e.g. "document_id", "ccc_id", "fathers_id")
        - `document_type` (if provided)
        - `book` (canonical book name, singular)
        - `chapter` (chapter number, singular)
        - `verse` (verse number, singular)
        - `raw_book` (original text match)
    """
    source = df
    if id_col is None:
        source = source.withColumn("__generated_id", monotonically_increasing_id())
        effective_id = "__generated_id"
    else:
        effective_id = id_col

    target_id_col = output_id_col or (id_col if id_col is not None else "document_id")

    exploded = (
        source
        .withColumn("ref", explode(extract_bible_references_udf(col(content_col))))
        .select(
            col(effective_id).alias(target_id_col),
            col("ref.raw_book").alias("raw_book"),
            col("ref.chapter").alias("chapter"),
            col("ref.verse").alias("verse"),
        )
        .filter(col("raw_book").isNotNull() & (col("raw_book") != ""))
    )

    if abbrev_df is not None:
        clean_abbrevs = abbrev_df.dropDuplicates(["abbrevs"])
        joined = exploded.join(clean_abbrevs, exploded.raw_book == clean_abbrevs.abbrevs, how="left")
        exploded = (
            joined
            .withColumn("book", coalesce(col("books"), col("raw_book")))
            .drop("books", "abbrevs")
        )
    else:
        exploded = exploded.withColumn("book", col("raw_book"))

    select_cols = [
        col(target_id_col),
        col("book"),
        col("chapter"),
        col("verse"),
        col("raw_book"),
    ]

    if document_type is not None:
        exploded = exploded.withColumn("document_type", lit(document_type))
        select_cols.insert(1, col("document_type"))

    return exploded.select(*select_cols)

import regex as re
import requests
from bs4 import BeautifulSoup

from ..contents import get_contents
from ..fetch import call


def get_bible_verse(soup, chapter, verse):
    text = soup.find_all(class_=re.compile(f"{chapter}-{verse}$"))

    return get_contents(text, excludes=[("class", "chapternum"), ("class", "versenum")])


def get_bible_chapter(translation, book, chapter, tries=0):
    url = f"https://www.biblegateway.com/passage/?search={book}{chapter}&version={translation}"
    
    response = call(lambda: requests.get(url, timeout=10), url)

    soup = BeautifulSoup(response.text, "html.parser")

    verse_exhausted = False
    verse = 1

    verse_lst, contents_lst, hrefs_lst, linked_content_lst = [], [], [], []

    while not verse_exhausted and (tries <= 5):
        contents, hrefs, linked_content = get_bible_verse(soup, chapter, verse)
        if not contents:
            verse_exhausted = True
            continue

        verse_lst.append(verse)
        contents_lst.append(contents)
        hrefs_lst.append(";".join(hrefs))
        linked_content_lst.append(";".join(linked_content))

        verse += 1

    return [url] * (verse - 1), [book] * (verse - 1), [chapter] * (verse - 1), verse_lst, contents_lst, hrefs_lst, linked_content_lst


def get_bible_book(translation):
    books = []
    chapters_num = []

    url = f"https://www.biblegateway.com/versions/{translation}/#booklist"

    response = call(lambda: requests.get(url, timeout=10), url)

    soup = BeautifulSoup(response.text, "html.parser")
    contents = soup.find_all(attrs={"class": "book-name"})

    if not contents:
        raise ValueError(f"no books found for translation {translation!r} at {url}")

    for content in contents:
        books.append(content.find(string=True, recursive=False).strip())
        chapters_num.append(content.find(attrs={"class": "num-chapters"}).text)

    return books, chapters_num


def get_bible_book_abbrev():
    url = f"https://www.logos.com/bible-book-abbreviations"

    response = requests.get(url, timeout=10)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    dct = {
        "books": [],
        "abbrevs": []
    }

    books = soup.find_all(class_=("builder-column css-qwv7lr", "builder-column css-fi5fmq"))

    for book in books:
        if book.find("h4"):
            abbrevs = book.find_all("li")
            for abbrev in abbrevs:
                if abbrev.text.strip() == "":
                    continue
                if "Most common" in abbrev.text.strip():
                    dct["abbrevs"].append(re.search(r"(?<=:).*", abbrev.text.strip(), re.DOTALL).group().strip().strip("."))
                else:
                    dct["abbrevs"].append(abbrev.text.strip().strip("."))
                dct["books"].append(book.find("h4").text.strip().strip("."))

    return url, dct

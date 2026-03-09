import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus

import feedparser
import requests
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

OVERDRIVE_API = "https://thunder.api.overdrive.com/v2/libraries/brooklyn/media"
BPL_CATALOG_URL = "https://discover.bklynlibrary.org"
BPL_ILS_URL = "https://iii.brooklynpubliclibrary.org"
OVERDRIVE_URL = "https://brooklyn.overdrive.com"
GOODREADS_RSS = "https://www.goodreads.com/review/list_rss/{user_id}?shelf={shelf}"

HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}


def _truncate_to_sentences(text, n=2):
    """Return the first n sentences of text."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    result = " ".join(sentences[:n])
    if len(sentences) > n and not result.endswith((".", "!", "?")):
        result += "."
    return result


def parse_goodreads_rss(user_id, shelf="to-read"):
    """Fetch and parse a Goodreads shelf RSS feed. Returns list of books."""
    url = GOODREADS_RSS.format(user_id=user_id, shelf=shelf)

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception:
        return []

    feed = feedparser.parse(resp.text)
    if not feed.entries:
        return []

    books = []
    for entry in feed.entries:
        title = entry.get("title", "").strip()
        author = entry.get("author_name", "").strip()
        isbn = entry.get("isbn", "").strip()

        cover_url = entry.get("book_large_image_url", "") or entry.get("book_image_url", "")
        if cover_url and "nophoto" in cover_url:
            cover_url = ""

        description = entry.get("book_description", "")
        description = re.sub(r"<[^>]+>", " ", description).strip()
        description = re.sub(r"\s+", " ", description)
        description = _truncate_to_sentences(description, 2)

        books.append({
            "title": title,
            "author": author,
            "isbn": isbn,
            "cover_url": cover_url,
            "goodreads_link": entry.get("link", ""),
            "rating": entry.get("average_rating", ""),
            "num_pages": entry.get("num_pages", ""),
            "description": description,
            "book_id": entry.get("book_id", ""),
        })

    return books


def search_overdrive(title, author):
    """Search BPL's OverDrive collection for ebooks. Returns availability info."""
    query = f"{title} {author}".strip()
    try:
        resp = requests.get(
            OVERDRIVE_API,
            params={"query": query},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return None

    items = data.get("items", [])
    if not items:
        return None

    best = _find_best_match(items, title, author)
    if not best:
        return None

    item_type = best.get("type", {}).get("id", "")
    if item_type == "audiobook":
        return None

    return {
        "found": True,
        "type": "eBook",
        "available": best.get("isAvailable", False),
        "owned_copies": best.get("ownedCopies", 0),
        "available_copies": best.get("availableCopies", 0),
        "holds": best.get("holdsCount", 0),
        "wait_days": best.get("estimatedWaitDays", 0),
        "overdrive_link": f"{OVERDRIVE_URL}/media/{best.get('id', '')}",
        "cover_url": best.get("covers", {}).get("cover150Wide", {}).get("href", ""),
    }


def _find_best_match(items, title, author):
    """Pick the best matching ebook from OverDrive results, skipping audiobooks."""
    title_lower = title.lower()
    author_lower = author.lower()

    for item in items:
        if item.get("type", {}).get("id") == "audiobook":
            continue
        item_title = item.get("title", "").lower()
        item_author = item.get("firstCreatorName", "").lower()
        if _fuzzy_match(title_lower, item_title) and _fuzzy_match(author_lower, item_author):
            return item

    for item in items:
        if item.get("type", {}).get("id") == "audiobook":
            continue
        item_title = item.get("title", "").lower()
        if _fuzzy_match(title_lower, item_title):
            return item

    for item in items:
        if item.get("type", {}).get("id") != "audiobook":
            return item

    return None


def _fuzzy_match(query, target):
    """Simple containment check for matching titles/authors."""
    query_words = set(query.split())
    target_words = set(target.split())
    if not query_words:
        return False
    overlap = query_words & target_words
    return len(overlap) / len(query_words) >= 0.5


def search_bpl_physical(title, author):
    """Search BPL's physical catalog via the legacy ILS. Returns availability info."""
    author_last = author.split()[-1] if author else ""
    query = f"{title} {author_last}".strip()
    encoded = quote_plus(query)
    search_path = (
        f"/search~S1?/X({encoded})&searchscope=1&SORT=D"
        f"/X({encoded})&searchscope=1&SORT=D&SUBKEY=({encoded})"
    )

    for record_num in range(1, 6):
        url = (
            f"{BPL_ILS_URL}{search_path}"
            f"/1%2C50%2C50%2CB/frameset&FF=X({encoded})"
            f"&searchscope=1&SORT=D&{record_num}%2C{record_num}%2C"
        )
        try:
            resp = requests.get(url, headers=HEADERS, timeout=6)
            resp.raise_for_status()
            html = resp.text
        except Exception:
            return None

        if "electronic resource" in html.lower() and record_num < 5:
            continue

        copies = _parse_physical_copies(html)
        if copies:
            available = [c for c in copies if "CHECK SHELVES" in c["status"].upper()]
            return {
                "found": True,
                "total_copies": len(copies),
                "available_copies": len(available),
                "available_locations": [c["location"] for c in available],
                "copies": copies[:6],
            }

    return None


def _parse_physical_copies(html):
    """Extract physical copy info from a BPL ILS record page."""
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL)
    copies = []
    for row in rows:
        upper = row.upper()
        if not any(s in upper for s in ["CHECK SHELVES", "DUE ", "IN TRANSIT", "LIB USE"]):
            continue
        if "ONLINE" in upper:
            continue
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
        cells = [re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ").strip() for c in cells]
        cells = [c for c in cells if c]
        if len(cells) >= 2:
            location = cells[0]
            status = cells[2] if len(cells) >= 3 else cells[1]
            copies.append({"location": location, "status": status})
    return copies


def check_book_availability(book):
    """Check a single book against OverDrive and BPL physical catalog."""
    title = book["title"]
    author = book["author"]

    ebook = search_overdrive(title, author)
    physical = search_bpl_physical(title, author)

    catalog_query = f"{title} {author}".strip().replace(" ", "+")
    catalog_link = f"{BPL_CATALOG_URL}/?search={catalog_query}&catalog=true"

    return {
        **book,
        "ebook": ebook,
        "physical": physical,
        "catalog_link": catalog_link,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/search", methods=["POST"])
def search():
    data = request.get_json()
    user_id = data.get("user_id", "").strip()
    shelf = data.get("shelf", "to-read").strip()

    if not user_id:
        return jsonify({"error": "Please enter your Goodreads user ID."}), 400

    books = parse_goodreads_rss(user_id, shelf)
    if not books:
        return jsonify({"error": "No books found. Check that your shelf is public and the user ID is correct."}), 404

    results = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(check_book_availability, book): book for book in books}
        for future in as_completed(futures):
            results.append(future.result())

    # Preserve original RSS order
    title_order = {b["title"]: i for i, b in enumerate(books)}
    results.sort(key=lambda r: title_order.get(r["title"], 999))

    return jsonify({"books": results})


if __name__ == "__main__":
    app.run(debug=True, port=5001)

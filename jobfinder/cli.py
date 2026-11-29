import argparse
import json
import re
import sys
from dataclasses import dataclass
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://www.arbeitnow.com/api/job-board-api"
USER_AGENT = "JobFinder/1.0 (public job search client)"


@dataclass(frozen=True)
class Listing:
    title: str
    company: str
    location: str
    url: str
    created_at: str
    remote: bool


def fetch_page(page: int) -> dict:
    url = f"{API_URL}?{urlencode({'page': page})}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not retrieve job listings: {error}") from error

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("data"), list)
        or not isinstance(data.get("links", {}), dict)
    ):
        raise RuntimeError("The job listings API returned an unexpected response.")
    return data


def _matches_location(location: str, city: str, state: str) -> bool:
    def normalize(value: str) -> list[str]:
        return re.sub(r"[^\w]+", " ", value.casefold()).split()

    location_words = normalize(location)

    def contains_phrase(phrase: str) -> bool:
        words = normalize(phrase)
        return bool(words) and any(
            location_words[index : index + len(words)] == words
            for index in range(len(location_words) - len(words) + 1)
        )

    if not contains_phrase(city):
        return False
    if not state:
        return True
    return contains_phrase(state)


def search_jobs(city: str, state: str, title: str, limit: int, max_pages: int) -> list[Listing]:
    title_words = title.casefold().split()
    found: list[Listing] = []
    seen_urls: set[str] = set()

    for page_number in range(1, max_pages + 1):
        page = fetch_page(page_number)
        for item in page["data"]:
            if not isinstance(item, dict):
                continue
            job_title = str(item.get("title") or "").strip()
            location = str(item.get("location") or "").strip()
            url = str(item.get("url") or "").strip()
            if (
                not job_title
                or not url
                or url in seen_urls
                or not all(word in job_title.casefold() for word in title_words)
                or not _matches_location(location, city, state)
            ):
                continue
            seen_urls.add(url)
            found.append(
                Listing(
                    title=job_title,
                    company=str(item.get("company_name") or "Unknown company"),
                    location=location,
                    url=url,
                    created_at=str(item.get("created_at") or ""),
                    remote=bool(item.get("remote")),
                )
            )
            if len(found) >= limit:
                return found

        if not page.get("links", {}).get("next"):
            break
    return found


def _clean_text(value: str) -> str:
    return " ".join(unescape(value).split())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Find public job listings by title and city/state."
    )
    parser.add_argument("--city", required=True, help="City to search for")
    parser.add_argument("--state", default="", help="Optional state or region")
    parser.add_argument("--title", required=True, help="Job title or words to match")
    parser.add_argument("--limit", type=int, default=20, help="Maximum results (default: 20)")
    parser.add_argument(
        "--max-pages", type=int, default=5, help="Maximum API pages to check (default: 5)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.city.strip():
        parser.error("--city must not be empty")
    if not args.title.strip():
        parser.error("--title must not be empty")
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.max_pages < 1:
        parser.error("--max-pages must be at least 1")

    try:
        listings = search_jobs(
            args.city.strip(),
            args.state.strip(),
            args.title.strip(),
            args.limit,
            args.max_pages,
        )
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1

    if not listings:
        print("No matching jobs found.")
        return 0

    for index, listing in enumerate(listings, start=1):
        remote_label = " (Remote)" if listing.remote else ""
        print(f"{index}. {listing.title} — {listing.company}")
        print(f"   {listing.location}{remote_label}")
        print(f"   {listing.url}")
        print()
    return 0

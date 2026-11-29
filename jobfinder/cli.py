import argparse
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_URL = "https://www.arbeitnow.com/api/job-board-api"
USAJOBS_API_URL = "https://data.usajobs.gov/api/search"
USER_AGENT = "JobFinder/1.0 (public job search client)"
CACHE_TTL_SECONDS = 3600
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}


@dataclass(frozen=True)
class Listing:
    title: str
    company: str
    location: str
    url: str
    created_at: str
    remote: bool
    source: str = "Arbeitnow"


def _request_json(url: str, headers: dict[str, str], source: str) -> dict:
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as error:
        if error.code == 429:
            retry_after = error.headers.get("Retry-After") if error.headers else None
            retry_message = f" Retry-After: {retry_after}." if retry_after else ""
            advice = (
                " Reduce --max-pages or wait before searching again."
                if source == "Arbeitnow"
                else " Wait before searching again."
            )
            raise RuntimeError(
                f"{source} rate limit reached (HTTP 429). No automatic retry was made."
                f"{retry_message}{advice}"
            ) from error
        raise RuntimeError(f"Could not retrieve job listings: {error}") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Could not retrieve job listings: {error}") from error

    if not isinstance(data, dict):
        raise RuntimeError("The job listings API returned an unexpected response.")
    return data


def _cache_path(page: int) -> Path:
    cache_root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache_root / "jobfinder" / f"arbeitnow-page-{page}.json"


def fetch_page(page: int) -> dict:
    cache_path = _cache_path(page)
    if cache_path.exists() and time.time() - cache_path.stat().st_mtime < CACHE_TTL_SECONDS:
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError(f"Could not read cached job listings at {cache_path}: {error}") from error
        if not isinstance(data, dict):
            raise RuntimeError(f"Cached job listings at {cache_path} have an unexpected format.")
        if not isinstance(data.get("data"), list) or not isinstance(data.get("links"), dict):
            raise RuntimeError(f"Cached job listings at {cache_path} have an unexpected format.")
        return data

    url = f"{API_URL}?{urlencode({'page': page})}"
    data = _request_json(
        url, {"Accept": "application/json", "User-Agent": USER_AGENT}, "Arbeitnow"
    )
    if not isinstance(data.get("data"), list) or not isinstance(data.get("links"), dict):
        raise RuntimeError("Arbeitnow returned an unexpected response.")
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=cache_path.parent, delete=False
        ) as cache_file:
            json.dump(data, cache_file)
            temporary_path = Path(cache_file.name)
        os.replace(temporary_path, cache_path)
    except OSError as error:
        raise RuntimeError(f"Could not cache job listings at {cache_path}: {error}") from error
    return data


def fetch_usajobs(
    city: str, state: str, title: str, limit: int, email: str, api_key: str
) -> list[Listing]:
    state_name = STATE_NAMES.get(state.upper(), state) if state else ""
    location = f"{city}, {state_name}" if state_name else city
    params = urlencode(
        {"PositionTitle": title, "LocationName": location, "ResultsPerPage": min(limit, 500)}
    )
    data = _request_json(
        f"{USAJOBS_API_URL}?{params}",
        {
            "Accept": "application/json",
            "Host": "data.usajobs.gov",
            "User-Agent": email,
            "Authorization-Key": api_key,
        },
        "USAJOBS",
    )
    search_result = data.get("SearchResult")
    results = (
        search_result.get("SearchResultItems")
        if isinstance(search_result, dict)
        else None
    )
    if not isinstance(results, list):
        raise RuntimeError("USAJOBS returned an unexpected search response.")

    listings = []
    for result in results:
        descriptor = result.get("MatchedObjectDescriptor", {}) if isinstance(result, dict) else {}
        if not isinstance(descriptor, dict):
            continue
        url = str(descriptor.get("PositionURI") or "").strip()
        job_title = str(descriptor.get("PositionTitle") or "").strip()
        if not url or not job_title:
            continue
        listings.append(
            Listing(
                title=job_title,
                company=str(descriptor.get("OrganizationName") or "U.S. Government"),
                location=str(descriptor.get("PositionLocationDisplay") or location),
                url=url,
                created_at=str(descriptor.get("PublicationStartDate") or ""),
                remote=False,
                source="USAJOBS",
            )
        )
    return listings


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


def search_jobs(
    city: str,
    state: str,
    title: str,
    limit: int,
    max_pages: int,
    usajobs_email: str = "",
    usajobs_api_key: str = "",
) -> list[Listing]:
    title_words = title.casefold().split()
    found: list[Listing] = []
    seen_urls: set[str] = set()

    if usajobs_email and usajobs_api_key:
        for listing in fetch_usajobs(city, state, title, limit, usajobs_email, usajobs_api_key):
            if listing.url not in seen_urls:
                found.append(listing)
                seen_urls.add(listing.url)
                if len(found) >= limit:
                    return found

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
                    source="Arbeitnow",
                )
            )
            if len(found) >= limit:
                return found

        if not page.get("links", {}).get("next"):
            break
    return found


def platform_search_links(city: str, state: str, title: str) -> dict[str, str]:
    location = ", ".join(part for part in (city, state) if part)
    return {
        "Indeed": "https://www.indeed.com/jobs?" + urlencode({"q": title, "l": location}),
        "Glassdoor": "https://www.glassdoor.com/Job/jobs.htm?"
        + urlencode({"sc.keyword": title, "locT": "C", "locName": location}),
        "ZipRecruiter": "https://www.ziprecruiter.com/jobs-search?"
        + urlencode({"search": title, "location": location}),
    }


def print_platform_search_links(city: str, state: str, title: str) -> None:
    print("Search these platforms directly:")
    for platform, url in platform_search_links(city, state, title).items():
        print(f"  {platform}: {url}")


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
    usajobs_email = os.getenv("USAJOBS_EMAIL", "").strip()
    usajobs_api_key = os.getenv("USAJOBS_API_KEY", "").strip()
    if bool(usajobs_email) != bool(usajobs_api_key):
        parser.error("Set both USAJOBS_EMAIL and USAJOBS_API_KEY, or leave both unset.")

    try:
        listings = search_jobs(
            args.city.strip(),
            args.state.strip(),
            args.title.strip(),
            args.limit,
            args.max_pages,
            usajobs_email,
            usajobs_api_key,
        )
    except RuntimeError as error:
        print(error, file=sys.stderr)
        print_platform_search_links(args.city, args.state, args.title)
        return 1

    if listings:
        for index, listing in enumerate(listings, start=1):
            remote_label = " (Remote)" if listing.remote else ""
            print(f"{index}. {listing.title} — {listing.company}")
            print(f"   {listing.location}{remote_label}")
            print(f"   Source: {listing.source}")
            print(f"   {listing.url}")
            print()
    else:
        print("No matching jobs found from the configured listing APIs.")

    if not usajobs_api_key:
        print("For U.S. federal listings, configure a USAJOBS API key and email.")
    print_platform_search_links(args.city, args.state, args.title)
    return 0

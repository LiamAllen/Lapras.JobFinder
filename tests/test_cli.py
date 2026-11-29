import tempfile
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from jobfinder.cli import (
    Listing,
    _matches_location,
    fetch_page,
    fetch_usajobs,
    main,
    platform_search_links,
    search_jobs,
    _request_json,
)


class LocationMatchingTests(unittest.TestCase):
    def test_city_matching_is_case_insensitive(self):
        self.assertTrue(_matches_location("New York, NY", "new york", ""))

    def test_state_is_required_when_given(self):
        self.assertTrue(_matches_location("Austin, TX", "Austin", "TX"))
        self.assertFalse(_matches_location("Austin", "Austin", "TX"))
        self.assertFalse(_matches_location("Austin, CA", "Austin", "TX"))
        self.assertFalse(_matches_location("Austin", "Austin", "IN"))

    def test_city_must_match_as_a_phrase(self):
        self.assertFalse(_matches_location("York, PA", "New York", ""))


class SearchTests(unittest.TestCase):
    @patch("jobfinder.cli.fetch_page")
    def test_filters_title_and_location_and_stops_at_limit(self, fetch_page):
        fetch_page.return_value = {
            "data": [
                {
                    "title": "Senior Python Developer",
                    "company_name": "Example Co",
                    "location": "Austin, TX",
                    "url": "https://example.com/1",
                    "created_at": "2026-01-01",
                    "remote": False,
                },
                {
                    "title": "Python Developer",
                    "company_name": "Other City Co",
                    "location": "Dallas, TX",
                    "url": "https://example.com/2",
                },
            ],
            "links": {"next": "next-page"},
        }

        results = search_jobs("Austin", "TX", "python developer", 1, 5)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].company, "Example Co")
        fetch_page.assert_called_once_with(1)

    @patch("jobfinder.cli._request_json")
    def test_usajobs_uses_full_state_name_and_maps_results(self, request_json):
        request_json.return_value = {
            "SearchResult": {
                "SearchResultItems": [
                    {
                        "MatchedObjectDescriptor": {
                            "PositionTitle": "Data Analyst",
                            "OrganizationName": "Example Agency",
                            "PositionLocationDisplay": "Austin, Texas",
                            "PositionURI": "https://www.usajobs.gov/job/123",
                            "PublicationStartDate": "2026-01-01",
                        }
                    }
                ]
            }
        }

        results = fetch_usajobs("Austin", "TX", "Data Analyst", 10, "test@example.com", "secret")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "USAJOBS")
        self.assertEqual(results[0].company, "Example Agency")
        request_url, headers, source = request_json.call_args.args
        self.assertEqual(parse_qs(urlparse(request_url).query)["LocationName"], ["Austin, Texas"])
        self.assertEqual(headers["Authorization-Key"], "secret")
        self.assertEqual(headers["User-Agent"], "test@example.com")
        self.assertEqual(source, "USAJOBS")

    def test_api_rate_limit_message_includes_retry_after(self):
        error = HTTPError(
            "https://example.com", 429, "Too Many Requests", {"Retry-After": "60"}, None
        )
        with patch("jobfinder.cli.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, r"Arbeitnow rate limit.*Retry-After: 60"):
                _request_json("https://example.com", {}, "Arbeitnow")

    @patch("jobfinder.cli.search_jobs", side_effect=RuntimeError("rate limited"))
    def test_api_error_still_prints_platform_links(self, search_jobs_mock):
        with patch("builtins.print") as print_mock:
            with patch("sys.stderr"):
                result = main(
                    ["--city", "Oklahoma City", "--state", "OK", "--title", "Developer"]
                )
        self.assertEqual(result, 1)
        self.assertTrue(any("Indeed:" in str(call) for call in print_mock.call_args_list))

    def test_successful_pages_are_cached_for_one_hour(self):
        page = {"data": [], "links": {"next": None}}
        with tempfile.TemporaryDirectory() as cache_dir:
            with patch.dict("os.environ", {"XDG_CACHE_HOME": cache_dir}):
                with patch("jobfinder.cli._request_json", return_value=page) as request_json:
                    self.assertEqual(fetch_page(1), page)
                    self.assertEqual(fetch_page(1), page)
        request_json.assert_called_once()

    def test_platform_links_include_title_and_location(self):
        links = platform_search_links("Austin", "TX", "Data Analyst")

        self.assertEqual(set(links), {"Indeed", "Glassdoor", "ZipRecruiter"})
        for url in links.values():
            query = parse_qs(urlparse(url).query)
            self.assertIn("Austin, TX", str(query))
            self.assertIn("Data Analyst", str(query))

    @patch("jobfinder.cli.search_jobs")
    def test_cli_reports_no_results(self, search_jobs_mock):
        search_jobs_mock.return_value = []
        with patch("builtins.print") as print_mock:
            result = main(["--city", "Austin", "--state", "TX", "--title", "Engineer"])
        self.assertEqual(result, 0)
        self.assertIn(
            unittest.mock.call("No matching jobs found from the configured listing APIs."),
            print_mock.call_args_list,
        )


if __name__ == "__main__":
    unittest.main()

# JobFinder

A command-line job search that finds listings by job title and city/state using
the public [Arbeitnow Job Board API](https://www.arbeitnow.com/blog/job-board-api)
and, when configured, the official [USAJOBS API](https://developer.usajobs.gov/).
No third-party Python packages are required.

## Setup

Python 3.10 or newer is required. Create and activate a virtual environment,
then install the project's requirements into it:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate`.

## Search

```bash
python -m jobfinder --city Berlin --title "Python developer"
python -m jobfinder --city Austin --state TX --title "Data analyst" --limit 10
```

Arbeitnow is searched without credentials and primarily covers European and
remote listings. To include U.S. federal jobs, request a key from
[USAJOBS](https://developer.usajobs.gov/APIRequest/) and set both credentials
before running a search:

```bash
export USAJOBS_EMAIL="the email used for your USAJOBS API key"
export USAJOBS_API_KEY="your API key"
python -m jobfinder --city Austin --state TX --title "Data analyst"
```

The app also prints direct search links for Indeed, Glassdoor, and ZipRecruiter.
It does not scrape those sites: their job-search data is not available through
an open, unauthenticated API, and automated page scraping may violate their
terms or be blocked. Use the sites' own search pages, or configure an authorized
partner API if you have access.

The application checks up to five pages of recent listings by default. Increase
or reduce this with `--max-pages`. The API returns at most 300 listings per
page. Searches match all title words, and match the requested city and (when
provided) state against the listing's location. USAJOBS searches use the
requested city and state directly; state abbreviations such as `TX` are accepted.
Arbeitnow may not have U.S. city/state listings.

Arbeitnow's public API is rate-limited. Successfully fetched pages are cached
locally for one hour (`$XDG_CACHE_HOME/jobfinder`, or `~/.cache/jobfinder`),
so repeated searches reuse them. If the API returns HTTP 429, the app does not
retry automatically; follow its `Retry-After` header and reduce `--max-pages`
to limit requests. Platform search links are still printed if an API request
fails.

## Tests

```bash
python -m unittest discover -s tests -v
```

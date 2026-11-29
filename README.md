# JobFinder

A command-line job search that finds listings by job title and city/state using
the public [Arbeitnow Job Board API](https://www.arbeitnow.com/blog/job-board-api).
No API key or third-party Python packages are required. The source currently
primarily covers European and remote listings; it may not have results for every
US city.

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

The application checks up to five pages of recent listings by default. Increase
or reduce this with `--max-pages`. The API returns at most 300 listings per
page. Searches match all title words, and match the requested city and (when
provided) state against the listing's location. Listings that do not include a
state in their location are excluded when a state is specified.

The source API is public and rate-limited; searches are made only when you run
the command. Results include direct links to the original listings.

## Tests

```bash
python -m unittest discover -s tests -v
```

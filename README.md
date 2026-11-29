# SCU Study Hub

A tutoring and study group platform for Santa Clara University students, built with Python and Flask.

- **Students** pick courses (searching or filtering by major), book a tutor's open time, or create and join study groups.
- **Tutors** choose the courses they teach and publish available time slots, optionally repeating weekly.
- **Shared files.** PDFs and images of up to 5 MB, such as notes, a practice exam or a study guide. A file can be attached when a tutor adds time slots, a student books one, or a student creates a study group, and changed later from the Tutor dashboard or My schedule.
  - A tutoring session has two files. The tutor's file stays with the time slot, and the student's file stays with the booking. Each person can add, replace or remove only their own file. The session's tutor and student can open both.
  - A student can't open the tutor's file until they book the slot. If they cancel, their own file is deleted, and the tutor's file stays for the next student.
  - A study group has one file. Only the student who created the group can add, replace or remove it, and every member can open it.
- **Tutors can also be students.** A tutor can add student access to their account and switch between the two views, using the same email and password.
- **Course and major data** is read by the server from the public [SCU Undergraduate Bulletin](https://www.scu.edu/bulletin/undergraduate/).

## Run it

Requires Python 3.11 or newer and a PostgreSQL database (such as one on [Neon](https://neon.tech)).

Put the connection strings in a `.env` file in the project folder. It is listed in `.gitignore`, so it stays on your machine:

```sh
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
TEST_DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
ATTACHMENTS_BUCKET=scu-study-tutor-groups-attachments
```

```sh
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # http://localhost:8000
```

The app stops with a message if `DATABASE_URL` is not set, and creates any missing tables and columns when it starts. On a server, set `DATABASE_URL` in the host's environment settings instead of a `.env` file.

Shared files are kept in the private Cloud Storage bucket named by `ATTACHMENTS_BUCKET`. To use it from your laptop, sign in once with `gcloud auth application-default login` using an account that can read and write the bucket. Without `ATTACHMENTS_BUCKET`, file sharing is switched off and the rest of the app works as before.

Run the tests with `python -m pytest tests`. They read only `TEST_DATABASE_URL`, never `DATABASE_URL`. They empty every table in that database before each test, so it must be a separate database used only for testing. The tests refuse to start if both variables name the same database. Without `TEST_DATABASE_URL`, the database tests are skipped. They use Flask's test client, so no server or browser is needed.

On GitHub, [.github/workflows/tests.yml](.github/workflows/tests.yml) runs the tests on every pull request and every push to `main`. The test job starts its own PostgreSQL database and points `TEST_DATABASE_URL` at it. It uses no secrets, so it never reaches the Neon databases.

After a push to `main` whose tests pass, a second job deploys the app to Cloud Run (`scu-study-tutor-groups` in `us-west1`) with `gcloud run deploy --source .`. It signs in with the service account key in the GitHub secret `GCP_CREDENTIALS`, which it writes outside the repository checkout and deletes after signing in. Pull requests never deploy.

If the database has no course list yet, the server crawls the bulletin in the background, which takes about 25 minutes. The course list fills in as it goes.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Flask application and all routes |
| `Procfile` | How Cloud Run starts the app: `gunicorn "app:create_app()"` |
| `db.py` | PostgreSQL schema and connections |
| `auth.py` | Passwords, sessions, login rate limiting |
| `attachments.py` | Checking shared files and keeping them in Cloud Storage |
| `crawler/` | Bulletin crawler and parser |
| `templates/`, `static/` | The web pages |
| `tests/` | Test suite |

## Bulletin crawler

The rules live in [crawler/polite_fetcher.py](crawler/polite_fetcher.py):

- **robots.txt** is read first on every run and checked before each request, redirects included. If it can't be read, the crawl stops.
- **User-Agent** identifies the program as `SCUStudyHub-BulletinCrawler/1.0`. Set `CRAWLER_CONTACT` to add contact details.
- **Rate**: at most one request every 20 seconds across the whole crawl. Configuration can't go faster than one every 15 seconds, and a larger `Crawl-delay` in robots.txt is honored.
- **Backing off**: an HTTP 429 or 503 ends the run immediately.
- **Reuse**: pages are cached in `data/cache`, reused for 7 days, and revalidated with conditional requests after that. A lock file allows only one crawl at a time.

| Command | What it does |
| --- | --- |
| `flask crawl` | Crawls now, then updates the database |
| `flask import-catalog` | Rebuilds the catalog from cached pages with no network requests |

The server re-crawls every 30 days (`BULLETIN_REFRESH_DAYS`). Set `BULLETIN_AUTO_CRAWL=0` to turn that off.

Most bulletin sections don't state a subject code, so it's inferred from how each page refers to its own courses. Corrections go in [crawler/section_subjects.py](crawler/section_subjects.py).

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | required | PostgreSQL connection string |
| `TEST_DATABASE_URL` | none | Separate database for the tests, emptied before each test |
| `ATTACHMENTS_BUCKET` | none | Private Cloud Storage bucket for shared files; sharing is off without it |
| `PORT` | `8000` | HTTP port |
| `DATA_DIR` | `./data` | Bulletin page cache and crawl lock |
| `SECURE_COOKIES` | off | `1` marks session cookies `Secure` (requires HTTPS) |

## AI Features

### Overview

Smart Match lets logged-in students describe what they need and finds matching tutor availability or study groups from the app's database. Session Prep lets logged-in students and tutors paste course topics and request a study guide for a selected session length. Anthropic interprets or organizes the submitted text; the app's database, not the AI, supplies Smart Match results. The AI can still misunderstand text, so check the details it returns.

### Smart Match

1. A student describes the course or topic they need help with and when they are available.
2. The AI extracts structured details: a course hint, topic, weekdays, time of day, and whether they want a tutor, a study group, or either.
3. The app searches its PostgreSQL database for real, upcoming, open tutor slots and study groups that have space. It filters by the requested course, day, time, and type.
4. The page shows what the AI understood alongside the database results, or a no-matches message.

The AI only interprets the request; it does not select or invent tutors or groups. Tutor names, group details, courses, and times come from matching database records. Course hints are matched partially and without case sensitivity against course codes and titles; course descriptions and the extracted topic are not used as filters. Days and time-of-day are checked using Pacific Time.

### Session Prep

Students and tutors can paste a syllabus excerpt or topic list and choose a 30-, 60-, or 90-minute session. The AI is asked to use only those topics and return a summary, 3–5 key concepts, a timed agenda, and 3 practice questions. The app checks the response structure and that agenda minutes add up to the selected session length. The requested 2–3 sentence summary is checked for non-empty text, but its sentence count is not enforced.

Both Session Prep tools are styled as AI chat boxes.

### Find the right help (Session Prep)

Below the study guide, students can describe in plain language what they are struggling with and when they are free, for example "I'm falling behind on SQL joins and need someone free Thursday evenings."

1. The app loads up to 100 upcoming open tutor slots from PostgreSQL. Booked or cancelled slots, and the student's own slots, are left out. Each slot carries the tutor's name, the courses they teach, the time in Pacific Time, the location, and the tutor's message.
2. The student's text and that list go to Claude in one request, with today's date. Claude must reply in a fixed JSON shape (structured outputs): the id of the one slot that fits best, or `null` when none fits, plus a short reason written to the student.
3. The app checks that the id is one of the slots it sent, then shows the reason and the suggested slot below the chat box.
4. The suggestion's **Book** button opens the regular booking form. Nothing is ever booked automatically.

When there are no open slots, the app answers without calling Claude, and the request isn't counted toward the hourly limit.

**Seeing the messages sent to and from Claude:** with `AI_DEBUG=1`, the page shows a "Debug: messages sent to and from Claude" panel under each answer, and the server logs the same exchange. The panel shows the model and settings, the system prompt, the user message with the slot list, and Claude's raw reply, stop reason and token usage. It appears even when Claude's reply can't be used. `AI_DEBUG` defaults to on when running locally and off on Cloud Run; set `AI_DEBUG=0` or `AI_DEBUG=1` to choose explicitly.

### Safety and cost controls

- Smart Match and Find the right help input is limited to **500 characters**; Session Prep study guide input is limited to **5,000 characters**. All limits are enforced by the server.
- Each logged-in user can make **10 AI requests per rolling hour**, shared by Smart Match and both Session Prep tools. The count is stored in PostgreSQL in `ai_request_log`; a database lock keeps concurrent Cloud Run instances coordinated. Calls that fail with an AI error are not counted, and the limit message includes when to try again.
- AI requests have a **20-second timeout**. Smart Match parsing has a **256-token** output limit; the Session Prep study guide and slot pick each have a **2,048-token** limit.
- AI and user text is inserted into the page as text, not interpreted as HTML. Routes return friendly errors for AI failures and invalid requests.
- Smart Match and Find the right help are restricted to logged-in students. The Session Prep study guide is restricted to logged-in students and tutors.
- `db.py` defines `ai_request_log` alongside the other tables. The app creates missing tables at startup when it can connect to the database.

### Architecture and request flow

| File | Responsibility |
| --- | --- |
| `ai_helper.py` | Calls Anthropic, parses Smart Match requests, validates study guides, and runs `find_matches` against the database. The project does not have a separate `matching.py` file. |
| `app.py` | Provides the Smart Match and Session Prep routes, authentication and role checks, input limits, and shared hourly rate limiting. |
| `auth.py` | Provides the login sessions and role information used by the routes. |
| `db.py` | Connects to PostgreSQL with psycopg, defines the schema including `ai_request_log`, and creates missing tables at startup. |
| `templates/index.html` | Supplies the shared page shell. |
| `static/app.js` and `static/styles.css` | Render the AI pages, results, and navigation, and apply the site's styling. |

```text
Smart Match: student text -> app.py auth/limits -> ai_helper.py parses request
             -> ai_helper.py searches PostgreSQL -> matches shown in the page

Session Prep: pasted topics + session length -> app.py auth/limits
              -> ai_helper.py requests and validates a guide -> guide shown in the page

Find the right help: student text -> app.py auth/limits -> open slots from PostgreSQL
                     -> ai_helper.py asks Claude to pick one -> suggestion + Book button in the page

Successful requests from either flow -> PostgreSQL ai_request_log
```

### Local setup

**`DATABASE_URL` is required to run the app; AI features also require `ANTHROPIC_API_KEY`.** For local use, create a `.env` file in the project root and set those variables there; `python-dotenv` loads it. `.env` is listed in `.gitignore`, so do not commit it. Never put real keys, passwords, or connection strings in the README or source control.

### Tests

Run the suite with `python -m pytest tests`. Tests that use the database need `TEST_DATABASE_URL` pointing to a separate test PostgreSQL database; the test setup empties its tables before each test. Those database-backed tests are skipped when `TEST_DATABASE_URL` is not set. The AI helper tests mock the Anthropic calls, so they do not need a real API key. GitHub Actions runs the suite against a temporary PostgreSQL service.

### Deployment and privacy

The GitHub workflow deploys the app to Cloud Run after tests pass on a push to `main`. It uses the GitHub Actions secret `GCP_CREDENTIALS` to authenticate the deployment. The code expects the runtime `ANTHROPIC_API_KEY` environment variable. The workflow does not show that variable being bound from Google Secret Manager, so the deployed service's Secret Manager configuration needs to be checked separately. The project documentation refers to Neon PostgreSQL; the app itself uses psycopg and connects to the PostgreSQL server named by `DATABASE_URL`, so the code alone cannot confirm which provider a deployed URL uses.

Text submitted to Smart Match or Session Prep is sent to the Anthropic API. Users should not include personal or sensitive information in that text.

### Known AI limitations and possible next steps

- Smart Match currently searches by course code and title, not course descriptions. Although the AI extracts a topic, matching does not currently filter on it.
- Session Prep accepts pasted text only; there is no PDF upload or syllabus import for these AI features.
- Prompts ask the AI not to invent information, and the app validates response formats, but these checks cannot guarantee that the AI's interpretation or study suggestions are correct.
- A future improvement could add topic-aware matching or document text extraction, while still using the database as the source of actual tutor and group listings.

## Known limits

- Signup requires an `@scu.edu` address, but no confirmation email is sent, so ownership of the address isn't verified.
- Only the undergraduate bulletin is covered. Graduate bulletins are published separately.
- There are no email notifications. Students and tutors see changes on their schedule pages.
- `python app.py` uses Flask's development server, which suits local use and demos. Use a production WSGI server for real deployment.

## Changelog

### 2026-11-11 — Login landing page

- Updated `static/app.js` so an unqualified visit to `/` shows the login page, and successful login or signup opens the main page at `/home`. Logout returns to `/`.
- Added `/home` as an alias for the Flask app page in `app.py` and updated the brand and “Find help” links to use it; the existing `#/` main-page route remains supported.
- Updated `templates/index.html` and the relevant in-app links for `/home`; added route coverage in `tests/test_api.py`.

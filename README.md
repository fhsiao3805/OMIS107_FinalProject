# SCU Study Hub

A tutoring and study group platform for Santa Clara University students, built with Python and Flask.

**Live site:** https://scu-study-tutor-groups-524477207299.us-west1.run.app

## The Problem

SCU students who need help with a course does not have a single place to communicate with tutors or other students. Other tutoring organizations on campus do not cover all courses, and study groups are not widely available to all students. 

SCU Study Hub is a website that allows all students and tutors to communicate with one another on one single platform. Students can look up any undergraduate course, see which tutors teach it and when they are free, and book a session or join a study group. The app makes sure every booking is real: no double-booked slots, no overlapping commitments, and no groups over capacity.

## Features

- **Students** pick courses (searching or filtering by major), book a tutor's open time, or create and join study groups.
- **Tutors** choose the courses they teach and publish available time slots, optionally repeating weekly.
- **Messages.** A tutor can leave a message on each time slot, a student can add a note when booking, and study group members can each leave a message for the group. Each person can edit only their own message.
- **Shared files.** PDFs and images of up to 5 MB, such as notes, a practice exam or a study guide. A file can be attached when a tutor adds time slots, a student books one, or a student creates a study group, and changed later from the Tutor dashboard or My schedule.
  - A tutoring session has two files. The tutor's file stays with the time slot, and the student's file stays with the booking. Each person can add, replace or remove only their own file. The session's tutor and student can open both.
  - A student can't open the tutor's file until they book the slot. If they cancel, their own file is deleted, and the tutor's file stays for the next student.
  - A study group has one file. Only the student who created the group can add, replace or remove it, and every member can open it.
- **Smart Match** (AI). A student describes what they need in plain language, and the app finds matching open tutor slots and study groups.
- **Session Prep** (AI). Students and tutors paste course topics and get a study guide for a 30-, 60- or 90-minute session.
- **Course and major data** is read by the server from the public [SCU Undergraduate Bulletin](https://www.scu.edu/bulletin/undergraduate/).

## Roles

| Role | Can do |
| --- | --- |
| Visitor (not logged in) | Sees the login and signup page. The course, major and open-availability lists can be read without logging in; everything else needs a session. |
| Student | Search courses, book and cancel tutor slots, create, join, leave and cancel study groups, attach files, use Smart Match and Session Prep. |
| Tutor | Choose the courses they teach, publish and remove time slots, attach a file and message to each slot, see who booked, use Session Prep. |
| Tutor with student access | A tutor who also adds student access, with the same email and password, and switches between the two views. Each view has only that role's permissions, and they can't book their own slots. |

Signup requires an `@scu.edu` email address.

## Workflows

**Student books a tutor**
1. Sign up or log in, then open *Find help*.
2. Search for a course or filter by major. Each course lists the tutors who teach it and their open times.
3. Pick a slot, optionally add a note and a file, and book it.
4. The session appears on *My schedule*, where the student can edit the note, change their file, open the tutor's file or cancel.

**Tutor offers sessions**
1. Sign up as a tutor and choose the courses taught on the *Tutor dashboard*.
2. Add a time slot with a location, an optional message and file, and optionally repeat it weekly for up to 12 weeks.
3. When a student books, the dashboard shows the student's name, email, course, note and file.
4. Removing an unbooked slot deletes it. Removing a booked slot keeps it on the student's schedule, marked cancelled.

**Student runs a study group**
1. Create a group for a course with a topic, time, location, size (2–30) and an optional file.
2. Other students find it under the course and join until it's full.
3. Members can leave. The creator can cancel the group, which removes it for everyone.

**Student uses Smart Match**
1. On *Smart Match*, describe the need and availability, for example "I need help with understanding what linear regression models do and need someone free Thursday evenings."
2. Below the chat box, the app lists matching open tutor slots and study groups. Slots and groups that fall in the student's free times come first, marked *Fits when you are free*.
3. Each slot has a **Book** button that opens the normal booking form, and each group a **Join** button. Nothing is booked or joined until the student presses one and confirms.

## Architecture

```text
Browser (templates/index.html, static/app.js, static/styles.css)
   │  JSON over HTTPS, session cookie
   ▼
Flask app on Google Cloud Run (app.py, auth.py, attachments.py, ai_helper.py)
   ├── PostgreSQL on Neon (db.py): users, sessions, courses, majors, slots, bookings, groups, AI request log
   ├── Google Cloud Storage: private bucket for shared files
   ├── Anthropic API: Smart Match and Session Prep
   └── SCU Undergraduate Bulletin: crawled into the course and major tables (crawler/)
```

The browser loads one page shell and `static/app.js` draws every screen, calling the Flask API under `/api`. All rules are enforced on the server; the page only shows what the API returns.

| Path | Purpose |
| --- | --- |
| `app.py` | Flask application and all routes |
| `Procfile` | How Cloud Run starts the app: `gunicorn "app:create_app()"` |
| `db.py` | PostgreSQL schema, connections and the write lock |
| `auth.py` | Passwords, sessions, login rate limiting |
| `attachments.py` | Checking shared files and keeping them in Cloud Storage |
| `ai_helper.py` | Calls to Claude and checks on its replies |
| `crawler/` | Bulletin crawler and parser |
| `templates/`, `static/` | The web pages |
| `tests/` | Test suite |

### Back-end logic: what happens when a student books a slot

`POST /api/slots/<id>/book` ([app.py](app.py), `book_slot`):

1. **Who is asking.** Before every API request, the session cookie is hashed and looked up in the `sessions` table to load the user and their current view. With no valid session the route returns 401. If the user isn't in the student view it returns 403.
2. **Checking the input.** The course id must be a positive number and the note at most 500 characters. A file, if attached, is checked separately (see step 5).
3. **One writer at a time.** The rest runs in one database transaction that first takes a PostgreSQL advisory lock (`db.transaction`). Writes take turns, so two students clicking *Book* at the same moment can't both pass the checks.
4. **The checks**, each with its own error:
   - the slot exists, hasn't been cancelled, and hasn't started (404);
   - it isn't the student's own slot, for a tutor using the student view (400);
   - the tutor teaches the chosen course (400);
   - nobody has booked it yet (409). The `bookings.slot_id` column is also `UNIQUE`, as a second guard;
   - the time doesn't overlap the student's other bookings, study groups or their own tutoring slots (409).
   
   If all pass, a row is added to `bookings` and the transaction commits.
5. **The file.** After the booking is saved, an attached file is checked by its first bytes (PDF, PNG, JPEG, GIF or WebP, whatever its name says), limited to 5 MB, and stored in the private bucket under a key tied to the booking. If storage fails, the booking stays and the response says the file wasn't attached.
6. **What everyone sees.** The response is `201`. The slot no longer appears to other students, the student's *My schedule* (`GET /api/me/schedule`) lists it, and the tutor's dashboard (`GET /api/tutor/slots`) shows the student's name, email, course, note and file.

Other writes follow the same pattern. Joining a study group checks, under the same lock, that the group hasn't started, the student isn't already a member, it isn't full, and the time is free. Adding weekly slots checks every week for overlaps, and saves all of them or none.

### Course catalog

The course and major lists come from the SCU Undergraduate Bulletin. The crawler fetches about 75 pages, parses course headings, infers each section's subject code, and links majors to their courses. Pages are cached, so the catalog can be rebuilt without going back to the site. See [Bulletin crawler](#bulletin-crawler).

## Run it locally

Requires Python 3.11 or newer and a PostgreSQL database (such as one on [Neon](https://neon.tech)).

Put the settings in a `.env` file in the project folder. It is listed in `.gitignore`, so it stays on your machine. Never put real keys, passwords or connection strings in the README or in source control. These are placeholders:

```sh
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require
TEST_DATABASE_URL=postgresql://USER:PASSWORD@HOST/TEST_DBNAME?sslmode=require
ATTACHMENTS_BUCKET=your-bucket-name
ANTHROPIC_API_KEY=your-anthropic-api-key
```

```sh
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # http://localhost:8000
```

The app stops with a message if `DATABASE_URL` is not set, and creates any missing tables and columns when it starts.

Shared files are kept in the private Cloud Storage bucket named by `ATTACHMENTS_BUCKET`. To use it from your laptop, sign in once with `gcloud auth application-default login` using an account that can read and write the bucket. Without `ATTACHMENTS_BUCKET`, file sharing is switched off and the rest of the app works as before.

Without `ANTHROPIC_API_KEY`, Smart Match and Session Prep return an error and the rest of the app works.

When started with `python app.py` and the database has no course list yet, the server crawls the bulletin in the background, which takes about 25 minutes. The course list fills in as it goes. You can also run `flask crawl` yourself.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | required | PostgreSQL connection string |
| `TEST_DATABASE_URL` | none | Separate database for the tests, emptied before each test |
| `ATTACHMENTS_BUCKET` | none | Private Cloud Storage bucket for shared files; sharing is off without it |
| `ANTHROPIC_API_KEY` | none | Needed for Smart Match and Session Prep |
| `AI_DEBUG` | on locally, off on Cloud Run | `1` shows the messages sent to and from Claude under each AI answer |
| `SECURE_COOKIES` | off | `1` marks session cookies `Secure` (requires HTTPS) |
| `PORT` | `8000` | HTTP port |
| `DATA_DIR` | `./data` | Bulletin page cache and crawl lock |
| `BULLETIN_AUTO_CRAWL` | on | `0` turns off the background crawl under `python app.py` |
| `BULLETIN_REFRESH_DAYS` | `30` | How old the last complete crawl can be before the background crawl runs again |
| `CRAWLER_CONTACT` | none | Contact details added to the crawler's User-Agent |

## Deployment

The app runs on Google Cloud Run as the service `scu-study-tutor-groups` in `us-west1`, at https://scu-study-tutor-groups-524477207299.us-west1.run.app.

- [.github/workflows/tests.yml](.github/workflows/tests.yml) runs the tests on every pull request and every push to `main`.
- After a push to `main` whose tests pass, a second job deploys with `gcloud run deploy --source .`. It signs in with the service account key in the GitHub secret `GCP_CREDENTIALS`, which it writes outside the repository checkout and deletes after signing in. Pull requests never deploy.
- Cloud Run builds the app and starts it with the [Procfile](Procfile): gunicorn, one worker with 8 threads.
- On the service, `DATABASE_URL` and `ANTHROPIC_API_KEY` come from Google Secret Manager. `ATTACHMENTS_BUCKET` and `SECURE_COOKIES=1` are plain environment variables. The database is PostgreSQL on Neon.
- Gunicorn doesn't start the background bulletin crawl, so on Cloud Run the catalog changes only when someone runs `flask crawl` against the production database.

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

Under `python app.py`, a background thread checks once a day and crawls again when the last complete crawl is older than `BULLETIN_REFRESH_DAYS` (30 days). Set `BULLETIN_AUTO_CRAWL=0` to turn that off. This thread doesn't run on Cloud Run (see [Deployment](#deployment)).

Most bulletin sections don't state a subject code, so it's inferred from how each page refers to its own courses. Corrections go in [crawler/section_subjects.py](crawler/section_subjects.py).

## AI features

### Overview

Smart Match lets logged-in students describe what they need, and the app finds matching open tutor slots and study groups. Session Prep lets logged-in students and tutors paste course topics and request a study guide for a selected session length. Anthropic interprets or organizes the submitted text; the app's database, not the AI, supplies the slots and groups Smart Match shows. The AI can still misunderstand text, so check the details it returns.

### Session Prep

Students and tutors can paste a syllabus excerpt or topic list and choose a 30-, 60-, or 90-minute session. The AI is asked to use only those topics and return a summary, 3–5 key concepts, a timed agenda, and 3 practice questions. The app checks the response structure and that agenda minutes add up to the selected session length. The requested 2–3 sentence summary is checked for non-empty text, but its sentence count is not enforced.

### Smart Match

On the Smart Match page, students describe in plain language what they are struggling with and when they are free. Smart Match and the Session Prep study guide are both styled as AI chat boxes. The Smart Match chat box opens with: "Tell me what you are struggling with and when you are free, I will look through the open tutor slots and suggest the one that fits best".

`POST /api/smart-match/suggest` handles it in three steps:

1. **Claude reads the request.** The student's text goes to Claude with today's date. Claude must reply in a fixed JSON shape (structured outputs): a one-sentence summary, any course codes the student named, 2–6 subject search terms (for "SQL joins": *SQL*, *database*, *relational database*, *query*), and the student's free times as weekday and 24-hour ranges ("Thursday evenings" becomes Thursday 17:00–22:00). The app checks every field and drops codes and times it can't read. Claude never sees the catalog, tutors or students.
2. **The database finds the courses behind the request.** These are used only to find sessions and aren't shown to the student. Courses named by code come first. The rest are ranked by PostgreSQL full-text search over each course's code and title, which count most, and its bulletin description. The app keeps the five most relevant, plus up to three more from the next ten that have tutors or groups open.
3. **The app finds the openings.** It loads open tutor slots from tutors who teach those courses (not booked, not cancelled, not the student's own) and upcoming study groups for them. Each one is marked as fitting the student's free times or not, by its start time in Pacific Time. Those that fit come first: up to 10 slots and 6 groups.

The page shows what was searched for, then the matching open tutor slots and study groups. Each slot has a **Book** button that opens the regular booking form, and each group a **Join** button. Nothing is booked or joined automatically. When the text isn't about a subject, Claude says so and no sessions are shown.

**Seeing the messages sent to and from Claude:** with `AI_DEBUG=1`, the page shows a "Debug: messages sent to and from Claude" panel under each answer, and the server logs the same exchange. The panel shows the model and settings, the system prompt, the user message, and Claude's raw reply, stop reason and token usage. It appears even when Claude's reply can't be used.

### Safety and cost controls

- Smart Match input is limited to **500 characters**; Session Prep study guide input is limited to **5,000 characters**. All limits are enforced by the server.
- Each logged-in user can make **10 AI requests per rolling hour**, shared by Smart Match and Session Prep. The count is stored in PostgreSQL in `ai_request_log`, under a per-user advisory lock, so it holds across Cloud Run instances. Calls that fail with an AI error are not counted, and the limit message includes when to try again.
- AI requests have a **20-second timeout**. The Smart Match request reading and the Session Prep study guide each have a **2,048-token** output limit.
- AI and user text is inserted into the page as text, not interpreted as HTML. Routes return friendly errors for AI failures and invalid requests.
- Smart Match is restricted to logged-in students. The Session Prep study guide is restricted to logged-in students and tutors.

### AI request flow

```text
Session Prep: pasted topics + session length -> app.py auth/limits
              -> ai_helper.py requests and validates a guide -> guide shown in the page

Smart Match: student text -> app.py auth/limits -> ai_helper.py asks Claude for topics and free times
             -> PostgreSQL full-text search for courses -> their open slots and study groups
             -> results with Book and Join buttons in the page

Successful requests from any flow -> PostgreSQL ai_request_log
```

Text submitted to Smart Match or Session Prep is sent to the Anthropic API. Users should not include personal or sensitive information in that text.

## Testing

Run the tests with `python -m pytest tests`. They read only `TEST_DATABASE_URL`, never `DATABASE_URL`. They empty every table in that database before each test, so it must be a separate database used only for testing. The tests refuse to start if both variables name the same database. Without `TEST_DATABASE_URL`, the database tests are skipped. They use Flask's test client, so no server or browser is needed. The AI tests replace the calls to Anthropic with fakes, so they need no API key.

On GitHub, the test job starts its own PostgreSQL database and points `TEST_DATABASE_URL` at it. It uses no secrets, so it never reaches the Neon databases.

### Test scenarios

| File | Test functions | What it covers |
| --- | --- | --- |
| `tests/test_signup_sheet.py` | 22 | The booking rules: logged-out visitors and the tutor view can't book; the course must be one the tutor teaches; past, removed, already-booked and overlapping slots are refused; a student can cancel only their own booking; a cancelled slot can be booked again; a tutor removing a booked slot leaves it on the student's schedule as cancelled. Also `@scu.edu` signup and login rules. |
| `tests/test_api.py` | 45 | Signup and login (duplicate emails, password hashes never returned, cookie flags, lockout after repeated guessing), switching between tutor and student views, role checks, course search and major filter, messages, study group lifecycle and capacity, **two students booking the same slot at once (one wins)**, **concurrent joins never exceed capacity**, overlaps, weekly repeats across daylight saving time, hostile input (HTML and SQL-like text stored as plain data), and the Smart Match and Session Prep routes: Smart Match finds sessions by course code and topic, returns no course list, offers only open slots and never the student's own, marks what fits their free times, and books nothing; limits and the shared hourly count. |
| `tests/test_attachments.py` | 25 | Who can add, open, replace and remove each file; the tutor's file stays private until a booking; 5 MB limit (exactly 5 MB accepted); only real PDFs and images, whatever the file name; file names cleaned; files deleted on cancel or removal; storage failures. |
| `tests/test_ai_helper.py` | 8 | Requests to Claude and checks on its replies: Smart Match course codes, search terms and free times cleaned and unreadable ones dropped, bad JSON and wrong agenda totals rejected, timeouts and token limits, friendly errors. |
| `tests/test_polite_fetcher.py` | 10 | Crawler politeness: robots.txt read first and rules applied (redirects included), request spacing even under concurrency, minimum interval, `Crawl-delay`, stopping on 429/503, conditional requests. |
| `tests/test_parse.py` | 10 | Bulletin parsing: course heading formats, subject inference, cross-listed courses, linking majors to courses. |

### Results

Run on 2026-11-29 against a separate PostgreSQL test database on Neon (`python -m pytest tests -rxs`): **165 passed, 1 expected failure**, in about 22 minutes. The count is higher than the 120 test functions above because some tests run once per input. Most of the time goes to network round trips to Neon; the GitHub Actions run uses a local database and is much faster.

The expected failure is `test_login_rejects_non_scu_account_that_reached_the_database`. It is marked as a known gap: login doesn't check the email domain, only signup does. An account without an `@scu.edu` address can only exist if it was added to the database directly, so this matters only if someone does that.

## Security review

A review of the code and the deployed configuration found the following.

**In place**
- **Passwords** are hashed with scrypt. Login against an unknown email still checks a dummy hash, so response time doesn't reveal which emails exist.
- **Sessions** use 32-byte random tokens. Only a SHA-256 hash of each token is stored, so a database leak doesn't expose live sessions. Cookies are `HttpOnly` and `SameSite=Strict`, expire after 14 days, and are `Secure` on Cloud Run (`SECURE_COOKIES=1`).
- **Cross-site requests**: `SameSite=Strict` keeps the cookie off requests from other sites, and the Content Security Policy limits form targets to this site.
- **Login guessing**: 10 failed attempts per IP address and email within 15 minutes locks that pair out. Guessing through student-access signup counts toward the same limit.
- **Authorization** is checked on the server for every route: login, role, then ownership, written into each SQL query (`... AND student_id = %s`). Tests confirm users can't read or change other people's bookings, groups, messages or files.
- **Race conditions**: every write that checks and then inserts runs under one PostgreSQL advisory lock, backed by a `UNIQUE` constraint on bookings. Concurrency tests confirm one winner per slot and no overfull groups.
- **SQL injection**: all queries use parameters. User text is never built into SQL.
- **Cross-site scripting**: the page inserts user and AI text as text, never as HTML, and the Content Security Policy (`default-src 'self'`) blocks inline and outside scripts. `X-Content-Type-Options: nosniff` and `frame-ancestors 'none'` are also set.
- **Uploaded files** are identified by their first bytes, not their name or browser-supplied type, limited to 5 MB, stored in a private bucket, and served only through permission-checked routes.
- **Secrets**: `.env` is in `.gitignore` and has never been committed (checked in the git history). On Cloud Run, `DATABASE_URL` and `ANTHROPIC_API_KEY` come from Secret Manager. The CI test job uses no secrets, and pull requests can't deploy.
- **AI misuse**: a student's text could try to steer Claude, but the app accepts only a slot id it sent itself and never books automatically, so the worst result is a poor suggestion. AI use is limited to 10 requests per hour per user, with input length limits.

**Open findings**
- **Email ownership isn't verified.** Anyone can sign up with an `@scu.edu` address they don't own, because no confirmation email is sent.
- **Login doesn't check the email domain.** Only signup requires `@scu.edu`. An account added to the database directly with another address could still log in. A test records this as an expected failure.
- **Signup reveals registered emails.** Signing up with an existing email returns "An account with that email already exists."
- **The login lockout is kept in memory.** It resets when the server restarts and isn't shared between Cloud Run instances, so with several instances an attacker gets 10 guesses per instance.
- **Open availability is public.** `GET /api/availability` works without logging in and returns tutors' names, bios, slot times, locations and messages, and study group creators' names. Emails aren't included. Requiring a login would keep this to SCU users.
- **Emails are shared within a session or group.** A tutor and the student who booked them see each other's email, and study group members see each other's. This is intended for contacting each other, but users should know it.
- **AI text goes to Anthropic**, a third party. The page warns users not to include personal information.

## Known limitations

- Signup requires an `@scu.edu` address, but no confirmation email is sent, so ownership of the address isn't verified.
- Only the undergraduate bulletin is covered. Graduate bulletins are published separately.
- On Cloud Run the course catalog isn't refreshed automatically; someone has to run `flask crawl`.
- There are no email notifications. Students and tutors see changes on their schedule pages.
- Smart Match finds sessions through the courses whose titles and bulletin descriptions use the request's words. A topic the bulletin doesn't mention, or describes in other words, may not match; naming the course code always works.
- Smart Match reads free times as weekdays and times of day. Specific dates ("December 5") and words like "next week" aren't used to filter.
- Session Prep accepts pasted text only; there is no PDF upload or syllabus import for the AI features.
- Prompts ask the AI not to invent information, and the app validates response formats, but these checks can't guarantee that the AI's interpretation or study suggestions are correct.
- All writes take turns on one database lock. That's simple and safe at a single campus's scale, but would slow down under much heavier traffic.

## Team contributions

Based on the project's git history.

**Fiona Hsiao**
- Built the original application: the Flask app and API, login and sessions, the PostgreSQL schema, the web pages, and the SCU bulletin crawler and parser.
- Added tutor accounts with student access, and switching between the two views.
- Moved the database to Neon PostgreSQL and wrote the test suite, including the booking rules tests.
- Set up GitHub Actions to run the tests and deploy automatically to Google Cloud Run, and started the app on Cloud Run with gunicorn.
- Added shared files with Cloud Storage, messages between students and tutors, a message box for every student and tutor, and changes to the tutor's My schedule page.
- Revised the AI features: rebuilt Smart Match so one description finds matching open tutor slots and study groups from the database, with Book and Join buttons, and added the debug panel showing the messages sent to and from Claude.

**RidhanyaS**
- Made the login and signup page the landing page, with `/home` as the main page.
- Started the AI features: the `ai_helper` module and API key setup, and the first version of Smart Match, which parsed student requests into structured data and matched them to tutors.
- Built the Smart Match page and the Session Prep study guide page.
- Added the AI input limits and the shared hourly rate limit.
- Documented the AI features in the README.

## Changelog

### 2026-11-11 — Login landing page

- Updated `static/app.js` so an unqualified visit to `/` shows the login page, and successful login or signup opens the main page at `/home`. Logout returns to `/`.
- Added `/home` as an alias for the Flask app page in `app.py` and updated the brand and “Find help” links to use it; the existing `#/` main-page route remains supported.
- Updated `templates/index.html` and the relevant in-app links for `/home`; added route coverage in `tests/test_api.py`.

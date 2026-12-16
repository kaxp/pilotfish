# Pilotfish

Pilotfish is a small FastAPI and Playwright service that drives websites the
way a careful person does: find the control by what it is called, act, read the
result back, repeat. It exists because the hard part of web automation is not
clicking, it is knowing when you clicked the wrong thing and said nothing.

Two worked tasks run against public sites. A third demonstrates stopping for a
human when a page insists on one. Every result is cached, so the same search
never runs twice.

## Quick start

```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
uvicorn app:app
```

The server listens on http://127.0.0.1:8000. A visible browser window opens
when the first job arrives. That is deliberate: see "Run with a window".

Queue a job and read the answer back:

```
curl -s -X POST localhost:8000/jobs \
  -H 'content-type: application/json' \
  -d '{"task": "wikipedia", "params": {"query": "Jaipur"}}'

curl -s localhost:8000/jobs/job-xxxxxxxxxxxx | python3 -m json.tool
```

The status walks `queued` to `running` to `done`, and `result` holds the answer:

```json
{"query": "Jaipur", "title": "Jaipur", "url": "https://en.wikipedia.org/wiki/Jaipur"}
```

Send the same request again and `cached` comes back `true`. Nothing hits the
network the second time.

The sandbox task exercises a dropdown, a number field and a table:

```
curl -s -X POST localhost:8000/jobs \
  -H 'content-type: application/json' \
  -d '{"task": "sandbox", "params": {"dropdown": "Option 1", "number": 7}}'
```

```json
{"dropdown": "Option 1", "number": 7, "table_rows": 4,
 "table": [{"Last Name": "Smith", "First Name": "John", "Email": "jsmith@gmail.com", ...}]}
```

The pause task stops until you answer it:

```
curl -s -X POST localhost:8000/jobs \
  -H 'content-type: application/json' -d '{"task": "captcha_demo", "params": {}}'
```

The job sits at `needs_human` with a prompt and a screenshot. Read the code
off the screenshot or off the open browser, then hand it back:

```
curl -s -X POST localhost:8000/jobs/job-xxxxxxxxxxxx/resume \
  -H 'content-type: application/json' -d '{"answer": "7XQ4"}'
```

The page is still open, the bot types your answer into it, clicks Continue and
finishes. Answer wrong and the job ends as `error` carrying the page's own
message. A gate that did not clear must never look like a success.

## Architecture

```
POST /jobs          app.py      validates, writes a row, returns an id
      |
      v
asyncio queue       worker.py   one worker, one job at a time
      |
      v
browser context     worker.py   fresh context per job, no shared cookies
      |
      v
task function       tasks/      find, fill, verify, read, return a dict
      |
      v
SQLite              db.py       status, result, log, cache
```

Three boundaries carry the design:

- **The route never drives the browser.** A slow portal must not hold an HTTP
  request open, and a restart must not silently swallow the queue.
- **A task cannot reach the queue or the database.** It gets a
  `JobContext`: the page, its params, and four verbs. That is what makes tasks
  interchangeable.
- **A job owns its browser context.** Cookies from one job never leak into the
  next, so a task that logs in cannot quietly change the result of a task that
  does not.

## Conventions

### Select by meaning, never by position

`locators.py` tries five rungs in a fixed order: role, label, placeholder,
text, test id. There is no CSS rung and no `nth-child`, on purpose.

```python
# Wrong: survives a redesign, points at whatever moved into that slot.
page.locator("form > div:nth-child(3) input").fill("Jaipur")

# Right: fails loudly, and says what the page actually offers.
box = await Ladder(page, "search box").role("searchbox", name="Search").resolve()
```

A CSS path describes layout, so it keeps matching after a redesign and clicks
something you did not intend. A role describes meaning, so it either matches
the thing you meant or reports that it is gone.

### Fill, read back, act

Every write goes through `fill_verified` or `select_verified`, which compare
the field's own value with what you typed.

```python
# Wrong: the page accepted it, so nothing looks broken.
await page.get_by_label("Station").fill("Jodhpur")

# Right: catches a wrong label and a silent autocomplete rewrite.
await fill_verified(await Ladder(page, "station").label("Station").resolve(), "Jodhpur")
```

Two failures are otherwise silent: a field with the wrong label, and a field
that reformats or replaces your input. Both look like success until a person
reads the result. Reading the value back turns a wrong answer into an error at
the step that caused it.

### Return data, not prose

A task returns a JSON-serialisable dict. It becomes `result` and it becomes
the cache entry, so the shape is part of the API. If a task cannot read the
table it was asked for, it raises instead of returning an empty list.

### Comments say why

If a line needs a comment to explain what it does, rewrite the line. The
comments in this repo mark decisions: why headless defaults to false, why the
pause is a future rather than a poll, why the ladder has no CSS rung.

## Run with a window

`HEADLESS` defaults to `false`. You will spend more time debugging a script
you cannot see than writing it, and a visible window shows you which rung of
the ladder picked the wrong element. Set `HEADLESS=true` once a task is boring
and reliable. `SLOW_MO_MS=300` slows every action down if you want to follow
along.

## Look at a page before you automate it

```
python dump_tree.py https://example.com
```

That prints the accessibility tree: every role and name on the page. It is the
list you write selectors against, and it is the first thing to run when a task
cannot find something. It is also the structure screen readers use, which is
why good portals keep it correct.

One detail worth knowing: Playwright matches role names by substring unless
you pass `exact=True`. `name="Search"` matches a search box called "Search
Wikipedia", which is usually what you want and occasionally exactly what you
do not.

## Adding a task

1. Copy `tasks/wikipedia.py` to `tasks/yourtask.py`.
2. Rename the decorator to `@task("yourtask")`.
3. Write `async def run(ctx: JobContext) -> dict[str, Any]`. Use `ctx.page`,
   `ctx.params`, `ctx.log()`, `ctx.screenshot()` and `ctx.needs_human()`.
4. Add the import to `tasks/__init__.py` so it registers at startup.
5. Post it and watch: `curl -X POST localhost:8000/jobs -H 'content-type:
   application/json' -d '{"task": "yourtask", "params": {}}'`.

Read `tasks/sandbox.py` first if your page has forms and tables. It is the
most representative of the three.

## Configuration

Every value is optional and read from the environment at startup.

| Variable | Default | Effect |
| --- | --- | --- |
| `HEADLESS` | `false` | Run the browser without a window |
| `SLOW_MO_MS` | `0` | Delay between Playwright actions |
| `BROWSER_CHANNEL` | empty | `chrome` to use the installed Chrome instead of Chromium |
| `BASE_URL` | `http://127.0.0.1:8000` | How the worker reaches the app, used by the stub gate |
| `DB_PATH` | `pilotfish.db` | SQLite file for jobs and the cache |
| `RUNS_DIR` | `runs` | Where screenshots are written |
| `NAV_TIMEOUT_MS` | `30000` | Ceiling on any single Playwright action |

## Files

```
app.py                HTTP routes and the stub gate
worker.py             queue, browser, job lifecycle
context.py            JobContext and the pause/resume handoff
locators.py           the selector ladder, verification, gate detection
errors.py             the exceptions the automation raises on purpose
db.py                 jobs table and result cache
config.py             settings
stub.py               the fake gate page
dump_tree.py          print any page's accessibility tree
tasks/wikipedia.py    search and read a result
tasks/sandbox.py      dropdown, number field, table
tasks/captcha_demo.py pause for a human, then resume
```

`locators.py` is not called `selectors.py` because a module with that name
shadows the standard library one and breaks unrelated things, starting with
`python3 -m venv`.

## Limitations

Honest list, in the order you are likely to hit them.

- **The queue is in memory.** Restarting the process drops jobs that were
  queued but not started. Replace the queue with Redis when that matters; the
  worker boundary is already in the right place for it.
- **A paused job waits forever.** There is no timeout and no reaper, so an
  abandoned `needs_human` job holds the only worker. Add a deadline before
  running this with real traffic.
- **One worker.** Fine for a laptop and for the examples. Concurrency needs a
  lease per job and a browser per worker.
- **The cache has no expiry and no version.** Change a task and its old
  results stay cached. Add a version to the key when you change result shapes.
- **No retries.** A portal that times out once fails the job. Retries belong
  around navigation, with a backoff, not around the whole task.
- **The examples use third-party sites.** If Wikipedia or
  the-internet.herokuapp.com changes shape, the task fails with the list of
  rungs it tried and the page's real tree. That failure is the lesson.
- **The gate demo is a stub.** `GET /stub/captcha` is served by this app. It
  exists to exercise the pause and resume path, and it never touches a real
  captcha.

## What was tested

Run headless against the live sites, through the HTTP API, on Python 3.10 with
the pinned versions in `requirements.txt`:

- `wikipedia` with `{"query": "Jaipur"}` returned `{"title": "Jaipur", "url":
  "https://en.wikipedia.org/wiki/Jaipur"}`. The same params again returned
  `cached: true`.
- `sandbox` returned `dropdown: "Option 2"`, `number: 42` and four rows parsed
  from the table on `/tables`.
- `captcha_demo` paused at `needs_human` with a saved screenshot, resumed with
  the right code and finished. A wrong code ended the job as `error` carrying
  the page's message.
- Error paths: unknown task returns 400, unknown job returns 404, resuming a
  job that is not paused returns 409.

## Publishing

The archive ships with its history already built. Create an empty repository on
GitHub first, with no README, licence or gitignore, then from inside this
directory:

```
git remote add origin git@github.com:kaxp/pilotfish.git
git branch -M main
git push -u origin main
```

Every commit is authored and committed by `Kapil Sahu <kaxp@users.noreply.github.com>`,
which attaches to the GitHub account without publishing a real address. To use a
different address, change it before the first push:

```
git config user.email "you@example.com"
git rebase --root --exec "git commit --amend --no-edit --reset-author"
```

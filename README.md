# dispatch-board

A one-page dispatch board for a small team of AI agents and the person who runs them,
laid out like a crew dispatch sheet. It reads a markdown task board and shows, on one screen:
the goal, who is on what, what is waiting on the owner, stuck jobs, and when each scheduled
job runs through the day.

No server, no database, no dependencies. One Python script and one HTML template.

![The sample board on a phone-width screen](docs/sample-phone.png)

## Try it on the sample

```
python build.py sample/board.md sample/index.html
```

Open `sample/index.html` in a browser. The sample board and `crew.json` are made up
(a bakery with three agents); replace both with your own.

## What it reads

A markdown file with these `## ` sections:

| Section | What is taken from it |
|---|---|
| `The goal` | the bold line, and `- **Track, What:** state. Gate: gate` bullets |
| `Today (...)` | table rows `\| T-12 \| Owner \| Task \| Done when \|`; `(day 3)` marks a stuck job |
| `Waiting on <owner>` | numbered items; the bold lead-in is the title, a trailing `(risk, 2 min)` becomes a tag |
| `Backlog` | rows `\| T-12 \| P \| Owner \| Task \| Needs OK? \| Source \|`; rows marked Done are skipped |
| `Job numbers` | `- 72: (reserved, nightly batch item ...)` lines become the night queue |
| `Ideas inbox` | counted |
| `Done` | rows dated the same day as the board's `updated:` header are counted per lane |

`crew.json` holds what the board does not: the lanes (the `owner` lane is the person;
the `match` words map an owner cell to a lane), the goal tracks, and the daily run sheet.

## Yes / No buttons

When the page runs as a Claude artifact with a declared database, each waiting item and
each backlog job that needs an OK gets Yes / No buttons, saved to a `decisions` collection.
Anywhere else the buttons stay off and the page is read-only.

## Limits

- It is a snapshot. Rebuild it after the board changes.
- Job text is cut short on purpose; the board stays the source of truth.
- The run sheet is typed into `crew.json`, not read from cron.
- A real board can hold private notes. Keep a page built from it as private as the board.

## Licence

MIT. See `LICENSE`.

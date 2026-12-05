# Genio Notes → Glean connector

Custom [Glean](https://app.glean.co) datasource for [Genio Notes](https://genio.co/notes), modeled on Glean’s native [Otter.ai connector](https://www.glean.com/connectors/otter-ai).

Glean ships Otter. It does not ship Genio. This repo is the missing plugin: index lecture transcripts, student notes, AI outlines, study notes, and action items so they show up in Glean search next to Drive, Slack, and email.

A local MCP server is included as well — the same role [otter-mcp](https://github.com/DarrenZal/otter-mcp) plays for Otter, without hitting an unofficial Genio API.

## What exists today

| Product | Glean native connector | Open-source analog |
| --- | --- | --- |
| Otter.ai | [Yes](https://www.glean.com/connectors/otter-ai) — transcripts, AI notes, action items | [otter-mcp](https://github.com/DarrenZal/otter-mcp), [otterai-api](https://github.com/gmchad/otterai-api) |
| Genio Notes | No | This repo |

Genio already has an official [Chrome side panel](https://genio.co/notes/chrome-extension) for capturing notes beside slides. That is not a search plugin. Genio also does **not** publish a public REST API (their product copy is explicit: no API tokens for capture). This connector therefore reads a JSON export rather than scraping `app.genio.co`.

## Object mapping (Otter → Genio)

| Otter.ai in Glean | Genio Notes object | Glean `objectType` |
| --- | --- | --- |
| Meeting recording | Event | `Event` |
| Transcript | Transcript (speakers + timestamps) | `Transcript` |
| AI notes / summary | AI Outline | `Outline` |
| — | Student text notes / feed | `Notes` |
| — | Provided Study Notes (outline notes) | `StudyNotes` |
| Action items | Action items / labels | `ActionItem` |

Each Event can produce several Glean documents. Facets: **Collection**, **Course**, **Professor**. Permissions are owner-email only (same idea as personal Otter recordings).

## Context.dev (transcription plug-in)

Context.dev does not transcribe audio. It **does** pull a live API contract from a vendor's docs so this connector can ingest AssemblyAI-style transcripts as Genio Events. Wrapper: `src/genio_notes_glean/context_client.py`. Key: `CONTEXT_DEV_API_KEY` in `.env`.

```bash
python scripts/prove_context_dev.py
```

## Install

```bash
cd notes-connector
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Auto pipeline (new Event → transcript → document)

Genio has no public API and no webhook. The pipeline uses **your logged-in Chrome session** (same cookies as the web app), runs Genio’s **Transcribe Audio** job, cleans the text, and writes a document.

1. Stay logged in to [app.genio.co](https://app.genio.co) in Chrome, using the profile named in GENIO_CHROME_PROFILE. First run may ask Keychain for **Chrome Safe Storage** — choose **Always Allow**.
2. First run only inventories events you already have. It will **not** transcribe old recordings.
3. After that, every **new** Event with audio is transcribed once the recording has stopped changing for 8 minutes, cleaned up, and saved under `~/Documents/Genio Transcripts/` **and** Google Drive (`My Drive/Genio Transcripts`).

```bash
source .venv312/bin/activate
pip install -e ".[dev]"
genio-pipeline once          # inventory existing events
genio-pipeline watch         # keep running; poll every 2 minutes
genio-pipeline backfill      # transcribe older events too
genio-pipeline once --event-id YOUR-EVENT-UUID
```

macOS (survives closing the terminal):

```bash
cp scripts/co.genio.transcript-pipeline.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/co.genio.transcript-pipeline.plist
```

Logs: `~/Library/Logs/genio-transcript-pipeline.log`. If the watcher starts 401ing, log into Genio in Chrome again; the next poll re-reads cookies.

## 1. Export Genio Notes into JSON

Copy `fixtures/sample-export.json` and replace it with your events:

```json
{
  "exported_at": "2026-09-02T12:00:00Z",
  "owner_email": "you@university.edu",
  "events": [
    {
      "id": "evt-1",
      "title": "Lecture title",
      "collection": "Course collection",
      "course": "Sample course",
      "professor": "Name",
      "created_at": "2026-08-28T14:00:00Z",
      "updated_at": "2026-08-29T16:20:00Z",
      "view_url": "https://app.genio.co/events/evt-1",
      "notes": "Your feed notes",
      "outline": "AI Outline",
      "study_notes": "outline notes",
      "transcript": [
        { "speaker": "Professor", "start_ms": 12000, "text": "..." }
      ],
      "action_items": [{ "id": "a1", "text": "Follow-up" }]
    }
  ]
}
```

From Genio: open the Event → copy transcript / notes into those fields. If your campus later gives you an API, swap `GenioExportClient` for an HTTP client; `transform()` stays the same.

## 2. Register the datasource in Glean

1. Open [Glean Admin](https://app.glean.co) → **Connectors** → **Add connector** → **Custom**.
2. Name it `genionotes` (letters only — Glean normalizes this).
3. Display name: **Genio Notes**. Icon: Genio mark if you have one.
4. Create an **Indexing API token** scoped to that datasource.
5. Put the token and backend URL in `.env` (see `.env.example`).

```bash
export GLEAN_SERVER_URL="https://your-company-be.glean.com"
export GLEAN_INDEXING_API_TOKEN="..."
export GENIO_EXPORT_PATH="$PWD/fixtures/sample-export.json"
```

Configure and crawl with the [Indexing SDK CLI](https://developers.glean.com/libraries/indexing-sdk/quickstart):

```bash
glean-idx datasource configure --connector connector:GenioNotesConnector
glean-idx test --phase mock --connector connector:create_connector --max-items 5
# After mock passes, full crawl (replacement — run against a test datasource first)
glean-idx run --connector connector:create_connector
```

Or:

```bash
python -m genio_notes_glean.cli
```

Then in Glean search: `app:genio revolver` or `app:genionotes mid-year convention`.

## 3. MCP server (Cursor / Claude)

Same tools as otter-mcp (`search`, `list`, `get transcript`), pointed at the export file.

```json
{
  "mcpServers": {
    "genio-notes": {
      "command": "genio-notes-mcp",
      "env": {
        "GENIO_EXPORT_PATH": "/absolute/path/to/your-export.json"
      }
    }
  }
}
```

Tools: `genio_search`, `genio_list_events`, `genio_get_transcript`, `genio_get_notes`, `genio_get_event`.

## Tests

```bash
pytest -q
```

No Glean credentials required. Tests use `fixtures/sample-export.json`.

## Security

- Notes stay owner-only (`allowedUsers` = `owner_email`). Do not set `allowAnonymousAccess`.
- Indexing token never belongs in git. `.env` is gitignored.
- Session cookies for the auto pipeline stay in `.env` (pulled from Chrome). They are equivalent to being logged in; log into Genio in Chrome again if the pipeline returns 401.
- The pipeline transcribes **your** Events only. It does not print lecture text to the terminal.

## References

- [Glean Otter.ai connector](https://www.glean.com/connectors/otter-ai)
- [Otter: meeting knowledge in Glean](https://otter.ai/blog/otter-meeting-knowledge-now-searchable-in-glean)
- [Glean custom connectors](https://docs.glean.com/connectors/custom/about)
- [Glean Indexing SDK](https://github.com/gleanwork/glean-indexing-sdk)
- [Genio Notes](https://genio.co/notes)

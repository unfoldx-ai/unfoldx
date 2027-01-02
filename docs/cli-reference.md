# unfoldx CLI reference (`unfoldx.v2`)

The CLI is a thin client of [`../cli/src/unfoldx_cli/openapi.json`](../cli/src/unfoldx_cli/openapi.json). A **workspace**
is one conversation with the 小开物 (UnfoldX) main agent; a **run** is one message to it,
followed to its film.

## Commands

| Command | Does |
| --- | --- |
| `setup [--dry-run] [--no-login]` | Install the matching CLI via uv and the bundled Skill for detected hosts, then verify credentials or open browser login. Dry-run previews files. Use --no-login to skip authentication. Non-interactive and CI runs skip device login. |
| `login [--name NAME]` | Device login: prints a link and code, waits for approval in the browser, stores the token for this API base (`--client-name` is accepted as an alias; defaults to `unfoldx-cli <version> @ <hostname>`) |
| `logout` | Revokes this machine's credential on the server and forgets it |
| `whoami` | The credential in use: scopes, credit budget, expiry |
| `capabilities` | Operations, routes and minimum client version for this credential |
| `credits` | What this key can still approve today: wallet, caps, the rolling-24h remainder and `auto_approve_limit` |
| `doctor` | Python, credentials, API reachability, auth and version checks |
| `workspaces list [--limit N] [--cursor CURSOR] [--query TEXT] [--state STATE]` / `workspaces show ID` | Workspaces ordered by creation time; title search and run-state filtering; follow `next_cursor` with the same query/state until null / one workspace with its runs |
| `runs submit --goal TEXT [--url URL]… [--file PATH]… [--material ID]… [--workspace ID] [--scene ID] [--style ID] [--orientation horizontal\|vertical] [--language LANG] [--auto-approve]` | Sends the main agent a message: a new workspace, or a follow-up in `--workspace`. Files are uploaded first. Prints `command_id` and the run. `--input-json FILE\|-` takes the same fields (`goal`, `urls`, `files`, `material_ids`, `workspace_id`, `scene_choice`, `style_choice`, `orientation`, `language`, `auto_approve`) instead of flags; mixing both is a usage error |
| `runs answer RUN --route ROUTE [--mode autonomous\|interactive] [--style ID] [--angle ID] [--orientation horizontal\|vertical] [--language 中文\|英文] [--note TEXT]` | Chooses a quoted production route on the open route card (the `quote_ref` is read from the card). When the card offers 2–4 explanation angles, `--angle` picks one (default: the first, recommended one). Within the credential's budget it starts production; above it, exit 5 `needs_input/approval_required` with `details.approval_url` for the user |
| `runs answer RUN --question ID (--answer TEXT \| --answer-json JSON)` | Answers another card (storyboard, publish) with the web's answer format |
| `runs cancel RUN` | Stops the run; repeating it, or cancelling a finished run, prints its current state |
| `runs status RUN` | State and the open question, if any |
| `runs events RUN [--after-seq N] [--limit N]` | Events after a cursor; pass `next_seq` back as `--after-seq` |
| `runs questions RUN` | Open confirmation cards: route choice with quotes, storyboard, publish; each with `approval_url` |
| `runs result RUN` | The assistant reply, workspace and film artifacts (`ready` says whether a new film was delivered) |
| `runs usage RUN` | Credits held and charged, and whether settlement is complete |
| `runs wait RUN [--after-seq N] [--interval S] [--wait-timeout S]` | Polls until the message completes (exit 0, with the result; inspect `ready` and `message` before claiming a film), asks a question (exit 5, `needs_input/question_open`, question in `error.details`), waits on its page with no question the API can answer (exit 5, `needs_input/no_open_question`, `error.details.web_url` to open), fails or is cancelled (exit 7), or the wait times out (exit 8, resume with `--after-seq`) |
| `materials upload PATH` / `materials show ID` | Uploads a local file (≤100 MB) straight to storage and confirms it; prints its `material_id` / its state |
| `commands show COMMAND_ID` | The run a submit started, for when its response was lost |
| `artifacts show ID` | Role and file name |
| `artifacts download ID [--out DIR] [--overwrite]` | Downloads into `DIR/<run_id>/<filename>`; existing files are refused unless `--overwrite` is explicit. Only a complete download is published; prints path, bytes and sha256, never the link |

Global options go anywhere on the line: `--json`, `--api-base URL`, `--timeout SECONDS`.

## Client identity

Every request, the storage upload and the download included, carries `X-Unfoldx-Client: cli`
(`mcp` from `unfoldx-mcp`) and `User-Agent: unfoldx-cli/<version>`; the platform shows which
client a credential is connected through.

## Command ids

Every `runs submit` carries a command id as its `Idempotency-Key`. The CLI records it in
`~/.config/unfoldx/commands/` before sending, keyed by what was asked (goal, sources, the
files' bytes), so running the same submit again after a crash or a lost response returns the
run already started (`idempotent_replay: true`) instead of a second one. `--new` starts a new
command on purpose; `--command-id ID` uses your own. Dropped connections and server errors marked `retryable` are retried within the operation timeout.
`Retry-After` seconds and HTTP dates are honored without shortening them. If the remaining time
cannot cover the delay, the error returns immediately with the required wait. Submission errors
include `details.command_id` and `details.recovery_command`; find the accepted command before
starting another one. A corrupt local command receipt fails explicitly rather than creating a new ID.

## Settings

Precedence: flags > environment > `./.unfoldx.toml` > `~/.config/unfoldx/config.toml` > defaults.

| Setting | Env | Default |
| --- | --- | --- |
| `api_base` | `UNFOLDX_API_BASE` | `https://api.unfoldx.ai/api` (production; the development site is `https://dev.unfoldx.ai/api`) |
| `timeout_sec` | `--timeout` flag | 30 (total HTTP operation, including retries) |
| `wait_timeout_sec` | — | 3600 |
| `poll_interval_sec` | — | 5 |

`UNFOLDX_CONFIG_DIR` moves `~/.config/unfoldx`.

## Credentials

`login` stores the `ufx_` token per API base: in the OS keychain with the `keychain`
extra, otherwise in `~/.config/unfoldx/credentials.json` (0600). `UNFOLDX_TOKEN`
overrides both; it is meant for CI secrets, not for typing into a command or an MCP host's
config, where the key would sit in shell history or a plain config file. A token is only
ever sent to the API base that issued it. The user
chooses scopes and a credit budget on the approval page; `publish:confirm` is off
by default. Credentials last 90 days and can be revoked on the web or with `logout`.

## Output

Machine mode (`--json`, or stdout is not a TTY) prints exactly one JSON object:

```json
{"schema": "unfoldx.v2", "ok": true, "data": {}}
{"schema": "unfoldx.v2", "ok": false, "error": {"type": "auth_failed", "code": "insufficient_scope", "message": "…", "retryable": false, "retry_after_sec": null, "outcome": null, "details": null}}
```

Progress and hints go to stderr. Tokens are redacted everywhere. Argument parsing, configuration and
local file errors use the same JSON envelope; `--help` and `--version` remain text. In a terminal,
status/usage/questions show concise Chinese summaries, plain narration, quotes and shell-safe next commands.
Each supported card carries `answer_schema` and `answer_examples`; unsupported cards return `false`/`[]`.

## Exit codes

| Exit | `error.type` | Typical `error.code` | What to do |
| --- | --- | --- | --- |
| 0 | — | — | — |
| 2 | usage | — | Fix the command line |
| 3 | auth_failed | `not_logged_in`, `credential_revoked`, `credential_expired`, `insufficient_scope` | Ask the user to run `unfoldx login` (again, with the needed scope) |
| 4 | rate_limited / quota_exceeded | `slow_down` | If `retryable`, wait `retry_after_sec` and retry once |
| 5 | invalid_request / not_found / needs_input | `question_open`, `no_open_question`, `approval_required`, `idempotency_conflict`, `material_not_ready` | For an open question, answer it within budget or give the user `approval_url`; for `no_open_question`, give the user `web_url`; for a conflict, use `--new` only if a second run is really wanted |
| 6 | environment | `unreachable`, `insecure_url` | Check network and `--api-base` |
| 7 | generation_failed / server_error | `run_failed`, `run_cancelled`, `internal_error` | Report; do not start a duplicate run |
| 8 | timeout | `wait_timeout`, `request_timeout` | The run may still be going: wait again with `--after-seq` |
| 9 | policy_blocked | — | Tell the user; never rephrase to get around it |

## Recovery and review guarantees

Explicit `--command-id` retries reuse the uploaded material IDs recorded for that
request. A changed payload with the same ID is rejected, never silently resubmitted.
Authenticated API requests reject redirects; configure the final API base explicitly.
Route answers use `execution_mode: autonomous|interactive` (no `review` alias).
Storyboard questions include the editable slides and their stable UIDs; other
unsupported cards remain visible with `answerable: false` and an approval URL.
Run usage exposes active ledger holds. A failed run includes a safe error code,
message and next action; `runs wait` preserves them in its error details.

Downloaded versions never share a local path across runs. Repeating a download requires explicit
`--overwrite`; failed or concurrent downloads do not destroy an existing file.


## Resource workflows (0.6.0)

Run `unfoldx <group> <command> --help` for typed flags. Complex replacement documents use
`--input-json file.json` or `--input-json -`; first read the current document and preserve its
revision and fields. `--json` is always one envelope. Scope changes require explicit reauthorization;
existing tokens do not silently gain new permissions.

- `materials list --query TEXT --type document --page 1 --page-size 20`; continue through `next_page`.
- `works list --workspace-id WORKSPACE`; `works show RUN` and `workspaces show WORKSPACE` identify each version.
  `works exports RUN` lists saved files; `works export RUN --format zip --out ./out` downloads them atomically.
- `works import --video MAT --cover MAT [--cover MAT]… [--subtitle MAT] [--title TEXT] [--description TEXT]` turns a
  film made elsewhere into a finished work (scope `works:import`): upload the film, at least one cover and an
  `.srt`/`.vtt` with `materials upload` first. A cover's aspect is its size as shown (EXIF rotation applied): 16:9 or
  9:16 from 1.55:1, otherwise 4:3 or 3:4; a square cover is refused (`square_cover`). At least one cover must be 3:4,
  4:3 or 16:9 (`publish_cover_required`); a 9:16 cover is kept but not used for publishing. The work has no download
  button on the website: download its files with `works export`. Prints `run.run_id`, which `works show`, `works export` and `publish prepare` take like any finished run,
  and `run.workspace_id` for `workspaces show` or a follow-up `runs submit`. Like `runs submit`, it carries a remembered
  Idempotency-Key: repeating the same import shows the same work (`idempotent_replay`); `--new` imports again and
  `--command-id` sets the key.
  Formats: video, cover, subtitles, storyboard, transcript, audio, zip. Audio extraction needs local `ffmpeg` and
  includes background music. An absent original SRT/VTT is `export_unavailable`; transcript text is separately named,
  never presented as timed subtitles. ZIP lists unavailable originals in its manifest.
- `catalogs styles`, `catalogs voices --language Chinese`, `catalogs covers` return selectable IDs and cover price.
- While a run waits at its storyboard, `speech preview RUN --command-id ID --question-id QUESTION --scene-id UID
  --text TEXT --dictionary-revision REV`; `speech status RUN JOB` returns audio and timings. An audition does not
  approve production. To use auditions, include `speech_preview_jobs` in the storyboard answer.
- `covers generate RUN --command-id ID --platform douyin --headline TEXT --labels '["A","C"]' --yes` makes one cover
  per layout in `labels` (1–3 of A 大字标题, B 主体特写, C 图解对比) at the catalog `credits_each`, within credential
  limits. `covers upload RUN --file PATH [--file PATH]… [--material-id MAT]…` attaches one or more local cover images
  or already-uploaded ready image materials (`mat_…`; URLs are not accepted) to an existing finished film (no automatic
  retry). Existing `--material-id` inputs require `covers:write`; passing local `--file` inputs also requires
  `materials:write`; querying with `covers status RUN` requires `runs:read`. The CLI validates all local paths and IDs
  upfront, preserves argument order when mixing `--file` and `--material-id`, uploads every local file to a ready
  material first, and submits one atomic batch (reporting already-uploaded reusable `material_id`s and whether covers
  changed on any failure). The first image of each displayed publish aspect (`3:4`, `4:3`, `16:9`,
  after EXIF rotation) becomes the shared choice for that aspect (`selected_covers_by_aspect`), leaving unprovided
  aspects unchanged; square and `9:16` images are refused. It never generates covers, charges credits, publishes,
  rebuilds video, or creates a duplicate work. `covers status RUN` returns actual candidates and selections;
  `covers select RUN --cover-id ID` chooses one. Cover cards can also be answered using their `answer_schema`, with both
  `runs:answer` and `covers:write` scopes.
- `shares create RUN --yes` explicitly publishes a public link; `shares revoke RUN --yes` withdraws the workspace's
  owner shares so an earlier version cannot become public accidentally. `shares show RUN` is read-only.
- `brands list/create/update`, `brand-assets create/update` manage existing brand entitlement.
  Logo/background inputs use an owned image `--material-id`; slogan/palette use structured data. No voice-cloning
  operation or arbitrary server URL fetch is implied.
- `preferences show/update`, `pronunciations show/update` use separate scopes and revision checks. Never
  read-edit-write a guessed default; read first. A conflict means reread and reconcile the user's intent. Do not
  overwrite a concurrent edit. Personal memory and deletes are managed only in the UnfoldX web app.

## Topics and auto tasks via CLI

A topic is what the account wants covered; an auto task is a recurring job that picks from it. Both are opt-in
scopes (`topics:read`/`topics:write`, `schedules:read`/`schedules:write`) and both MCP toolsets default off: add
`--toolsets core,topics,schedules` when starting `unfoldx-mcp`.

```bash
unfoldx topics list --json
unfoldx topics subscribe --topic '认知科学' --description '记忆与注意' --json
unfoldx topics unsubscribe KEY --json

unfoldx schedules list --json
unfoldx schedules add --input-json schedule.json --json
unfoldx schedules edit 12 --state paused --json
unfoldx schedules runs 12 --json
unfoldx schedules remove 12 --json
```

Adding a task records when it next runs; it starts nothing and spends nothing. Every run it later does stays inside
the account's per-run and per-day caps, and a run that would exceed them comes back on the web like any route card.
`scope.topic_ids` and `scope.event_ids` must name items the account already follows (`topics list`), or the request
is refused. Pausing (`--state paused`) is the way to stop it without losing its history; deleting keeps the runs it
already did in their sessions.

`--input-json` also accepts the same fields as flags; do not mix both in one call.

Schedule scope takes `topic_ids`, `event_ids`, and `text`; use empty arrays or an empty string for unused fields.
A brief deliverable includes `kind`, `angles`, `plan`, `language`, and `reply_language`. Video and publish
deliverables use `route` in place of `plan`, and a publish deliverable also includes `target`.

## Scenes, styles and `--auto-approve`

Inspect available scenes (`scenes[]`) and styles (`styles[]`, with `fast` and `pro` flags) via `unfoldx catalogs styles --json`.
On `runs submit`, pass `--scene`, `--style`, `--orientation` (`horizontal` or `vertical`), and `--language`
(`English`, `en`, `Chinese`, or `zh` — the same values work on `runs answer --language`) to pre-select
generation settings. Pass `--auto-approve` (requires `runs:answer` scope) only when the user asks to skip route-card
confirmation for fast styles within the API key's `auto_approve_limit`; Pro styles or quotes above the
key's budget still pause with an `approval_url`.

## Publishing outside the web card

Preparing a publish does not publish it. `publish prepare` records the film, platform (`youtube`, `tiktok`,
`instagram`, `x`, `douyin`, `xiaohongshu`, `bilibili`, `channels`), copy and optional `cover_id` (for example, a 16:9
cover thumbnail for standard YouTube 16:9 videos; standard 16:9 uploads are not forced to Shorts) and returns a
one-time `handoff_url`: the browser extension claims that link, fills the creator page, reads every field back and
reports what it saw. The last click stays with the person (YouTube and TikTok can be published privately by the
extension where the platform allows it). Read the result with `publish status`; `unverified` means the extension
could not read a field back — look before assuming it worked.

```bash
unfoldx publish prepare --run-id RUN --platform youtube --title '…' --description '…' --cover-id COV_16X9 --tags '["explainer"]' --json
unfoldx publish prepare --run-id RUN --platform x --title '…' --description '…' --json
unfoldx publish status INTENT --json
unfoldx publish cancel INTENT --json
unfoldx works publications RUN --json
```

`works publications` is the read projection of every platform record for a film: platform, state, link and where the
record came from (extension, public data, official API or the user pasting a link). It needs `publish:read`.

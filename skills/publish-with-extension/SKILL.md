---
name: publish-with-extension
description: Prepare and hand off a finished UnfoldX film to the user's browser extension for publishing to YouTube (16:9 standard video or 9:16 Shorts), TikTok, Instagram, X (Twitter), Douyin, Xiaohongshu, Bilibili, or WeChat Channels using `unfoldx publish` / `unfoldx_publish`. Use when the user asks to publish, post, or upload a finished film to an external platform.
---

# publish-with-extension

The UnfoldX CLI (`unfoldx publish`) and MCP (`unfoldx_publish`) prepare a publish intent and return a one-time
`handoff_url`. The UnfoldX browser extension claims that link in the user's own browser, uploads the video and optional
cover, fills the creator form, and reads back each field. The user keeps final review and clicks **Publish** (where a
platform supports private publish, the extension may offer that).

- **Minimal MCP toolset**: `--toolsets publish` exposes only `unfoldx_publish` (`prepare`, `status`, `cancel`), which
  is enough when you already have `run_id` (and optional `cover_id`) and only need to prepare, check, or cancel a
  publish handoff.
- **Full workflow MCP toolsets**: to run all steps below (`unfoldx_run_get`, cover generation with
  `unfoldx_covers_write`, `unfoldx_publish`, and reading `unfoldx_works` publications), start the MCP server with
  `--toolsets core,publish,works,covers` (or `--toolsets all`).

## Supported platforms

- **Global**: `youtube` (supports both standard 16:9 videos with an optional 16:9 `cover_id` thumbnail and 9:16 Shorts;
  do not force `#Shorts` onto 16:9 standard videos), `tiktok`, `instagram`, `x` (X / Twitter)
- **China**: `douyin`, `xiaohongshu`, `bilibili`, `channels` (WeChat Channels)

## Safety boundaries

- Preparing a publish intent does **not** publish the video on its own; never claim the video is live until
  `publish status` or `works publications` reports a published link.
- Never ask for platform passwords or cookies, and never automate clicking the final public **Publish** button on the
  user's behalf.
- `publish:confirm` on a run's confirmation card only applies to the in-site UnfoldX gallery; external platforms use
  `unfoldx publish prepare` / `unfoldx_publish` (`publish:write` scope) plus the browser extension.

## Workflow

1. Confirm the run is finished (`unfoldx runs result <run_id> --json` or `unfoldx_run_get` `method=result`) and note any
   available cover IDs (for YouTube 16:9 standard videos, pick or generate a 16:9 cover and pass `--cover-id` /
   `cover_id`).
2. Prepare the publish intent:
   - CLI: `unfoldx publish prepare --run-id <run_id> --platform <platform> --title "<title>" --description "<desc>" --tags '["tag1","tag2"]' [--cover-id <cover_id>] [--visibility public|friends|private] --json`
   - MCP (`--toolsets publish` or `--toolsets all`): `unfoldx_publish(method="prepare", run_id=..., platform=..., title=..., description=..., tags=[...], cover_id=..., visibility=...)`
3. Share the returned `handoff_url` with the user. If they have not installed the UnfoldX browser extension yet, direct
   them to `/connections?tab=extension` first.
4. Once the user opens `handoff_url`, the extension uploads the film (and cover), fills the title/description/tags, and
   the user clicks **Publish** in their browser.
5. Check the outcome with `unfoldx publish status <intent_id> --json` (`unfoldx_publish(method="status", intent_id=...)`)
   or `unfoldx works publications <run_id> --json` (`unfoldx_works(method="publications", run_id=...)`).
   - If the user changes their mind before publishing, run `unfoldx publish cancel <intent_id> --json`
     (`unfoldx_publish(method="cancel", intent_id=...)`).
   - If status reports `unverified`, tell the user to check the creator tab directly before assuming every field stuck.

# Changelog

## 0.11.6

- **Upload film covers** — `unfoldx covers upload RUN --file PATH… [--material-id MAT…]` validates all local paths, cover image formats, displayed dimensions and EXIF orientations (rejecting unreadable, square `square_cover`, and 9:16 `publish_cover_required` images before any upload) and material IDs upfront, preserves mixed argument order, uploads local cover images to ready materials via `upload_material`, and atomically attaches them with `POST /v2/runs/{run_id}/covers/upload` (`covers:write`, no automatic retry; `--file` also requires `materials:write`). Auto-selects each uploaded publish aspect (`3:4`, `4:3`, `16:9`) via `selected_covers_by_aspect` without generating, spending credits, publishing, rebuilding video, or duplicating the work.
- **Dependencies** — `unfoldx` now depends on `pillow>=10` (lazy-imported only for local `--file` cover preflight); HTTP transport remains stdlib-only.
- **API contract & MCP** — synced `covers_upload`, `CoverCandidate`, and `CoverState.selected_covers_by_aspect` from the platform contract, exposed `unfoldx_covers_write(method="upload")` in the `covers` toolset (redacting URLs/signatures in schema errors), and pinned `unfoldx-mcp` 0.11.6 to `unfoldx` 0.11.6.
- **Entry links** — the English README, PyPI pages, MCP Registry entry and bundled skill now point to `unfoldx.ai`; the new `README.zh-CN.md` points to `xiaokaiwu.com`.

## 0.11.5

- **One-line setup** — `uvx unfoldx@latest setup` installs the CLI and bundled UnfoldX skill, detects nine AI hosts and opens the browser for device approval. Preview with `--dry-run`. Repeated runs reuse valid credentials, skip identical files and back up locally modified or unrecognized skills before replacement. A stored credential that lacks scopes or hits a rate limit reports that error instead of starting a new login.
- **Works import** ([#31](https://github.com/unfoldx-ai/unfoldx/pull/31)) — register an externally produced video with uploaded covers and optional subtitles via `unfoldx works import`. Uploads now use the content type granted by the server.
- **API contract** ([#30](https://github.com/unfoldx-ai/unfoldx/pull/30)) — document material completion errors for invalid files and unavailable storage.
- **MCP** — `unfoldx-mcp` 0.11.5 pins `unfoldx` 0.11.5 and shares its credentials.

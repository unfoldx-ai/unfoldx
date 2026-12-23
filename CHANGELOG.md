# Changelog

## Unreleased

- **Entry links** — the English README, PyPI pages, MCP Registry entry and bundled skill now point to `unfoldx.ai`; the new `README.zh-CN.md` points to `xiaokaiwu.com`.

## 0.11.5 (unreleased)

- **One-line setup** — `uvx unfoldx@latest setup` installs the CLI and bundled UnfoldX skill, detects nine AI hosts and opens the browser for device approval. Preview with `--dry-run`. Repeated runs reuse valid credentials, skip identical files and back up locally modified or unrecognized skills before replacement. A stored credential that lacks scopes or hits a rate limit reports that error instead of starting a new login.
- **Works import** ([#31](https://github.com/unfoldx-ai/unfoldx/pull/31)) — register an externally produced video with uploaded covers and optional subtitles via `unfoldx works import`. Uploads now use the content type granted by the server.
- **API contract** ([#30](https://github.com/unfoldx-ai/unfoldx/pull/30)) — document material completion errors for invalid files and unavailable storage.
- **MCP** — `unfoldx-mcp` 0.11.5 pins `unfoldx` 0.11.5 and shares its credentials.

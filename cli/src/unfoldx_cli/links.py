"""UTM tags on links that send people back to the UnfoldX site, so a signup can be traced to the CLI or MCP server.

Only the site's own hosts are tagged (unfoldx.cn and unfoldx.ai, and xiaokaiwu.com/.cn that unfoldx.cn now
redirects to, each with its www form); dev, stage, API, asset and download hosts pass through untouched. A link
that already carries any utm_* parameter is left as it is, and the existing query (tokens included) is kept
byte for byte: the tags are appended, before any #fragment.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SITE_HOSTS = frozenset({
    "unfoldx.cn", "www.unfoldx.cn", "unfoldx.ai", "www.unfoldx.ai",
    "xiaokaiwu.com", "www.xiaokaiwu.com", "xiaokaiwu.cn", "www.xiaokaiwu.cn",
})
#: Response fields that are pages for a person to open on the site. Publish handoffs and download URLs are
#: deliberately not listed; `unfoldx login` tags its device-login page itself (utm_content=login).
LINK_KEYS = frozenset({"web_url", "approval_url"})
SOURCE = "mcp"
MEDIUM = "app"
CLI_CAMPAIGN = "unfoldx-cli"
MCP_CAMPAIGN = "unfoldx-mcp"


def with_utm(url, *, source: str, medium: str, campaign: str | None = None, content: str | None = None):
    """``url`` with utm_source/medium/campaign/content appended, when it is a site page without UTM yet."""
    if not isinstance(url, str):
        return url
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return url
    if parts.scheme not in ("http", "https") or host not in SITE_HOSTS:
        return url
    if any(key.lower().startswith("utm_") for key, _ in parse_qsl(parts.query, keep_blank_values=True)):
        return url
    tags = urlencode({key: value for key, value in (("utm_source", source), ("utm_medium", medium),
                                                    ("utm_campaign", campaign), ("utm_content", content)) if value})
    return urlunsplit(parts._replace(query=f"{parts.query}&{tags}" if parts.query else tags))


def site_link(url, campaign: str):
    """A site page handed to the user by the CLI or MCP server."""
    return with_utm(url, source=SOURCE, medium=MEDIUM, campaign=campaign)


def tag_site_links(value, campaign: str):
    """``value`` (a JSON-like structure) with every ``LINK_KEYS`` field tagged by :func:`site_link`."""
    if isinstance(value, dict):
        return {key: site_link(item, campaign) if key in LINK_KEYS and isinstance(item, str)
                else tag_site_links(item, campaign) for key, item in value.items()}
    if isinstance(value, list):
        return [tag_site_links(item, campaign) for item in value]
    return value

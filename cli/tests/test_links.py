import pytest

from unfoldx_cli.links import CLI_CAMPAIGN, MCP_CAMPAIGN, site_link, tag_site_links, with_utm

TAGS = "utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-mcp"


@pytest.mark.parametrize("url", ["https://unfoldx.ai/chat/ws_1", "https://www.unfoldx.cn/chat/ws_1",
                                 "https://unfoldx.cn/chat/ws_1", "https://www.xiaokaiwu.com/chat/ws_1"])
def test_site_pages_get_the_mcp_tags(url):
    assert site_link(url, MCP_CAMPAIGN) == f"{url}?{TAGS}"


@pytest.mark.parametrize("url", ["https://dev.unfoldx.ai/chat/abc", "https://stage.unfoldx.ai/", "https://api.unfoldx.ai/api",
                                 "https://assets.unfoldx.ai/x.png", "https://monitor.unfoldx.cn/agent",
                                 "https://example.com/unfoldx.ai", "ftp://unfoldx.ai/x", "", None, 3])
def test_other_hosts_and_values_pass_through(url):
    assert site_link(url, MCP_CAMPAIGN) == url


def test_existing_query_and_fragment_are_kept_and_tags_go_before_the_fragment():
    assert (site_link("https://unfoldx.ai/publish/1?t=a%2Bb#step", CLI_CAMPAIGN)
            == "https://unfoldx.ai/publish/1?t=a%2Bb&utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-cli#step")


def test_a_link_that_already_has_utm_is_not_overwritten():
    url = "https://unfoldx.ai/?utm_source=x&utm_medium=bio"
    assert site_link(url, MCP_CAMPAIGN) == url
    assert site_link(site_link("https://unfoldx.ai/", MCP_CAMPAIGN), CLI_CAMPAIGN) == f"https://unfoldx.ai/?{TAGS}"


def test_content_is_optional():
    assert with_utm("https://unfoldx.ai/", source="video", medium="endcard", campaign="c", content="v1") == \
        "https://unfoldx.ai/?utm_source=video&utm_medium=endcard&utm_campaign=c&utm_content=v1"


def test_only_page_fields_are_tagged_in_a_payload():
    payload = {"run": {"web_url": "https://unfoldx.ai/chat/ws_1", "handoff_url": "https://unfoldx.ai/publish/1?t=tok",
                       "verification_uri": "https://unfoldx.ai/cli-authorize"},
               "questions": [{"approval_url": "https://unfoldx.ai/chat/ws_1"}, {"approval_url": "https://dev.unfoldx.ai/chat/a"}]}
    tagged = tag_site_links(payload, MCP_CAMPAIGN)
    assert tagged["run"]["web_url"] == f"https://unfoldx.ai/chat/ws_1?{TAGS}"
    assert tagged["run"]["handoff_url"] == payload["run"]["handoff_url"]
    assert tagged["run"]["verification_uri"] == payload["run"]["verification_uri"]
    assert tagged["questions"][0]["approval_url"] == f"https://unfoldx.ai/chat/ws_1?{TAGS}"
    assert tagged["questions"][1]["approval_url"] == "https://dev.unfoldx.ai/chat/a"

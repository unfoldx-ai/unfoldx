"""unfoldx-mcp over an in-memory MCP session against the real-HTTP fake API."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import anyio
import pytest

UNFOLDX = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(UNFOLDX / "cli" / "tests")]

from fake_platform import FILM, RUN, TOKEN, serve  # noqa: E402

CORE_READS = {"unfoldx_whoami", "unfoldx_capabilities", "unfoldx_credits", "unfoldx_catalog", "unfoldx_workspaces",
              "unfoldx_run_get", "unfoldx_materials"}
CORE_WRITES = {"unfoldx_material_upload", "unfoldx_work_export", "unfoldx_run_submit", "unfoldx_run_answer",
               "unfoldx_run_cancel"}


@pytest.fixture
def platform(tmp_path, monkeypatch):
    with serve() as fake:
        monkeypatch.setenv("UNFOLDX_CONFIG_DIR", str(tmp_path / "config"))
        monkeypatch.setenv("UNFOLDX_NO_KEYRING", "1")
        monkeypatch.setenv("UNFOLDX_API_BASE", fake.base + "/api")
        monkeypatch.delenv("UNFOLDX_TOKEN", raising=False)
        yield fake


def _logged_in(platform):
    from unfoldx_cli.credentials import save_token
    save_token(platform.base + "/api", TOKEN)


def _session(action, **options):
    from mcp.client.client import Client
    from unfoldx_mcp.server import build_server

    async def run():
        async with Client(build_server(**options)) as client:
            return await action(client)
    return anyio.run(run)


def _call(name, arguments=None, **options):
    return _session(lambda client: client.call_tool(name, arguments or {}), **options)


def _status():
    return _call("unfoldx_run_get", {"method": "status", "run_id": RUN})


def test_default_server_offers_only_the_core_tools(platform):
    names = {tool.name for tool in _session(lambda client: client.list_tools()).tools}
    assert names == CORE_READS | CORE_WRITES


def test_every_tool_declares_object_schemas_and_honest_hints(platform):
    from unfoldx_mcp.contracts import TOOLSETS
    tools = {tool.name: tool for tool in _session(lambda client: client.list_tools(), toolsets=set(TOOLSETS)).tools}
    assert len(tools) == 27
    assert "superfast" not in set(TOOLSETS)
    for tool in tools.values():
        assert tool.input_schema["type"] == "object"
        assert tool.output_schema["type"] == "object" and tool.output_schema["oneOf"]
    assert all(tools[name].annotations.read_only_hint is True for name in CORE_READS)
    assert all(tools[name].annotations.read_only_hint is False for name in CORE_WRITES)
    assert tools["unfoldx_run_submit"].annotations.idempotent_hint is True  # keyed by command_id
    assert tools["unfoldx_run_cancel"].annotations.destructive_hint is True
    assert tools["unfoldx_run_get"].input_schema["properties"]["method"]["enum"] == [
        "status", "events", "questions", "result", "usage", "command"]


def test_reads_return_the_v2_envelope_as_structured_content_and_text(platform):
    _logged_in(platform)
    platform.run_states = ["waiting_input"]
    status = _status()
    assert status.is_error is False
    assert status.structured_content["schema"] == "unfoldx.v2" and status.structured_content["ok"] is True
    assert status.structured_content["data"]["question"]["approval_url"].endswith("/chat/abc123")
    assert json.loads(status.content[0].text) == status.structured_content


def test_site_pages_handed_to_the_user_carry_the_mcp_utm_tags(platform):
    _logged_in(platform)
    platform.run_states = ["waiting_input"]
    data = _status().structured_content["data"]
    assert data["web_url"] == "https://unfoldx.ai/chat/ws_abc123?utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-mcp"
    # dev links are not the public site and stay as the API sent them
    assert data["question"]["approval_url"] == "https://dev.unfoldx.ai/chat/abc123"


def test_credits_tell_the_agent_how_much_it_may_approve_alone(platform):
    _logged_in(platform)
    credits = _call("unfoldx_credits")
    assert credits.is_error is False, credits.structured_content
    assert credits.structured_content["data"]["auto_approve_limit"] == 300
    assert credits.structured_content["data"]["credential"]["window"] == "rolling_24h"


def test_capabilities_with_fields_this_client_does_not_know_still_come_back(platform):
    _logged_in(platform)
    capabilities = _call("unfoldx_capabilities")
    assert capabilities.is_error is False, capabilities.structured_content
    assert capabilities.structured_content["data"]["skills"][0]["id"] == "explain"


def test_whoami_returns_the_active_credential_including_in_readonly_mode(platform):
    _logged_in(platform)
    me = _call("unfoldx_whoami")
    assert me.is_error is False, me.structured_content
    assert me.structured_content["data"]["credential_id"] == "cred_0123456789abcdef"
    assert me.structured_content["data"]["client_name"] == "unfoldx-cli test"
    assert me.structured_content["data"]["revoked"] is False

    readonly_tools = {t.name: t for t in _session(lambda c: c.list_tools(), read_only=True).tools}
    assert "unfoldx_whoami" in readonly_tools
    assert readonly_tools["unfoldx_whoami"].annotations.read_only_hint is True
    assert readonly_tools["unfoldx_whoami"].annotations.destructive_hint is False
    assert readonly_tools["unfoldx_whoami"].annotations.idempotent_hint is True
    assert "capabilities:read" in readonly_tools["unfoldx_whoami"].description
    readonly_me = _call("unfoldx_whoami", read_only=True)
    assert readonly_me.is_error is False, readonly_me.structured_content
    assert readonly_me.structured_content["data"]["credential_id"] == "cred_0123456789abcdef"


def test_capabilities_accepts_production_payload_with_all_published_scopes(platform, monkeypatch):
    _logged_in(platform)
    original = platform.handle
    production_capabilities = {
        "api": "unfoldx.v2",
        "min_client_version": "0.6.0",
        "budget": {"daily_credit_cap": 1000, "route_credit_cap": 300},
        "scopes": [
            "capabilities:read", "materials:write", "runs:create", "runs:read", "runs:answer", "runs:cancel",
            "artifacts:read", "usage:read", "publish:confirm", "materials:read",
            "covers:write", "speech:write", "settings:read", "settings:write",
            "brands:read", "brands:write", "share:write",
            "topics:read", "topics:write", "schedules:read", "schedules:write",
            "publish:read", "publish:write",
            "analytics:read",  # future server scope must not break older MCP clients
        ],
        "operations": [
            "GET /capabilities", "GET /me", "DELETE /me",
            "GET /brands", "POST /brands",
            "GET /topics", "POST /topics/subscriptions",
            "GET /schedules", "POST /schedules",
            "POST /publish-intents", "GET /publish-intents/{id}",
        ],
        "routes": [
            {"route": "template", "label": "模板制作", "label_en": "Template"},
            {"route": "fine", "label": "精细制作", "label_en": "Fine"},
            {"route": "fast", "label": "极速成片", "label_en": "Fast"},
        ],
        "skills": [
            {
                "id": "explain_material",
                "title": "把资料讲成视频",
                "says": "把这份资料做成一条讲解视频",
                "roles": ["kai", "jiang"],
                "routes": ["template", "fine"],
                "needs": ["upload_material", "route_propose"],
                "paid": True,
                "examples": [
                    {
                        "text": "把这份财报 PDF 做成 2 分钟讲解视频",
                        "title": "财报一图看懂",
                        "poster": "https://cdn.example.invalid/poster.jpg",
                        "video": "https://cdn.example.invalid/demo.mp4",
                    },
                ],
            },
            {
                "id": "viral_film",
                "title": "爆款短视频",
                "says": "帮我做一条爆款风格短视频",
                "roles": ["jiang"],
                "routes": ["fast"],
                "needs": ["route_propose"],
                "paid": True,
                "examples": [
                    {
                        "text": "讲清楚为什么咖啡越喝越困",
                        "title": "咖啡为什么越喝越困",
                        "poster": "https://cdn.example.invalid/coffee.jpg",
                    },
                ],
            },
            {
                "id": "publish_film",
                "title": "发布成片",
                "says": "帮我把这条视频发布到抖音",
                "roles": ["chuan"],
                "routes": [],
                "needs": ["publish_prepare"],
                "paid": False,
                "examples": [{"text": "把最新一条视频发到抖音"}],
            },
        ],
    }

    def handle(method, path, query, headers, body):
        if path == "/api/v2/capabilities":
            return platform.envelope(production_capabilities)
        return original(method, path, query, headers, body)

    monkeypatch.setattr(platform, "handle", handle)
    capabilities = _call("unfoldx_capabilities")
    assert capabilities.is_error is False, capabilities.structured_content
    data = capabilities.structured_content["data"]
    assert data["min_client_version"] == "0.6.0"
    assert {"topics:read", "schedules:write", "publish:write", "analytics:read"} <= set(data["scopes"])
    assert "POST /publish-intents" in data["operations"]
    assert [s["id"] for s in data["skills"]] == ["explain_material", "viral_film", "publish_film"]


def test_business_failures_are_tool_errors_with_the_same_envelope(platform):
    missing = _status()
    assert missing.is_error is True and missing.structured_content["error"]["code"] == "not_logged_in"
    assert "unfoldx login" in missing.structured_content["error"]["message"]

    _logged_in(platform)
    refused = _call("unfoldx_workspaces", {"method": "list"})
    assert refused.is_error is True and refused.structured_content["ok"] is False
    assert refused.structured_content["error"]["code"] == "insufficient_scope"
    assert json.loads(refused.content[0].text) == refused.structured_content
    assert TOKEN not in refused.content[0].text


def test_submit_answer_and_cancel_go_through_the_same_api(platform, tmp_path):
    _logged_in(platform)
    notes = tmp_path / "notes.md"
    notes.write_text("# 量子纠缠", encoding="utf-8")
    material = _call("unfoldx_material_upload", {"path": str(notes)})
    assert material.is_error is False and material.structured_content["data"]["state"] == "ready"
    material_id = material.structured_content["data"]["material_id"]

    first = _call("unfoldx_run_submit", {"goal": "讲清楚量子纠缠", "material_ids": [material_id], "command_id": "mcp-known-first-001"})
    data = first.structured_content["data"]
    assert data["run"]["run_id"] == RUN and data["command_id"] == "mcp-known-first-001"
    again = _call("unfoldx_run_submit", {"goal": "讲清楚量子纠缠", "material_ids": [material_id],
                                         "command_id": data["command_id"]})
    assert again.structured_content["data"]["idempotent_replay"] is True

    platform.over_budget = True
    held = _call("unfoldx_run_answer", {"run_id": RUN, "question_id": "q-route", "answer": {
        "action": "choose_route", "route": "template", "quote_ref": "qr-template", "execution_mode": "autonomous"}})
    assert held.is_error is True and held.structured_content["error"]["code"] == "approval_required"
    assert held.structured_content["error"]["details"]["approval_url"].endswith("/chat/abc123")

    cancelled = _call("unfoldx_run_cancel", {"run_id": RUN})
    assert cancelled.structured_content["data"]["run"]["state"] == "cancelled"


def test_sdk_argument_errors_keep_the_public_envelope(platform):
    _logged_in(platform)
    result = _call('unfoldx_run_get', {'method': 'events', 'run_id': RUN, 'after_seq': -1})
    assert result.is_error is True
    assert result.structured_content['error']['code'] == 'invalid_arguments'
    result = _call('unfoldx_run_get', {'run_id': RUN})
    assert result.is_error is True
    assert result.structured_content['ok'] is False
    assert result.structured_content['error']['code'] == 'invalid_arguments'
    assert json.loads(result.content[0].text) == result.structured_content


def test_submit_requires_a_known_command_id_before_any_write(platform):
    _logged_in(platform)
    r=_call('unfoldx_run_submit',{'goal':'不能因丢响应重开任务'})
    assert r.is_error and r.structured_content['error']['code']=='invalid_arguments'
    assert not platform.commands


def test_lost_submit_response_preserves_identity_and_reports_transport_error(platform, monkeypatch):
    _logged_in(platform)
    from unfoldx_cli import api
    monkeypatch.setattr(api.time, 'sleep', lambda _: None)
    platform.disconnects = 3
    args = {'goal': '断连测试', 'command_id': 'mcp-disconnect-001'}
    error = _call('unfoldx_run_submit', args)
    assert error.is_error and error.structured_content['error']['code'] == 'connection_failed'
    assert error.structured_content['error']['details']['command_id'] == args['command_id']
    found = _call('unfoldx_run_get', {'method': 'command', 'command_id': args['command_id']})
    assert found.structured_content['data']['run_id'] == RUN
    retried = _call('unfoldx_run_submit', args)
    assert retried.structured_content['data']['idempotent_replay'] and len(platform.commands) == 1


def test_output_schema_rejects_a_malformed_server_run(platform, monkeypatch):
    _logged_in(platform)
    original = platform.handle
    def invalid(method, path, query, headers, body):
        if path.endswith('/' + RUN):
            return platform.envelope({'run_id': RUN, 'state': 'invented'})
        return original(method, path, query, headers, body)
    monkeypatch.setattr(platform, 'handle', invalid)
    result = _status()
    assert result.is_error and result.structured_content['error']['code'] == 'invalid_response'


def test_a_route_card_offering_four_angles_comes_back_to_the_agent(platform):
    _logged_in(platform)
    platform.run_states = ["waiting_input"]
    platform.angles = [{"id": f"angle-{n}", "title": f"角度 {n}", "pitch": "换个切入点"} for n in range(1, 5)]
    result = _call("unfoldx_run_get", {"method": "questions", "run_id": RUN})
    assert not result.is_error, result.structured_content
    card = result.structured_content["data"]["questions"][0]["route_choice"]
    assert [angle["id"] for angle in card["angles"]] == ["angle-1", "angle-2", "angle-3", "angle-4"]


def test_resource_tools_validate_before_writing_and_explain_scopes(platform):
    from unfoldx_mcp.contracts import TOOLSETS
    _logged_in(platform)
    tools={t.name:t for t in _session(lambda c:c.list_tools(), toolsets=set(TOOLSETS)).tools}
    assert tools['unfoldx_works'].annotations.read_only_hint
    assert tools['unfoldx_share_write'].annotations.destructive_hint
    assert 'settings:write' in tools['unfoldx_settings_update'].description
    result=_call('unfoldx_share_write',{'method':'revoke','run_id':RUN,'confirm':False}, toolsets={'shares'})
    assert result.is_error and result.structured_content['error']['code']=='invalid_arguments'
    assert not any(method=='DELETE' for method,path,body in platform.requests)


def test_readonly_toolsets_exclude_writes_and_refuse_direct_calls(platform):
    _logged_in(platform)
    names={t.name for t in _session(lambda c:c.list_tools(), toolsets={'shares'}, read_only=True).tools}
    assert names == {'unfoldx_share_get'}
    refused=_call('unfoldx_share_write',{'method':'revoke','run_id':RUN,'confirm':True}, toolsets={'shares'}, read_only=True)
    assert refused.is_error and refused.structured_content['error']['code']=='tool_disabled'
    assert _call('unfoldx_run_submit',{'goal':'x','command_id':'mcp-off-0001'}, toolsets={'shares'}).structured_content[
        'error']['code']=='tool_disabled'
    assert not any(method in ('DELETE', 'POST') for method,path,body in platform.requests)


def test_memory_deletes_publishing_and_platform_logins_are_not_tools(platform):
    from unfoldx_mcp.contracts import TOOLSETS
    _logged_in(platform)
    names={t.name for t in _session(lambda c:c.list_tools(), toolsets=set(TOOLSETS)).tools}
    assert not {n for n in names if 'memory' in n or 'login' in n or 'publishing' in n or n.endswith('_delete')}
    refused=_call('unfoldx_memory_show',{})
    assert refused.is_error and refused.structured_content['error']['code']=='unknown_tool'


def test_every_request_says_it_comes_from_the_mcp_server(platform, tmp_path):
    _logged_in(platform)
    notes = tmp_path / "notes.md"
    notes.write_text("# 量子纠缠", encoding="utf-8")
    assert _call("unfoldx_material_upload", {"path": str(notes)}).is_error is False
    assert _status().is_error is False
    assert platform.objects and len(platform.clients) >= 4
    assert set(platform.clients) == {"mcp"}


def test_work_export_saves_the_film_and_never_overwrites_by_default(platform, tmp_path, monkeypatch):
    _logged_in(platform)
    original = platform.handle
    def handle(method, path, query, headers, body):
        if path == f'/api/v2/works/{RUN}/exports':
            return platform.envelope({'run_id': RUN, 'metadata': {'title': '月相'}, 'unavailable': [], 'note': None,
                                      'files': [{'role': 'video', 'filename': 'moon.mp4',
                                                 'url': platform.base + '/files/film.mp4'}]})
        if path == '/files/film.mp4':
            return 200, FILM
        return original(method, path, query, headers, body)
    monkeypatch.setattr(platform, 'handle', handle)
    args = {'run_id': RUN, 'format': 'video', 'out': str(tmp_path / 'out')}
    saved = _call('unfoldx_work_export', args)
    assert saved.is_error is False, saved.structured_content
    assert Path(saved.structured_content['data']['files'][0]['path']).read_bytes() == FILM
    again = _call('unfoldx_work_export', args)
    assert again.is_error and again.structured_content['error']['code'] == 'file_exists'
    extra = _call('unfoldx_work_export', {**args, 'bogus': 1})
    assert extra.is_error and extra.structured_content['error']['code'] == 'invalid_arguments'


def test_a_response_is_checked_against_the_method_that_was_called(platform, monkeypatch):
    _logged_in(platform)
    original = platform.handle
    def events_shaped(method, path, query, headers, body):
        if path == f'/api/v2/runs/{RUN}':
            return original(method, f'/api/v2/runs/{RUN}/events', {'after_seq': ['0']}, headers, body)
        return original(method, path, query, headers, body)
    monkeypatch.setattr(platform, 'handle', events_shaped)
    assert _status().structured_content['error']['code'] == 'invalid_response'


def test_topics_and_schedules_are_their_own_toolsets(platform):
    from unfoldx_mcp.contracts import TOOLSETS
    assert {"topics", "schedules"} <= set(TOOLSETS)
    names = {tool.name for tool in _session(lambda client: client.list_tools(), toolsets={"topics", "schedules"}).tools}
    assert {"unfoldx_topics", "unfoldx_schedules"} <= names
    assert "unfoldx_run_submit" not in names


SCHEDULE = {
    "method": "create", "title": "每日选题简报",
    "frequency": {"kind": "daily", "time": "09:00", "timezone": "Asia/Shanghai"},
    "scope": {"topic_ids": ["t-agent"], "event_ids": [], "text": ""},
    "deliverable": {"kind": "brief", "angles": 3, "plan": True, "language": "Chinese", "reply_language": "zh"},
    "notify": "important",
}


def test_the_schedules_tool_lists_a_task_it_created(platform):
    _logged_in(platform)
    created = _call("unfoldx_schedules", SCHEDULE, toolsets={"schedules"})
    assert created.is_error is False and created.structured_content["data"]["schedule_id"] == 1
    listed = _call("unfoldx_schedules", {"method": "list"}, toolsets={"schedules"})
    assert [row["title"] for row in listed.structured_content["data"]["schedules"]] == ["每日选题简报"]


@pytest.mark.parametrize("field,required", [("scope", "event_ids"), ("deliverable", "reply_language")])
def test_schedules_rejects_an_incomplete_nested_object_before_creating(platform, field, required):
    _logged_in(platform)
    fields = {key: value for key, value in SCHEDULE[field].items() if key != required}
    result = _call("unfoldx_schedules", {**SCHEDULE, field: fields}, toolsets={"schedules"})
    assert result.is_error and result.structured_content["error"]["code"] == "invalid_arguments"
    listed = _call("unfoldx_schedules", {"method": "list"}, toolsets={"schedules"})
    assert listed.structured_content["data"]["schedules"] == []


def test_schedules_rejects_a_brief_with_too_many_angles(platform):
    _logged_in(platform)
    result = _call("unfoldx_schedules", {**SCHEDULE, "deliverable": {**SCHEDULE["deliverable"], "angles": 6}},
                   toolsets={"schedules"})
    assert result.is_error and result.structured_content["error"]["code"] == "invalid_arguments"
    listed = _call("unfoldx_schedules", {"method": "list"}, toolsets={"schedules"})
    assert listed.structured_content["data"]["schedules"] == []


def test_readonly_can_read_topics_and_schedules_without_exposing_their_writes(platform):
    _logged_in(platform)
    options = {"toolsets": {"topics", "schedules"}, "read_only": True}
    tools = {tool.name: tool for tool in _session(lambda client: client.list_tools(), **options).tools}
    assert tools["unfoldx_topics"].input_schema["properties"]["method"]["enum"] == ["list"]
    assert tools["unfoldx_schedules"].input_schema["properties"]["method"]["enum"] == ["list", "get", "runs"]
    for name in tools:
        assert tools[name].annotations.read_only_hint is True
        assert _call(name, {"method": "list"}, **options).structured_content["ok"] is True
    refused = _call("unfoldx_schedules", SCHEDULE, **options)
    assert refused.is_error and refused.structured_content["error"]["code"] == "tool_disabled"
    assert _call("unfoldx_schedules", {"method": "list"}, **options).structured_content["data"]["schedules"] == []


def test_publish_tool_prepares_outside_the_web_card(platform):
    _logged_in(platform)
    from unfoldx_mcp.contracts import TOOLSETS
    assert "publish" in set(TOOLSETS)
    prepared = _call("unfoldx_publish", {"method": "prepare", "run_id": RUN, "platform": "douyin",
                                         "title": "一个 am｜五个关于爱的词",
                                         "tags": ["英语单词"]}, toolsets={"publish"})
    assert prepared.is_error is False, prepared.content
    intent = prepared.structured_content["data"]
    assert intent["state"] == "created" and intent["handoff_url"]
    status = _call("unfoldx_publish", {"method": "status", "intent_id": intent["intent_id"]}, toolsets={"publish"})
    assert status.structured_content["data"]["intent_id"] == intent["intent_id"]


def test_run_submit_and_answer_accept_scene_style_orientation_language_and_auto_approve(platform):
    _logged_in(platform)
    submitted = _call("unfoldx_run_submit", {
        "command_id": "cmd-mcp-scene-01",
        "goal": "讲清楚毛利率",
        "scene_choice": "finance",
        "style_choice": "finance-ledger",
        "orientation": "vertical",
        "language": "Chinese",
        "auto_approve": True,
    })
    assert submitted.is_error is False, submitted.structured_content
    answered = _call("unfoldx_run_answer", {
        "run_id": RUN,
        "question_id": "q-route",
        "answer": {
            "action": "choose_route",
            "route": "fine",
            "quote_ref": "qr-1",
            "execution_mode": "autonomous",
            "style_id": "finance-ledger",
            "orientation": "vertical",
            "language": "中文",
        },
    })
    assert answered.is_error is False, answered.structured_content


def test_catalog_styles_accepts_clean_payload_and_instructions_hide_engine_names(platform):
    _logged_in(platform)
    catalog = _call("unfoldx_catalog", {"method": "styles"})
    assert catalog.is_error is False, catalog.structured_content
    data = catalog.structured_content["data"]
    assert [s["id"] for s in data["styles"]] == ["finance-ledger", "ppt-slides", "cinematic-pro"]
    assert data["scenes"][0]["fast_styles"] == ["finance-ledger"]

    from unfoldx_mcp.server import INSTRUCTIONS
    lowered = INSTRUCTIONS.lower()
    for forbidden in ("json_kit", "json-video-kit", "non-pro json"):
        assert forbidden not in lowered


def test_work_import_needs_a_command_id_and_repeats_as_the_same_work(platform):
    _logged_in(platform)
    body = {"video_material_id": "mat_film", "cover_material_ids": ["mat_tall"]}
    unkeyed = _call("unfoldx_work_import", body, toolsets={"works"})
    assert unkeyed.is_error and unkeyed.structured_content["error"]["code"] == "invalid_arguments"
    assert not platform.imports
    first = _call("unfoldx_work_import", {**body, "command_id": "mcp-import-0001"}, toolsets={"works"})
    assert first.is_error is False, first.content
    again = _call("unfoldx_work_import", {**body, "command_id": "mcp-import-0001"}, toolsets={"works"})
    assert again.structured_content["data"]["idempotent_replay"] is True
    assert again.structured_content["data"]["run"]["run_id"] == first.structured_content["data"]["run"]["run_id"]
    assert len(platform.imports) == 1


def test_mcp_language_enum_unified_for_submit_questions_and_answer(platform, monkeypatch):
    _logged_in(platform)
    original_question = platform.question

    def legacy_question():
        q = original_question()
        q["answer_schema"] = {
            "type": "object",
            "properties": {"language": {"enum": ["中文", "英文"]}},
        }
        return q

    monkeypatch.setattr(platform, "question", legacy_question)
    qs = _call("unfoldx_run_get", {"method": "questions", "run_id": RUN})
    assert qs.is_error is False, qs.structured_content
    lang_enum = qs.structured_content["data"]["questions"][0]["answer_schema"]["properties"]["language"]["enum"]
    assert set(["English", "en", "Chinese", "zh"]) <= set(lang_enum)

    for i, (raw, expected_submit, expected_answer) in enumerate((
        ("English", "English", "英文"),
        ("en", "English", "英文"),
        ("Chinese", "Chinese", "中文"),
        ("zh", "Chinese", "中文"),
    )):
        submitted = _call("unfoldx_run_submit", {
            "command_id": f"cmd-lang-unified-{i:02d}",
            "goal": "Explain compounding",
            "language": raw,
        })
        assert submitted.is_error is False, (raw, submitted.structured_content)
        assert platform.commands[f"cmd-lang-unified-{i:02d}"]["language"] == expected_submit

        answered = _call("unfoldx_run_answer", {
            "run_id": RUN,
            "question_id": "q-route",
            "answer": {
                "action": "choose_route",
                "route": "template",
                "quote_ref": "qr-template",
                "execution_mode": "autonomous",
                "language": raw,
            },
        })
        assert answered.is_error is False, (raw, answered.structured_content)
        assert platform.answers[-1]["answer"]["language"] == expected_answer


def test_mcp_instructions_and_openapi_have_no_hardcoded_chinese_and_support_x_and_youtube(platform):
    import re
    from unfoldx_mcp.server import INSTRUCTIONS
    from unfoldx_cli.resources import DOCUMENT

    assert "小开物" not in INSTRUCTIONS
    covers_desc = DOCUMENT["paths"]["/v2/runs/{run_id}/covers"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]["labels"]["description"]
    assert not re.search(r"[\u4e00-\u9fff]", covers_desc), covers_desc

    _logged_in(platform)
    for plat in ("x", "youtube"):
        prepared = _call("unfoldx_publish", {
            "method": "prepare",
            "run_id": RUN,
            "platform": plat,
            "title": "Standard 16:9 video",
            "cover_id": "cov_16x9",
        }, toolsets={"publish"})
        assert prepared.is_error is False, (plat, prepared.structured_content)
        assert prepared.structured_content["data"]["platform"] == plat

    bad = _call("unfoldx_publish", {
        "method": "prepare",
        "run_id": RUN,
        "platform": "unknown_site",
        "title": "Bad",
    }, toolsets={"publish"})
    assert bad.is_error is True and bad.structured_content["error"]["code"] == "invalid_arguments"


def test_publish_skill_aligns_with_unfoldx_publish_and_global_platforms():
    import re
    skill = (UNFOLDX / "skills" / "publish-with-extension" / "SKILL.md").read_text(encoding="utf-8")
    assert "unfoldx_publish" in skill
    assert "unfoldx publish prepare" in skill
    assert "core,publish,works,covers" in skill
    assert "does not exist" not in skill
    assert "cannot publish" not in skill.lower()
    assert "youtube" in skill.lower() and "16:9" in skill
    assert "`x`" in skill.lower() or "twitter" in skill.lower()
    assert not re.search(r"[\u4e00-\u9fff]", skill)


def test_mcp_answer_strict_legacy_and_new_cards_and_consistent_question_surfaces(platform):
    _logged_in(platform)
    platform.strict_question_language = True
    platform.run_includes_question = True

    platform.question_language_enum = ["中文", "英文"]
    direct = _call("unfoldx_run_answer", {
        "run_id": RUN,
        "question_id": "q-route",
        "answer": {
            "action": "choose_route",
            "route": "template",
            "quote_ref": "qr-template",
            "execution_mode": "autonomous",
            "language": "English",
        },
    })
    assert direct.is_error is False, direct.structured_content
    assert platform.answers[-1]["answer"]["language"] == "英文"
    run_q = direct.structured_content["data"]["run"]["question"]
    assert run_q["answer_schema"]["properties"]["language"]["enum"] == ["English", "en", "Chinese", "zh"]
    assert run_q["answer_examples"][0]["language"] == "Chinese"

    submitted = _call("unfoldx_run_submit", {"command_id": "cmd-run-q-01", "goal": "Explain physics"})
    assert submitted.is_error is False, submitted.structured_content
    sub_q = submitted.structured_content["data"]["run"]["question"]
    assert sub_q["answer_schema"]["properties"]["language"]["enum"] == ["English", "en", "Chinese", "zh"]
    assert sub_q["answer_examples"][0]["language"] == "Chinese"

    platform.question_language_enum = ["English", "Chinese"]
    new_ans = _call("unfoldx_run_answer", {
        "run_id": RUN,
        "question_id": "q-route",
        "answer": {
            "action": "choose_route",
            "route": "template",
            "quote_ref": "qr-template",
            "execution_mode": "autonomous",
            "language": "中文",
        },
    })
    assert new_ans.is_error is False, new_ans.structured_content
    assert platform.answers[-1]["answer"]["language"] == "Chinese"

    platform.question_language_enum = ["中文"]
    single_q = _call("unfoldx_run_get", {"method": "questions", "run_id": RUN})
    assert single_q.structured_content["data"]["questions"][0]["answer_schema"]["properties"]["language"]["enum"] == ["Chinese", "zh"]


def test_covers_write_upload_binds_material_ids_without_retry_and_rejects_urls(platform, monkeypatch):
    _logged_in(platform)
    tools = {t.name: t for t in _session(lambda c: c.list_tools(), toolsets={"covers"}).tools}
    assert "upload" in tools["unfoldx_covers_write"].input_schema["properties"]["method"]["enum"]
    assert "cover_material_ids" in tools["unfoldx_covers_write"].input_schema["properties"]

    bad_url = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": ["https://example.com/cover.jpg?X-Amz-Signature=SECRET_SIG_999"],
    }, toolsets={"covers"})
    assert bad_url.is_error and bad_url.structured_content["error"]["code"] == "invalid_arguments"
    assert "SECRET_SIG_999" not in bad_url.content[0].text and "https://" not in bad_url.content[0].text
    assert platform.cover_uploads == []

    dup_urls = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": [
            "https://example.com/cover.jpg?X-Amz-Signature=DUP_SIG_111",
            "https://example.com/cover.jpg?X-Amz-Signature=DUP_SIG_111",
        ],
    }, toolsets={"covers"})
    assert dup_urls.is_error and dup_urls.structured_content["error"]["code"] == "invalid_arguments"
    for text in (dup_urls.content[0].text, json.dumps(dup_urls.structured_content)):
        assert "DUP_SIG_111" not in text and "https://" not in text and "X-Amz-Signature" not in text

    too_many_urls = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": [f"https://example.com/c{i}.jpg?token=MANY_SIG_{i}" for i in range(9)],
    }, toolsets={"covers"})
    assert too_many_urls.is_error and too_many_urls.structured_content["error"]["code"] == "invalid_arguments"
    for text in (too_many_urls.content[0].text, json.dumps(too_many_urls.structured_content)):
        assert "MANY_SIG_" not in text and "https://" not in text and "token=" not in text

    wrong_type_url = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": "https://example.com/c.jpg?sig=TYPE_SIG_777",
    }, toolsets={"covers"})
    assert wrong_type_url.is_error and wrong_type_url.structured_content["error"]["code"] == "invalid_arguments"
    for text in (wrong_type_url.content[0].text, json.dumps(wrong_type_url.structured_content)):
        assert "TYPE_SIG_777" not in text and "https://" not in text and "sig=" not in text

    empty = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": [],
    }, toolsets={"covers"})
    assert empty.is_error and empty.structured_content["error"]["code"] == "invalid_arguments"

    ok = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": ["mat_0001", "mat_0002"],
    }, toolsets={"covers"})
    assert ok.is_error is False, ok.structured_content
    assert ok.structured_content["data"]["selected_covers_by_aspect"] == {"16:9": "cov_0", "3:4": "cov_1"}
    assert platform.cover_uploads[-1] == (RUN, {"cover_material_ids": ["mat_0001", "mat_0002"]})

    from unfoldx_cli import api
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    platform.cover_upload_failures = 1
    before = len([req for req in platform.requests if req[0] == "POST" and req[1] == f"/api/v2/runs/{RUN}/covers/upload"])
    failed = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": ["mat_0003"],
    }, toolsets={"covers"})
    assert failed.is_error and failed.structured_content["error"]["code"] == "internal_error"
    after = len([req for req in platform.requests if req[0] == "POST" and req[1] == f"/api/v2/runs/{RUN}/covers/upload"])
    assert after - before == 1

    refused = _call("unfoldx_covers_write", {
        "method": "upload",
        "run_id": RUN,
        "cover_material_ids": ["mat_0001"],
    }, toolsets={"covers"}, read_only=True)
    assert refused.is_error and refused.structured_content["error"]["code"] == "tool_disabled"



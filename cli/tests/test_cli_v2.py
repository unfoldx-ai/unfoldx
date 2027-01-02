"""unfoldx CLI v2 against a real-HTTP stand-in of /api/v2: login, exit codes, wait, download."""

from __future__ import annotations

import hashlib
import json
import stat

from fake_platform import FILM, RUN, TOKEN


def _login(cli):
    code, out, err = cli("login", "--client-name", "unfoldx-cli test")
    assert code == 0, out
    return out, err


def test_login_stores_the_token_privately_and_never_prints_it(cli, platform, tmp_path):
    out, err = _login(cli)
    assert out["schema"] == "unfoldx.v2" and out["ok"] is True
    assert out["data"]["credential_id"] == "cred_0123456789abcdef"
    assert "cli-authorize?code=ABCD-EFGH" in err
    stored = tmp_path / "config" / "credentials.json"
    assert stat.S_IMODE(stored.stat().st_mode) == 0o600
    assert TOKEN not in json.dumps(out) and TOKEN not in err
    assert [body for method, path, body in platform.requests if path.endswith("/auth/device")] == [
        {"client_name": "unfoldx-cli test"}]

    code, me, _ = cli("whoami")
    assert code == 0 and me["data"]["credential_id"] == "cred_0123456789abcdef"


def test_login_page_on_the_public_site_carries_the_cli_utm_tags(cli, platform):
    platform.site = "https://www.xiaokaiwu.com"
    _, err = _login(cli)
    assert ("https://www.xiaokaiwu.com/cli-authorize?code=ABCD-EFGH"
            "&utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-cli&utm_content=login") in err


def test_login_keeps_polling_through_a_transient_server_error(cli, platform):
    platform.token_hiccups = 2
    out, _ = _login(cli)
    assert out["data"]["credential_id"] == "cred_0123456789abcdef"


def test_login_name_option_passes_custom_client_name(cli, platform):
    code, out, _ = cli("login", "--name", "  WorkBuddy MacBook  ")
    assert code == 0, out
    assert [body for method, path, body in platform.requests if path.endswith("/auth/device")] == [
        {"client_name": "WorkBuddy MacBook"}]


def test_login_without_name_uses_default_version_and_hostname(cli, platform, monkeypatch):
    from unfoldx_cli import __version__, commands
    monkeypatch.setattr(commands.socket, "gethostname", lambda: "dev-macbook.local")
    code, out, _ = cli("login")
    assert code == 0, out
    assert [body for method, path, body in platform.requests if path.endswith("/auth/device")] == [
        {"client_name": f"unfoldx-cli {__version__} @ dev-macbook.local"[:80]}]

    long_host = "h" * 100
    monkeypatch.setattr(commands.socket, "gethostname", lambda: long_host)
    code, out, _ = cli("login")
    assert code == 0, out
    sent = [body for method, path, body in platform.requests if path.endswith("/auth/device")][-1]["client_name"]
    assert len(sent) == 80 and sent.startswith(f"unfoldx-cli {__version__} @ ")


def test_login_rejects_empty_control_or_overlong_name(cli, platform):
    for bad in ("", "   ", "WorkBuddy\nMacBook", "bad\x00name", "x" * 81):
        code, out, _ = cli("login", "--name", bad)
        assert code == 2, (bad, code, out)
        assert out["error"]["type"] == "usage" and out["error"]["code"] == "invalid_arguments"
    assert platform.requests == []


def test_catalogs_styles_renders_clean_styles_without_internal_fields(cli, platform, capsys):
    _login(cli)
    code, out, _ = cli("catalogs", "styles")
    assert code == 0, out
    assert [s["id"] for s in out["data"]["styles"]] == ["finance-ledger", "ppt-slides", "cinematic-pro"]
    assert out["data"]["scenes"][0]["id"] == "finance"
    from unfoldx_cli.output import Emitter
    Emitter(False).result(out["data"])
    text = capsys.readouterr().out
    assert "finance-ledger  财经账本" in text and "cinematic-pro  电影感" in text


def test_a_dropped_connection_is_retried(cli, platform, monkeypatch):
    _login(cli)
    from unfoldx_cli import api
    monkeypatch.setattr(api.time, "sleep", lambda _seconds: None)
    platform.disconnects = 1
    code, result, _ = cli('runs', 'submit', '--goal', '响应丢失恢复', '--command-id', 'cli-disconnect-001')
    assert code == 0 and result['data']['idempotent_replay']
    assert len(platform.commands) == 1


def test_server_errors_keep_their_type_code_and_exit_code(cli):
    code, out, _ = cli("whoami")
    assert code == 3 and out["error"]["type"] == "auth_failed" and out["error"]["code"] == "not_logged_in"

    _login(cli)
    code, out, _ = cli("workspaces", "list")
    assert code == 3 and out["error"]["code"] == "insufficient_scope"
    code, out, _ = cli("runs", "status", "run_missing")
    assert code == 5 and out["error"]["type"] == "not_found"


def test_wait_stops_at_a_question_with_its_approval_link(cli, platform):
    _login(cli)
    code, out, err = cli("runs", "wait", RUN, "--interval", "0")
    assert code == 5 and out["error"]["type"] == "needs_input" and out["error"]["code"] == "question_open"
    assert out["error"]["details"]["question"]["approval_url"] == "https://dev.unfoldx.ai/chat/abc123"
    assert "正在写脚本" in err


def test_wait_on_a_run_waiting_with_no_question_it_can_answer_points_to_the_page(cli, platform):
    """API v2 answers waiting_input with question null when the run waits on something only the page shows."""
    _login(cli)
    platform.open_question = False
    code, out, err = cli("runs", "wait", RUN, "--interval", "0")
    assert code == 5 and (out["error"]["type"], out["error"]["code"]) == ("needs_input", "no_open_question")
    assert out["error"]["details"]["web_url"] == "https://unfoldx.ai/chat/ws_abc123?utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-cli"
    assert "https://unfoldx.ai/chat/ws_abc123?utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-cli." in out["error"]["message"]


def test_wait_returns_the_result_and_download_writes_the_film(cli, platform, tmp_path):
    _login(cli)
    platform.run_states = ["running", "completed"]
    code, out, _ = cli("runs", "wait", RUN, "--interval", "0")
    assert code == 0 and out["data"]["result"]["artifacts"][0]["artifact_id"] == f"{RUN}.video"

    code, out, _ = cli("artifacts", "download", f"{RUN}.video", "--out", str(tmp_path / "films"))
    assert code == 0
    saved = tmp_path / "films" / RUN / "abc123.mp4"
    assert saved.read_bytes() == FILM
    assert out["data"]["sha256"] == hashlib.sha256(FILM).hexdigest() and out["data"]["bytes"] == len(FILM)
    assert "sig=1" not in json.dumps(out)


def test_logout_revokes_the_credential_on_the_server_and_forgets_it(cli, platform, tmp_path):
    _login(cli)
    code, out, _ = cli("logout")
    assert code == 0 and out["data"] == {"logged_out": True, "revoked_on_server": True}
    assert platform.revoked
    assert "tokens" not in json.loads((tmp_path / "config" / "credentials.json").read_text()) or \
        not json.loads((tmp_path / "config" / "credentials.json").read_text())["tokens"]
    code, out, _ = cli("whoami")
    assert code == 3 and out["error"]["code"] == "not_logged_in"


def test_a_token_is_bound_to_the_api_it_was_issued_by(cli, platform, monkeypatch):
    _login(cli)
    monkeypatch.setenv("UNFOLDX_API_BASE", "https://api.unfoldx.ai/api")
    code, out, _ = cli("whoami")
    assert code == 3 and out["error"]["code"] == "not_logged_in"


def test_without_settings_the_cli_talks_to_production(cli, monkeypatch):
    monkeypatch.delenv("UNFOLDX_API_BASE")
    code, out, _ = cli("whoami")
    assert code == 3 and out["error"]["code"] == "not_logged_in"
    assert "https://api.unfoldx.ai/api" in out["error"]["message"]


def test_redaction_covers_the_whole_url_safe_token():
    from unfoldx_cli.redact import redact_text
    assert redact_text(f"token {TOKEN} end") == "token ***redacted*** end"


def test_submit_uploads_files_and_a_rerun_replays_the_same_command(cli, platform, tmp_path):
    _login(cli)
    notes = tmp_path / "notes.pdf"
    notes.write_bytes(b"%PDF-1.4 entanglement notes")
    argv = ("runs", "submit", "--goal", "讲清楚量子纠缠", "--file", str(notes), "--url", "https://example.com/a")
    code, out, _ = cli(*argv)
    assert code == 0, out
    command_id = out["data"]["command_id"]
    assert out["data"]["run"]["run_id"] == RUN and out["data"]["idempotent_replay"] is False
    [(key, sent)] = platform.objects.items()
    assert sent == notes.read_bytes() and key.endswith("notes.pdf")
    [body] = platform.commands.values()
    assert body["goal"] == "讲清楚量子纠缠" and body["urls"] == ["https://example.com/a"]
    assert [m["state"] for m in platform.materials.values()] == ["ready"]
    assert body["material_ids"] == list(platform.materials)

    code, again, err = cli(*argv)  # e.g. after a crash: no second upload, same command, same run
    assert code == 0 and again["data"]["command_id"] == command_id and again["data"]["idempotent_replay"] is True
    assert "--new" in err
    assert len(platform.objects) == 1 and len(platform.commands) == 1

    code, fresh, _ = cli(*argv, "--new")
    assert code == 0 and fresh["data"]["command_id"] != command_id and len(platform.commands) == 2

    code, found, _ = cli("commands", "show", command_id)
    assert code == 0 and found["data"]["run_id"] == RUN

    request = tmp_path / "request.json"
    request.write_text(json.dumps({"goal": "开头改短", "workspace_id": "ws_abc123"}))
    code, out, _ = cli("runs", "submit", "--input-json", str(request))
    assert code == 0 and platform.commands[out["data"]["command_id"]]["workspace_id"] == "ws_abc123"
    code, out, _ = cli("runs", "submit", "--input-json", str(request), "--goal", "冲突")
    assert code == 2 and out["error"]["type"] == "usage"


def test_answering_a_route_card_sends_the_quoted_choice_or_returns_the_approval_link(cli, platform):
    _login(cli)
    code, out, _ = cli("runs", "answer", RUN, "--route", "template")
    assert code == 0, out
    assert platform.answers == [{"question_id": "q-route", "answer": {
        "action": "choose_route", "route": "template", "quote_ref": "qr-template", "execution_mode": "autonomous"}}]

    # A route the card offers but the user cannot pick says why; one it never offered is just unknown.
    code, out, _ = cli("runs", "answer", RUN, "--route", "fine")
    assert code == 2 and out["error"]["code"] == "route_unavailable"
    assert "精细制作当前没有可用的制作环境" in out["error"]["message"] and len(platform.answers) == 1
    code, out, _ = cli("runs", "answer", RUN, "--route", "slides")
    assert code == 2 and out["error"]["code"] == "unknown_route"

    platform.over_budget = True
    code, out, _ = cli("runs", "answer", RUN, "--route", "template")
    assert code == 5 and out["error"]["code"] == "approval_required"
    assert out["error"]["details"]["approval_url"] == "https://dev.unfoldx.ai/chat/abc123"

    code, out, _ = cli("runs", "answer", RUN, "--question", "q-route", "--answer-json", '{"action": "x"}')
    assert code == 5  # still over budget: the server decides, the CLI only passes the object through
    platform.over_budget = False
    code, out, _ = cli("runs", "answer", RUN, "--question", "q-other", "--answer", "开头再短一点")
    assert code == 0 and platform.answers[-1] == {"question_id": "q-other", "answer": "开头再短一点"}


def test_a_route_card_with_angles_answers_the_chosen_or_recommended_angle(cli, platform):
    _login(cli)
    platform.angles = [{"id": "angle-1", "title": "为什么不能超光速", "pitch": "从误解切入"},
                       {"id": "angle-2", "title": "贝尔实验", "pitch": "沿着实验走一遍"}]
    code, out, err = cli("runs", "answer", RUN, "--route", "template")
    assert code == 0 and platform.answers[-1]["answer"]["angle_id"] == "angle-1"
    assert "angle-1" in err and "--angle" in err  # the default is said, not silent
    code, out, _ = cli("runs", "answer", RUN, "--route", "template", "--angle", "angle-2")
    assert code == 0 and platform.answers[-1]["answer"]["angle_id"] == "angle-2"
    code, out, _ = cli("runs", "answer", RUN, "--route", "template", "--angle", "angle-9")
    assert code == 2 and out["error"]["code"] == "unknown_angle" and len(platform.answers) == 2
    platform.angles = None
    code, out, _ = cli("runs", "answer", RUN, "--route", "template", "--angle", "angle-1")
    assert code == 2 and out["error"]["code"] == "unknown_angle"


def test_cancel_reports_the_cancelled_run(cli, platform):
    _login(cli)
    code, out, _ = cli("runs", "cancel", RUN)
    assert code == 0 and out["data"]["run"]["state"] == "cancelled"


def test_upload_sends_the_file_as_the_type_its_grant_was_signed_for(cli, platform, tmp_path):
    _login(cli)
    for name, body in (("cover.jpg", b"\xff\xd8\xff\xe0 cover"), ("notes.md", b"# notes")):
        path = tmp_path / name
        path.write_bytes(body)
        code, out, _ = cli("materials", "upload", str(path))
        assert code == 0, out
        assert out["data"]["state"] == "ready"
    assert sorted(platform.objects.values()) == [b"# notes", b"\xff\xd8\xff\xe0 cover"]


def test_works_import_names_the_uploaded_film_covers_and_subtitles(cli, platform):
    _login(cli)
    args = ("works", "import", "--video", "mat_film", "--cover", "mat_tall", "--cover", "mat_wide",
            "--subtitle", "mat_srt", "--title", "外部成片")
    code, out, _ = cli(*args)
    assert code == 0, out
    assert out["data"]["run"]["run_id"] == "run_imported0" and out["data"]["idempotent_replay"] is False
    assert list(platform.imports.values()) == [{"video_material_id": "mat_film",
                                                "cover_material_ids": ["mat_tall", "mat_wide"],
                                                "subtitle_material_id": "mat_srt", "title": "外部成片"}]

    code, again, _ = cli(*args)
    assert code == 0 and again["data"]["idempotent_replay"] is True
    assert again["data"]["run"]["run_id"] == "run_imported0" and len(platform.imports) == 1
    code, fresh, _ = cli(*args, "--new")
    assert code == 0 and fresh["data"]["run"]["run_id"] == "run_imported1"


def test_works_import_needs_a_cover(cli, platform):
    _login(cli)
    code, out, _ = cli("works", "import", "--video", "mat_film")
    assert code != 0 and "--cover" in json.dumps(out), out
    assert platform.imports == {}
    code, out, _ = cli("works", "import", "--video", "mat_film", "--cover", "mat_story")
    assert code != 0 and out["error"]["code"] == "publish_cover_required", out
    assert platform.imports == {}


def _make_cover(path: Path, size: tuple[int, int], fmt: str = "PNG", *, orientation: int | None = None) -> Path:
    from PIL import ExifTags, Image
    img = Image.new("RGB", size, (32, 64, 96))
    save_kwargs = {}
    if orientation is not None:
        exif = Image.Exif()
        exif[ExifTags.Base.Orientation] = orientation
        save_kwargs["exif"] = exif.tobytes()
    img.save(path, format=fmt, **save_kwargs)
    return path


def test_covers_upload_uploads_local_files_then_binds_once(cli, platform, tmp_path):
    _login(cli)
    paths = [
        _make_cover(tmp_path / "wide.jpg", (1920, 1080), "JPEG"),
        _make_cover(tmp_path / "tall.png", (1080, 1440), "PNG"),
        _make_cover(tmp_path / "card.webp", (1440, 1080), "WEBP"),
    ]
    code, out, _ = cli("covers", "upload", RUN, "--file", str(paths[0]), "--file", str(paths[1]), "--file", str(paths[2]))
    assert code == 0, out
    assert len(platform.objects) == 3
    assert len(platform.cover_uploads) == 1
    run_id, payload = platform.cover_uploads[0]
    assert run_id == RUN
    assert payload["cover_material_ids"] == ["mat_0000000000000000000000", "mat_0000000000000000000001", "mat_0000000000000000000002"]
    data = out["data"]
    assert data["run_id"] == RUN
    assert len(data["candidates"]) == 3
    assert data["selected_covers_by_aspect"] == {"16:9": "cov_0", "3:4": "cov_1", "4:3": "cov_2"}
    post_paths = [path for method, path, _ in platform.requests if method == "POST"]
    assert f"/api/v2/runs/{RUN}/covers" not in post_paths
    assert "/api/v2/runs" not in post_paths
    assert "/api/v2/works/imports" not in post_paths
    assert "/api/v2/publish-intents" not in post_paths


def test_covers_upload_accepts_material_ids_and_preserves_mixed_order(cli, platform, tmp_path):
    _login(cli)
    code, out, _ = cli("covers", "upload", RUN, "--material-id", "mat_existing_1", "--material-id", "mat_existing_2")
    assert code == 0, out
    assert platform.objects == {}
    assert platform.cover_uploads[-1] == (RUN, {"cover_material_ids": ["mat_existing_1", "mat_existing_2"]})

    first = _make_cover(tmp_path / "first.jpg", (1920, 1080), "JPEG")
    third = _make_cover(tmp_path / "third.png", (1080, 1440), "PNG")
    code, out, _ = cli(
        "covers", "upload", RUN,
        "--file", str(first),
        "--material-id", "mat_existing_1",
        "--file", str(third),
    )
    assert code == 0, out
    assert len(platform.objects) == 2
    assert platform.cover_uploads[-1] == (
        RUN,
        {"cover_material_ids": ["mat_0000000000000000000000", "mat_existing_1", "mat_0000000000000000000001"]},
    )


def test_covers_upload_validates_all_local_paths_and_ids_before_uploading(cli, platform, tmp_path):
    _login(cli)
    existing = _make_cover(tmp_path / "ok.jpg", (1920, 1080), "JPEG")
    missing = tmp_path / "missing.jpg"

    code, out, _ = cli("covers", "upload", RUN, "--file", str(existing), "--file", str(missing))
    assert code == 2 and out["error"]["code"] == "missing_file", out
    assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []

    code, out, _ = cli("covers", "upload", RUN)
    assert code == 2 and out["error"]["code"] == "invalid_arguments", out
    assert platform.cover_uploads == []

    signed_url = "https://cdn.example.com/cover.jpg?X-Amz-Signature=SECRET_SIG_999&token=secret"
    for flag in ("--material-id", "--file"):
        code, out, err = cli("covers", "upload", RUN, "--file", str(existing), flag, signed_url)
        assert code == 2 and out["error"]["code"] == "invalid_arguments", out
        assert "SECRET_SIG_999" not in json.dumps(out) and "https://" not in json.dumps(out)
        assert "SECRET_SIG_999" not in err and "https://" not in err
        assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []

    empty = tmp_path / "empty.jpg"
    empty.write_bytes(b"")
    code, out, _ = cli("covers", "upload", RUN, "--file", str(existing), "--file", str(empty))
    assert code == 2 and out["error"]["code"] == "empty_file", out
    assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []

    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF-1.7 body")
    code, out, _ = cli("covers", "upload", RUN, "--file", str(existing), "--file", str(pdf))
    assert code == 2 and out["error"]["code"] == "invalid_cover_type", out
    assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []

    disguised = tmp_path / "fake.jpg"
    disguised.write_bytes(b"plain text not a jpeg")
    code, out, _ = cli("covers", "upload", RUN, "--file", str(existing), "--file", str(disguised))
    assert code == 2 and out["error"]["code"] in ("invalid_cover_type", "unreadable_cover"), out
    assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []

    import os

    if hasattr(os, "geteuid") and os.geteuid() != 0:
        unreadable = _make_cover(tmp_path / "secret.jpg", (1920, 1080), "JPEG")
        unreadable.chmod(0o000)
        try:
            code, out, _ = cli("covers", "upload", RUN, "--file", str(existing), "--file", str(unreadable))
            assert code == 2 and out["error"]["code"] == "unreadable_file", out
            assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []
        finally:
            unreadable.chmod(0o600)


def test_covers_upload_rejects_square_and_9x16_and_corrupt_with_zero_network(cli, platform, tmp_path):
    _login(cli)
    platform.requests.clear()
    wide = _make_cover(tmp_path / "wide.png", (1920, 1080), "PNG")
    square = _make_cover(tmp_path / "square.png", (1000, 1000), "PNG")
    story = _make_cover(tmp_path / "story.png", (1080, 1920), "PNG")
    exif_story_jpg = _make_cover(tmp_path / "exif_story.jpg", (1920, 1080), "JPEG", orientation=8)
    exif_story_png = _make_cover(tmp_path / "exif_story.png", (1920, 1080), "PNG", orientation=6)
    exif_story_webp = _make_cover(tmp_path / "exif_story.webp", (1920, 1080), "WEBP", orientation=5)
    corrupt = tmp_path / "corrupt.png"
    corrupt.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)

    for bad_file, expected_code in (
        (square, "square_cover"),
        (story, "publish_cover_required"),
        (exif_story_jpg, "publish_cover_required"),
        (exif_story_png, "publish_cover_required"),
        (exif_story_webp, "publish_cover_required"),
        (corrupt, "unreadable_cover"),
    ):
        code, out, _ = cli("covers", "upload", RUN, "--file", str(wide), "--file", str(bad_file))
        assert code == 2 and out["error"]["code"] == expected_code, (bad_file.name, out)
        assert bad_file.name in out["error"]["message"], out
        assert platform.requests == []
        assert platform.materials == {} and platform.objects == {} and platform.cover_uploads == []


def test_covers_upload_accepts_exif_rotated_publish_aspects(cli, platform, tmp_path):
    _login(cli)
    exif_wide = _make_cover(tmp_path / "exif_wide.jpg", (1080, 1920), "JPEG", orientation=6)
    exif_tall = _make_cover(tmp_path / "exif_tall.webp", (1440, 1080), "WEBP", orientation=5)
    exif_card = _make_cover(tmp_path / "exif_card.png", (1080, 1440), "PNG", orientation=7)
    code, out, _ = cli(
        "covers", "upload", RUN,
        "--file", str(exif_wide),
        "--file", str(exif_tall),
        "--file", str(exif_card),
    )
    assert code == 0, out
    assert len(platform.objects) == 3
    assert len(platform.cover_uploads) == 1


def test_covers_upload_material_id_only_does_not_import_pillow(cli, platform, monkeypatch):
    import builtins
    import sys
    _login(cli)
    real_import = builtins.__import__

    def guard(name, *args, **kwargs):
        if name == "PIL" or name.startswith("PIL."):
            raise AssertionError("Pillow should not be imported when only --material-id is used")
        return real_import(name, *args, **kwargs)

    for key in [k for k in sys.modules if k == "PIL" or k.startswith("PIL.")]:
        monkeypatch.delitem(sys.modules, key, raising=False)
    monkeypatch.setattr(builtins, "__import__", guard)

    code, out, _ = cli("covers", "upload", RUN, "--material-id", "mat_existing_1")
    assert code == 0, out


def test_covers_upload_aborts_if_any_material_upload_fails(cli, platform, tmp_path):
    _login(cli)
    first = _make_cover(tmp_path / "a.jpg", (1920, 1080), "JPEG")
    second = _make_cover(tmp_path / "b.jpg", (1080, 1440), "JPEG")
    platform.fail_oss_upload_index = 2

    code, out, _ = cli("covers", "upload", RUN, "--file", str(first), "--file", str(second))
    assert code != 0 and out["error"]["code"] == "upload_rejected", out
    assert len(platform.objects) == 1
    assert platform.cover_uploads == []
    details = out["error"]["details"]
    assert details["failed_file"] == str(second)
    assert details["covers_changed"] is False
    assert details["uploaded_materials"] == [{"file": str(first), "material_id": "mat_0000000000000000000000"}]
    assert "b.jpg" in out["error"]["message"]
    assert "mat_0000000000000000000000" in out["error"]["message"]
    assert "No covers were changed" in out["error"]["message"]


def test_covers_upload_bind_failure_reports_saved_materials_and_change_state(cli, platform, tmp_path):
    _login(cli)
    first = _make_cover(tmp_path / "wide.jpg", (1920, 1080), "JPEG")
    second = _make_cover(tmp_path / "card.jpg", (1440, 1080), "JPEG")
    platform.cover_upload_error = (422, "invalid_request", "material_not_ready", "Material mat_0000000000000000000001 not ready")

    code, out, _ = cli("covers", "upload", RUN, "--file", str(first), "--file", str(second))
    assert code == 5 and out["error"]["code"] == "material_not_ready", out
    details = out["error"]["details"]
    assert details["covers_changed"] is False
    assert details["uploaded_materials"] == [
        {"file": str(first), "material_id": "mat_0000000000000000000000"},
        {"file": str(second), "material_id": "mat_0000000000000000000001"},
    ]
    assert "wide.jpg" in out["error"]["message"] and "card.jpg" in out["error"]["message"]
    assert "No covers were changed" in out["error"]["message"]


def test_covers_upload_never_retries_bind_request(cli, platform, monkeypatch):
    _login(cli)
    from unfoldx_cli import api
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    platform.cover_upload_failures = 1

    code, out, _ = cli("covers", "upload", RUN, "--material-id", "mat_0001")
    assert code != 0 and out["error"]["code"] == "internal_error", out
    assert out["error"]["details"]["covers_changed"] == "unknown"
    assert "unknown" in out["error"]["message"].lower()
    bind_calls = [req for req in platform.requests if req[0] == "POST" and req[1] == f"/api/v2/runs/{RUN}/covers/upload"]
    assert len(bind_calls) == 1


def test_covers_human_terminal_output_shows_selected_by_aspect_and_candidates(cli, platform, tmp_path, monkeypatch, capsys):
    import sys
    from unfoldx_cli import main
    _login(cli)
    monkeypatch.setenv("UNFOLDX_LANG", "zh")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)

    paths = [
        _make_cover(tmp_path / "wide.jpg", (1920, 1080), "JPEG"),
        _make_cover(tmp_path / "tall.png", (1080, 1440), "PNG"),
        _make_cover(tmp_path / "card.webp", (1440, 1080), "WEBP"),
    ]

    code = main.main(["covers", "upload", RUN, "--file", str(paths[0]), "--file", str(paths[1]), "--file", str(paths[2])])
    assert code == 0
    upload_out = capsys.readouterr().out
    assert RUN in upload_out
    assert "16:9=cov_0" in upload_out and "3:4=cov_1" in upload_out and "4:3=cov_2" in upload_out
    assert "cov_0" in upload_out and "cov_1" in upload_out and "cov_2" in upload_out

    code = main.main(["covers", "status", RUN])
    assert code == 0
    status_out = capsys.readouterr().out
    assert "16:9=cov_0" in status_out and "3:4=cov_1" in status_out and "4:3=cov_2" in status_out
    assert "1920x1080" in status_out and "1080x1440" in status_out and "1440x1080" in status_out


def test_covers_upload_help_documents_separate_scopes(capsys):
    import pytest
    from unfoldx_cli import main
    with pytest.raises(SystemExit) as exc:
        main.build_parser().parse_args(["covers", "upload", "--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "covers:write" in help_text
    assert "materials:write" in help_text
    assert "runs:read" in help_text


def test_explicit_command_file_retry_reuses_upload(cli, platform, tmp_path):
    _login(cli)
    file = tmp_path / 'notes.md'
    file.write_text('月球反射太阳光')
    args = ('runs', 'submit', '--goal', '讲月相', '--file', str(file), '--command-id', 'explicit-retry-001')
    first = cli(*args)[1]
    code, again, _ = cli(*args)
    assert code == 0 and again['data']['idempotent_replay'] is True
    assert again['data']['run'] == first['data']['run']
    assert len(platform.objects) == 1


def test_interactive_route_uses_the_web_mode(cli, platform):
    _login(cli)
    code, out, _ = cli('runs', 'answer', RUN, '--route', 'template', '--mode', 'interactive')
    assert code == 0, out
    assert platform.answers[-1]['answer']['execution_mode'] == 'interactive'


def test_api_redirect_never_forwards_a_bearer(cli, monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    received = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass
        def do_GET(self):
            if self.path == '/api/v2/me':
                self.send_response(302)
                self.send_header('Location', f'http://localhost:{self.server.server_port}/target')
                self.end_headers()
            else:
                received.append(self.headers.get('Authorization'))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"schema":"unfoldx.v2","ok":true,"data":{}}')
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv('UNFOLDX_TOKEN', TOKEN)
    try:
        code, out, _ = cli('--api-base', f'http://127.0.0.1:{server.server_port}/api', 'whoami')
        assert received == [], 'credentials reached a different origin'
        assert code == 6 and out['error']['code'] == 'api_redirect'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_parser_and_local_file_errors_are_machine_readable(cli, tmp_path):
    code, out, _ = cli('runs', 'events', RUN, '--limit', 'oops')
    assert code == 2 and out['error']['code'] == 'invalid_arguments'
    _login(cli)
    code, out, _ = cli('runs', 'submit', '--input-json', str(tmp_path/'missing.json'))
    assert code == 2 and out['error']['code'] == 'file_error'


def test_download_preserves_versions_and_requires_explicit_overwrite(cli, tmp_path):
    _login(cli)
    args=('artifacts','download',RUN+'.video','--out',str(tmp_path/'films'))
    code, out, _=cli(*args)
    assert code == 0 and (tmp_path/'films'/RUN/'abc123.mp4').read_bytes() == FILM
    code, out, _=cli(*args)
    assert code == 2 and out['error']['code'] == 'file_exists'
    code, out, _=cli(*args,'--overwrite')
    assert code == 0 and out['data']['sha256'] == hashlib.sha256(FILM).hexdigest()


def test_retry_after_exceeding_deadline_returns_without_early_retry(platform, monkeypatch):
    from unfoldx_cli import api
    from unfoldx_cli.errors import UnfoldxError
    import pytest
    original=platform.handle
    def limited(method,path,query,headers,body):
        if path.endswith('/me'):
            return platform.fail(429,'rate_limited','slow_down',retryable=True,retry_after_sec=90)
        return original(method,path,query,headers,body)
    monkeypatch.setattr(platform,'handle',limited)
    sleeps=[];monkeypatch.setattr(api.time,'sleep',sleeps.append)
    with pytest.raises(UnfoldxError) as caught:
        api.ApiClient(platform.base+'/api',TOKEN,1,client='cli').get('/v2/me')
    assert caught.value.retry_after_sec == 90 and sleeps == []


def test_tty_review_shows_narration_price_and_executable_next_step(capsys):
    from unfoldx_cli.output import Emitter
    Emitter(False).result({'run_id':RUN,'state':'waiting_input','question':{
        'question_id':'q-story','answerable':True,'contract':'unfoldx.storyboard-review.v1',
        'text':'请审阅','storyboard':{'slides':[{'title':'月相','narration':'月亮反射太阳光。','uid':'one'}]},
        'answer_examples':['continue']}})
    text=capsys.readouterr().out
    assert '月亮反射太阳光。' in text and 'unfoldx runs answer' in text and '--question q-story' in text
    assert '"storyboard"' not in text


def test_tty_submit_shows_the_page_where_the_user_can_watch_the_run(capsys):
    from unfoldx_cli.output import Emitter
    Emitter(False, lang="zh").result({'run':{'run_id':RUN,'workspace_id':'ws_abc123','web_url':'https://unfoldx.ai/chat/ws_abc123',
                                  'state':'queued','question':None,'settlement_status':'pending'},'idempotent_replay':False})
    assert '网页: https://unfoldx.ai/chat/ws_abc123?utm_source=mcp&utm_medium=app&utm_campaign=unfoldx-cli' in capsys.readouterr().out


def test_a_corrupt_command_receipt_does_not_start_a_new_run(cli, platform, tmp_path):
    _login(cli)
    args = ('runs', 'submit', '--goal', '不要因本地回执损坏而重开')
    assert cli(*args)[0] == 0
    receipt, = (tmp_path/'config'/'commands').glob('*.json')
    receipt.write_text('{')
    code, out, _ = cli(*args)
    assert code == 6 and out['error']['code'] == 'invalid_command_receipt'
    assert len(platform.commands) == 1


def test_a_corrupt_credential_file_reports_its_real_problem(cli, tmp_path):
    _login(cli)
    (tmp_path/'config'/'credentials.json').write_text('{')
    code, out, _ = cli('whoami')
    assert code == 6 and out['error']['code'] == 'invalid_credential_store'


def test_http_date_retry_after_is_not_retried_early(monkeypatch):
    import io
    from datetime import datetime, timedelta, timezone
    from email.message import Message
    from email.utils import format_datetime
    from urllib.error import HTTPError
    from unfoldx_cli.api import ApiClient
    headers = Message()
    headers['Retry-After'] = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True)
    error = ApiClient._parse_error(HTTPError('http://localhost', 429, 'rate limited', headers, io.BytesIO(b'not json')))
    assert 119 <= error.retry_after_sec <= 120 and error.retryable


def test_interrupted_overwrite_preserves_the_existing_file(cli, platform, tmp_path):
    _login(cli)
    args = ('artifacts', 'download', RUN+'.video', '--out', str(tmp_path/'films'))
    assert cli(*args)[0] == 0
    dest = tmp_path/'films'/RUN/'abc123.mp4'
    platform.download_breaks = 99
    code, out, _ = cli(*args, '--overwrite')
    assert code == 6 and out['error']['code'] == 'download_failed'
    assert dest.read_bytes() == FILM and not list(dest.parent.glob('*.part'))


def test_an_expired_download_url_is_asked_once_and_leaves_no_file(cli, platform, tmp_path):
    _login(cli)
    platform.signed_url_expired = True
    code, out, _ = cli('artifacts', 'download', RUN+'.video', '--out', str(tmp_path/'films'))
    assert code == 6 and out['error']['code'] == 'download_failed'
    assert platform.file_requests == 1 and not list((tmp_path/'films').rglob('*.*'))


def test_a_download_that_drops_midway_resumes_where_it_stopped(cli, platform, tmp_path):
    _login(cli)
    platform.download_breaks = 2
    code, out, _ = cli('artifacts', 'download', RUN+'.video', '--out', str(tmp_path/'films'))
    assert code == 0 and (tmp_path/'films'/RUN/'abc123.mp4').read_bytes() == FILM
    assert out['data']['sha256'] == hashlib.sha256(FILM).hexdigest()
    assert platform.ranges[0] is None and all(r and r != 'bytes=0-' for r in platform.ranges[1:])


def test_completed_without_video_shows_the_reply_instead_of_claiming_delivery(capsys):
    from unfoldx_cli.output import Emitter
    Emitter(False, lang="zh").result({'run_id': RUN, 'state': 'completed', 'result': {
        'ready': False, 'artifacts': [], 'message': '本轮成本上限已到，尚未交付。'}})
    text=capsys.readouterr().out
    assert '本轮成本上限已到，尚未交付。' in text and '未交付新视频' in text
    assert 'artifacts download' not in text


def test_resource_commands_require_confirmation_and_send_typed_input(cli, platform, monkeypatch, tmp_path):
    _login(cli)
    original=platform.handle
    def handle(method,path,query,headers,body):
        if path==f'/api/v2/works/{RUN}/share' and method=='DELETE':
            platform.requests.append((method,path,body));return platform.envelope({'run_id':RUN,'shared':False})
        if path=='/api/v2/settings/pronunciations' and method=='PUT':
            platform.requests.append((method,path,body));return platform.envelope({**body,'revision':body['revision']+1})
        return original(method,path,query,headers,body)
    monkeypatch.setattr(platform,'handle',handle)
    code,out,_=cli('shares','revoke',RUN);assert code==2 and out['error']['code']=='confirmation_required'
    code,out,_=cli('shares','revoke',RUN,'--yes');assert code==0 and out['data']['shared'] is False
    assert platform.requests[-1][2]=={'confirm':True}
    document={'revision':0,'entries':[{'term':'UnfoldX','replacement':'开物'}]}
    source=tmp_path/'pronunciations.json';source.write_text(json.dumps(document))
    code,out,_=cli('pronunciations','update','--input-json',str(source))
    assert code==0 and out['data']['revision']==1 and out['data']['entries']==document['entries']
    assert platform.requests[-1][0]=='PUT' and platform.requests[-1][2]==document



def test_export_zip_contains_real_files_and_keeps_existing_archive(cli, platform, tmp_path, monkeypatch):
    import zipfile
    _login(cli)
    original=platform.handle
    def handle(method,path,query,headers,body):
        if path==f'/api/v2/works/{RUN}/exports':
            return platform.envelope({'run_id':RUN,'metadata':{'title':'月相'},'files':[
                {'role':'video','filename':'moon.mp4','url':platform.base+'/files/film.mp4?sig=secret'},
                {'role':'storyboard','filename':'storyboard.json','content':'{"slides":[]}'},
                {'role':'transcript','filename':'transcript.txt','content':'月球反射太阳光'}],
                'unavailable':['subtitles'],'note':'no fabricated timing'})
        if path=='/files/film.mp4':return 200,FILM
        return original(method,path,query,headers,body)
    monkeypatch.setattr(platform,'handle',handle)
    args=('works','export',RUN,'--format','zip','--out',str(tmp_path/'exports'))
    code,out,_=cli(*args);assert code==0,out
    from pathlib import Path
    target=Path(out['data']['files'][0]['path']);original_bytes=target.read_bytes()
    with zipfile.ZipFile(target) as archive:
        assert archive.read('moon.mp4')==FILM
        assert archive.read('transcript.txt').decode()=='月球反射太阳光'
        assert 'sig=secret' not in archive.read('manifest.json').decode()
        assert json.loads(archive.read('manifest.json'))['unavailable']==['subtitles']
    code,out,_=cli(*args);assert code==2 and out['error']['code']=='file_exists'
    assert target.read_bytes()==original_bytes
    code,out,_=cli('works','export',RUN,'--format','subtitles','--out',str(tmp_path/'exports'))
    assert code==5 and out['error']['code']=='export_unavailable'







def test_every_request_says_it_comes_from_the_cli(cli, platform, tmp_path):
    _login(cli)
    notes = tmp_path / "notes.pdf"
    notes.write_bytes(b"%PDF-1.4 entanglement notes")
    assert cli("runs", "submit", "--goal", "讲清楚量子纠缠", "--file", str(notes))[0] == 0
    assert cli("artifacts", "download", f"{RUN}.video", "--out", str(tmp_path / "films"))[0] == 0
    assert platform.objects and len(platform.clients) > 5
    assert set(platform.clients) == {"cli"}


def test_credits_says_what_the_key_can_still_approve_today(cli, platform):
    _login(cli)
    code, out, _ = cli('credits')
    assert code == 0 and out['data']['auto_approve_limit'] == 300
    assert out['data']['credential']['daily_remaining'] == 400 and out['data']['wallet']['held'] == 300


def test_tty_credits_explains_a_zero_budget_without_claiming_the_account_cannot_spend(capsys):
    from unfoldx_cli.output import Emitter
    Emitter(False, lang="zh").result({'wallet': {'available': 5000, 'held': 0}, 'auto_approve_limit': 0,
                           'credential': {'credential_id': 'cred_x', 'route_credit_cap': 0, 'daily_credit_cap': 0,
                                          'approved_last_24h': 0, 'daily_remaining': 0, 'window': 'rolling_24h',
                                          'next_release_at': None}})
    text = capsys.readouterr().out
    assert '能自动确认 0 积分' in text and '钱包可用 5000' in text and '网页上确认' in text



def test_topics_list_subscribe_and_unsubscribe(cli, platform):
    _login(cli)
    code, out, _ = cli("topics", "list")
    assert code == 0 and out["data"]["topics"] == []
    code, out, _ = cli("topics", "subscribe", "--topic", "认知科学", "--description", "记忆与注意")
    assert code == 0 and out["data"]["topics"][0]["topic"] == "认知科学"
    code, out, err = cli("topics", "unsubscribe", "t-new")
    assert code == 0 and out["data"]["topics"] == []
    assert [p for m, p, _ in platform.requests if p.startswith("/api/v2/topics")][-1] == "/api/v2/topics/subscriptions/t-new"


def test_schedules_add_edit_pause_and_remove(cli, platform, tmp_path):
    _login(cli)
    frequency = {"kind": "daily", "time": "09:00", "timezone": "Asia/Shanghai"}
    scope = {"topic_ids": ["t-agent"], "event_ids": [], "text": ""}
    deliverable = {"kind": "brief", "angles": 3, "plan": True, "language": "Chinese", "reply_language": "zh"}
    code, out, err = cli("schedules", "add", "--title", "每日选题简报", "--frequency", json.dumps(frequency),
                         "--scope", json.dumps(scope), "--deliverable", json.dumps(deliverable), "--notify", "important")
    assert code == 0, (out, err)
    assert out["data"]["schedule_id"] == 1 and out["data"]["state"] == "active"
    assert out["data"]["frequency"] == frequency and out["data"]["scope"] == scope
    assert out["data"]["deliverable"] == deliverable

    code, out, _ = cli("schedules", "list")
    assert code == 0 and [row["schedule_id"] for row in out["data"]["schedules"]] == [1]

    changes = tmp_path / "schedule-edit.json"
    changes.write_text(json.dumps({"state": "paused"}), encoding="utf-8")
    code, out, err = cli("schedules", "edit", "1", "--input-json", str(changes))
    assert code == 0, (out, err)
    assert out["data"]["state"] == "paused"

    code, out, _ = cli("schedules", "runs", "1")
    assert code == 0 and out["data"]["runs"]["runs"] == []

    code, out, _ = cli("schedules", "remove", "1")
    assert code == 0 and out["data"]["deleted"] is True
    code, out, err = cli("schedules", "show", "1")
    assert code == 5 and out["error"]["code"] == "not_found"


def test_publish_prepare_status_and_cancel(cli, platform):
    _login(cli)
    code, out, err = cli("publish", "prepare", "--run-id", RUN, "--platform", "douyin",
                         "--title", "一个 am｜五个关于爱的词", "--desc", "一个词根 am-，拆出五个词",
                         "--tags", '["英语单词","词根词缀"]')
    assert code == 0, (out, err)
    intent = out["data"]
    assert intent["state"] == "created" and intent["handoff_url"].startswith("https://")
    code, out, _ = cli("publish", "status", intent["intent_id"])
    assert code == 0 and out["data"]["intent_id"] == intent["intent_id"]
    code, out, _ = cli("publish", "cancel", intent["intent_id"])
    assert code == 0 and out["data"]["state"] == "abandoned"


def test_works_publications_reads_the_links(cli, platform):
    _login(cli)
    code, out, err = cli("works", "publications", RUN)
    assert code == 0, (out, err)
    assert out["data"] == {"run_id": RUN, "publications": []}


def test_language_enum_unified_across_submit_and_answer(cli, platform):
    _login(cli)
    for raw, expected in (("English", "English"), ("en", "English"), ("Chinese", "Chinese"), ("zh", "Chinese")):
        code, out, err = cli("runs", "submit", "--goal", f"topic {raw}", "--language", raw, "--new")
        assert code == 0, (raw, out, err)
        assert platform.commands[out["data"]["command_id"]]["language"] == expected

        code, out, err = cli("runs", "answer", RUN, "--route", "template", "--language", raw)
        assert code == 0, (raw, out, err)
        assert platform.answers[-1]["answer"]["language"] == expected


def test_tty_output_english_default_and_chinese_locale(capsys, monkeypatch):
    import re
    from unfoldx_cli.main import build_parser
    from unfoldx_cli.output import Emitter

    assert "小开物" not in build_parser().description
    monkeypatch.delenv("UNFOLDX_LANG", raising=False)
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    monkeypatch.setenv("LANG", "en_US.UTF-8")

    en_emitter = Emitter(False)
    en_emitter.result({"wallet": {"available": 5000, "held": 100}, "auto_approve_limit": 0,
                       "credential": {"credential_id": "cred_x", "route_credit_cap": 0, "daily_credit_cap": 0,
                                      "approved_last_24h": 0, "daily_remaining": 0, "window": "rolling_24h",
                                      "next_release_at": "2026-12-27T00:00:00Z"}})
    en_emitter.result({"run": {"run_id": RUN, "workspace_id": "ws_1", "web_url": "https://unfoldx.ai/chat/ws_1",
                               "state": "queued"}, "command_id": "cmd_1"})
    en_emitter.result({"run_id": RUN, "state": "completed", "result": {
        "ready": False, "artifacts": [], "message": "Budget cap reached."}})
    en_emitter.result({"job_id": "job_1", "billing": {"status": "held", "credits": 50},
                       "duration": {"duration_seconds": 62, "target_duration_seconds": 60, "delta_ratio": 0.033}})
    en_emitter.result({"workspaces": [{"workspace_id": "ws_1", "title": "", "runs": 2}],
                       "next_cursor": "c2", "query": {"q": "demo"}})
    en_emitter.result({"run_id": RUN, "state": "waiting_input", "question": {
        "question_id": "q-1", "answerable": True, "text": "",
        "route_choice": {"quotes": [{"route": "template", "low": 80, "high": 120, "hold": 120}]},
        "answer_examples": ["continue"]}})
    en_text = capsys.readouterr().out
    assert not re.search(r"[\u4e00-\u9fff]", en_text), en_text
    assert "auto-approve 0 credits" in en_text.lower()
    assert "Web: https://unfoldx.ai/chat/ws_1" in en_text
    assert "without delivering a new video" in en_text

    monkeypatch.setenv("UNFOLDX_LANG", "zh_CN.UTF-8")
    Emitter(False).result({"wallet": {"available": 5000, "held": 0}, "auto_approve_limit": 0,
                           "credential": {"credential_id": "cred_x", "route_credit_cap": 0, "daily_credit_cap": 0,
                                          "approved_last_24h": 0, "daily_remaining": 0, "window": "rolling_24h",
                                          "next_release_at": None}})
    zh_text = capsys.readouterr().out
    assert "能自动确认 0 积分" in zh_text


def test_publish_prepare_accepts_x_and_youtube_cover_and_rejects_unknown_platform(cli, platform):
    _login(cli)
    for plat, extra in (("x", ()), ("youtube", ("--cover-id", "cov_16x9"))):
        code, out, err = cli("publish", "prepare", "--run-id", RUN, "--platform", plat,
                             "--title", "Standard 16:9 Explainer", *extra)
        assert code == 0, (plat, out, err)
        assert out["data"]["platform"] == plat

    code, out, _ = cli("publish", "prepare", "--run-id", RUN, "--platform", "unknown_site", "--title", "Bad")
    assert code == 2 and out["error"]["code"] == "invalid_arguments"


def test_security_never_prints_credentials_json_or_token_plaintext(cli, platform, tmp_path, monkeypatch):
    out, err = _login(cli)
    combined = json.dumps(out) + err
    assert "credentials.json" not in combined and TOKEN not in combined

    code, doc_out, doc_err = cli("doctor")
    assert code == 0
    assert "credentials.json" not in json.dumps(doc_out) + doc_err
    assert TOKEN not in json.dumps(doc_out) + doc_err

    (tmp_path / "config" / "credentials.json").write_text("{")
    code, err_out, err_stderr = cli("whoami")
    assert code == 6 and err_out["error"]["code"] == "invalid_credential_store"
    assert "credentials.json" not in json.dumps(err_out) + err_stderr

    from unfoldx_cli.redact import redact_text
    custom_secret = "custom-non-ufx-secret-token-987654"
    monkeypatch.setenv("UNFOLDX_TOKEN", custom_secret)
    assert custom_secret not in redact_text(f"leaked {custom_secret} here")


def test_route_answer_encodes_language_for_legacy_and_new_cards(cli, platform):
    _login(cli)
    platform.strict_question_language = True

    platform.question_language_enum = ["中文", "英文"]
    for raw, expected in (("English", "英文"), ("en", "英文"), ("英文", "英文"),
                          ("Chinese", "中文"), ("zh", "中文"), ("中文", "中文")):
        code, out, err = cli("runs", "answer", RUN, "--route", "template", "--language", raw)
        assert code == 0, (raw, out, err)
        assert platform.answers[-1]["answer"]["language"] == expected

    direct = json.dumps({"action": "choose_route", "route": "template", "quote_ref": "qr-template",
                         "execution_mode": "autonomous", "language": "en"})
    code, out, err = cli("runs", "answer", RUN, "--question", "q-route", "--answer-json", direct)
    assert code == 0, (out, err)
    assert platform.answers[-1]["answer"]["language"] == "英文"

    platform.question_language_enum = ["English", "Chinese"]
    for raw, expected in (("en", "English"), ("英文", "English"), ("zh", "Chinese"), ("中文", "Chinese")):
        code, out, err = cli("runs", "answer", RUN, "--route", "template", "--language", raw)
        assert code == 0, (raw, out, err)
        assert platform.answers[-1]["answer"]["language"] == expected


def test_redaction_covers_short_env_token_and_dynamic_keys_without_dropping_fields(monkeypatch):
    from unfoldx_cli.redact import redact, redact_text

    for secret in ("s3cr3t!", "long-custom-token-value-12345"):
        monkeypatch.setenv("UNFOLDX_TOKEN", secret)
        assert secret not in redact_text(f"invalid: {secret}")
        payload = {
            "schema": "unfoldx.v2",
            "ok": False,
            "error": {
                "type": "auth_failed",
                "code": "forbidden",
                "message": f"bad {secret}",
                "details": {
                    secret: "v1",
                    "ufx_12345678": "v2",
                    "nested": {secret: "v3"},
                },
            },
        }
        cleaned = redact(payload)
        dumped = json.dumps(cleaned)
        assert secret not in dumped and "ufx_12345678" not in dumped
        details = cleaned["error"]["details"]
        assert {v for k, v in details.items() if k != "nested"} == {"v1", "v2"}
        assert list(details["nested"].values()) == ["v3"]

    monkeypatch.setenv("UNFOLDX_TOKEN", "running")
    status = redact({"schema": "unfoldx.v2", "ok": True, "data": {"run_id": RUN, "state": "running", "note": "running"}})
    assert status["data"]["state"] == "running"
    assert status["data"]["note"] == "***redacted***"


def test_keychain_errors_never_leak_paths_or_fresh_tokens(cli, platform, monkeypatch):
    from unfoldx_cli import credentials

    fresh = "fresh-nonprefix-secret-998877"
    leak_path = "/Users/alice/.config/unfoldx/credentials.json"

    class BrokenKeyring:
        def get_password(self, service, key):
            raise RuntimeError(f"cannot read {leak_path} for {fresh}")

        def set_password(self, service, key, value):
            raise RuntimeError(f"cannot write {leak_path} token={value}")

    monkeypatch.setattr(credentials, "_keyring", lambda: BrokenKeyring())
    original_handle = platform.handle

    def handle(method, path, query, headers, body):
        status, resp = original_handle(method, path, query, headers, body)
        if path == "/api/v2/auth/device/token" and resp.get("data", {}).get("status") == "authorized":
            resp["data"]["access_token"] = fresh
        return status, resp

    monkeypatch.setattr(platform, "handle", handle)
    code, out, err = cli("login")
    assert code == 0, (out, err)
    assert leak_path not in err and "credentials.json" not in err and fresh not in err
    assert "RuntimeError" in err

    code, _, err2 = cli("whoami")
    assert leak_path not in err2 and "credentials.json" not in err2 and fresh not in err2


def test_question_normalization_consistent_across_status_questions_wait_and_examples(cli, platform):
    _login(cli)
    platform.question_language_enum = ["中文", "英文"]
    platform.run_states = ["waiting_input"]

    _, status_out, _ = cli("runs", "status", RUN)
    _, qs_out, _ = cli("runs", "questions", RUN)
    code, wait_out, _ = cli("runs", "wait", RUN, "--interval", "0")
    assert code == 5 and wait_out["error"]["code"] == "question_open"

    cards = [
        status_out["data"]["question"],
        qs_out["data"]["questions"][0],
        wait_out["error"]["details"]["question"],
    ]
    for card in cards:
        enum = card["answer_schema"]["properties"]["language"]["enum"]
        assert enum == ["English", "en", "Chinese", "zh"]
        assert card["answer_examples"][0]["language"] == "Chinese"

    platform.question_language_enum = ["中文"]
    _, single_out, _ = cli("runs", "questions", RUN)
    single_enum = single_out["data"]["questions"][0]["answer_schema"]["properties"]["language"]["enum"]
    assert single_enum == ["Chinese", "zh"]


def test_cli_json_inputs_validate_types_and_enums_before_http(cli, platform, tmp_path):
    _login(cli)
    platform.requests.clear()

    bad_pub = tmp_path / "bad-pub.json"
    bad_pub.write_text(json.dumps({"run_id": RUN, "platform": "unknown_site", "title": "Bad"}))
    code, out, _ = cli("publish", "prepare", "--input-json", str(bad_pub))
    assert code == 2 and out["error"]["code"] == "invalid_arguments"
    assert platform.requests == []

    for bad_lang in (True, 123, ["en"]):
        bad_sub = tmp_path / "bad-sub.json"
        bad_sub.write_text(json.dumps({"goal": "Topic", "language": bad_lang}))
        code, out, _ = cli("runs", "submit", "--input-json", str(bad_sub))
        assert code == 2 and out["error"]["code"] == "invalid_arguments"

        bad_ans = json.dumps({"action": "choose_route", "route": "template", "quote_ref": "qr-template",
                              "execution_mode": "autonomous", "language": bad_lang})
        code, out, _ = cli("runs", "answer", RUN, "--question", "q-route", "--answer-json", bad_ans)
        assert code == 2 and out["error"]["code"] == "invalid_arguments"
    assert platform.requests == []



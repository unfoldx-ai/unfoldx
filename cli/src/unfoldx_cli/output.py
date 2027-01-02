"""Dual-mode output.

Machine mode (--json or stdout is not a TTY): stdout carries exactly one JSON
object per invocation, the same `unfoldx.v2` envelope the API uses; all
progress/log lines go to stderr. Everything passes through the redaction filter.
"""

from __future__ import annotations

import json
import os
import shlex
import sys

from . import SCHEMA
from .errors import UnfoldxError
from .links import CLI_CAMPAIGN, tag_site_links
from .redact import redact, redact_text


def _detect_lang() -> str:
    for var in ("UNFOLDX_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = (os.environ.get(var) or "").strip().lower()
        if value:
            return "zh" if value.startswith("zh") else "en"
    return "en"


_MESSAGES = {
    "en": {
        "billing": {
            "not_started": "No credits held yet.",
            "held": "Held {credits} credits; settled on delivery or refunded on failure.",
            "settled": "Settled {credits} credits.",
            "refunded": "Held credits were refunded.",
        },
        "credits_limit": "This key can auto-approve {limit} credits now ({daily_remaining}/{daily_credit_cap} left in 24h, per-route cap {route_credit_cap}).",
        "credits_wallet": "Wallet available: {available} credits, held in production: {held} credits.",
        "credits_zero": "Every spend requires web confirmation; this does not mean the account cannot spend.",
        "credits_release": "Earliest approval rolls off the 24h window after {next_release_at}.",
        "job_line": "Job: {job_id}  Status: {status}",
        "job_downloaded": "downloaded",
        "job_submitted": "submitted",
        "duration_line": "Duration: {measured}s; target: {target}s.",
        "unknown": "unknown",
        "unspecified": "unspecified",
        "duration_delta": "Duration delta: {delta:+.1%}",
        "saved": "Saved: {path}",
        "timeline": "Timeline: {timeline}",
        "next_page_num": "Next page: --page {next_page} (keep current filters)",
        "no_results": "No matching results.",
        "command_id": "Command ID: {command_id}",
        "untitled": "Untitled",
        "workspace_row": "{workspace_id}  {title}  ({runs} runs)",
        "next_page_cmd": "Next page: {cmd}",
        "no_workspaces": "No matching workspaces.",
        "run_line": "Run: {run_id}",
        "state_suffix": "  Status: {state}",
        "web": "Web: {web_url}",
        "charged": "Charged credits: {value}",
        "pending": "pending",
        "hold_row": "{role}: {credits} credits ({status})",
        "next_wait": "Next: unfoldx runs wait {run_id}",
        "completed_no_video": "This turn finished without delivering a new video. Check the reply before your next message.",
        "download_cmd": "Download: unfoldx artifacts download {artifact_id} --out ./out",
        "recover": "Recover: {cmd}",
        "please_confirm": "Please confirm",
        "quote_row": "{route}: est. {low}–{high} credits, hold {hold} credits",
        "approval_only": "Confirm this card in the web app: {url}",
        "action_cmd": "Action: {cmd}",
        "cover_status": "Cover status: {status}",
        "selected_covers": "Selected covers: {pairs}",
        "selected_cover": "Selected cover: {cover_id}",
        "cover_candidates": "Candidates:",
        "failed_file": "Failed file: {path}",
        "uploaded_materials": "Uploaded materials (reuse via --material-id):",
        "covers_changed_false": "Covers changed: no",
        "covers_changed_unknown": "Covers changed: unknown (check with `unfoldx covers status`)",
    },
    "zh": {
        "billing": {
            "not_started": "尚未预扣积分。",
            "held": "已预扣 {credits} 积分，成片后结算，失败退回。",
            "settled": "已结算 {credits} 积分。",
            "refunded": "预扣的积分已退回。",
        },
        "credits_limit": "本 key 现在能自动确认 {limit} 积分（24 小时内剩余 {daily_remaining}/{daily_credit_cap}，单次上限 {route_credit_cap}）",
        "credits_wallet": "钱包可用 {available} 积分，生产中预扣 {held} 积分",
        "credits_zero": "每笔花费都要用户在网页上确认；这不代表账户不能花钱。",
        "credits_release": "最早一笔确认在 {next_release_at} 后不再计入 24 小时额度",
        "job_line": "任务: {job_id}  状态: {status}",
        "job_downloaded": "已下载",
        "job_submitted": "已提交",
        "duration_line": "成片时长: {measured} 秒；目标: {target} 秒。",
        "unknown": "未知",
        "unspecified": "未指定",
        "duration_delta": "时长偏差: {delta:+.1%}",
        "saved": "已保存: {path}",
        "timeline": "时间线: {timeline}",
        "next_page_num": "下一页: --page {next_page}（保持当前筛选条件）",
        "no_results": "没有匹配的结果。",
        "command_id": "命令 ID: {command_id}",
        "untitled": "未命名",
        "workspace_row": "{workspace_id}  {title}  ({runs} 次运行)",
        "next_page_cmd": "下一页: {cmd}",
        "no_workspaces": "没有匹配的工作区。",
        "run_line": "运行: {run_id}",
        "state_suffix": "  状态: {state}",
        "web": "网页: {web_url}",
        "charged": "已结算积分: {value}",
        "pending": "待结算",
        "hold_row": "{role}: {credits} 积分 ({status})",
        "next_wait": "下一步: unfoldx runs wait {run_id}",
        "completed_no_video": "本轮消息已结束，未交付新视频。请根据回复决定下一条消息。",
        "download_cmd": "下载: unfoldx artifacts download {artifact_id} --out ./out",
        "recover": "恢复查询: {cmd}",
        "please_confirm": "请确认",
        "quote_row": "{route}: 预计 {low}–{high} 积分，预留 {hold} 积分",
        "approval_only": "此卡片需在授权入口处理: {url}",
        "action_cmd": "可用操作: {cmd}",
        "cover_status": "封面状态: {status}",
        "selected_covers": "已选封面: {pairs}",
        "selected_cover": "已选封面: {cover_id}",
        "cover_candidates": "封面候选:",
        "failed_file": "失败文件: {path}",
        "uploaded_materials": "已上传素材（可用 --material-id 复用）:",
        "covers_changed_false": "作品封面变更: 未改动",
        "covers_changed_unknown": "作品封面变更: 未知（请先用 `unfoldx covers status` 查询）",
    },
}


class Emitter:
    def __init__(self, json_mode: bool, lang: str | None = None):
        self.json_mode = json_mode
        self.lang = lang if lang in _MESSAGES else _detect_lang()

    def note(self, message: str) -> None:
        print(redact_text(message), file=sys.stderr)

    def result(self, data: dict) -> None:
        data = tag_site_links(data, CLI_CAMPAIGN)
        if self.json_mode:
            print(json.dumps(redact({"schema": SCHEMA, "ok": True, "data": data}), ensure_ascii=False))
        else:
            print("\n".join(_human(redact(data), self.lang)))

    def error(self, err: UnfoldxError) -> None:
        payload = tag_site_links(err.to_payload(), CLI_CAMPAIGN)
        if self.json_mode:
            print(json.dumps(redact({"schema": SCHEMA, "ok": False, "error": payload}), ensure_ascii=False))
            return
        print(redact_text(f"error[{err.type}/{err.code}]: {err.message}"), file=sys.stderr)
        if payload.get("details"):
            print("\n".join(_human(redact(payload["details"]), self.lang)), file=sys.stderr)
        if err.retryable:
            after = f" after {err.retry_after_sec}s" if err.retry_after_sec else ""
            print(f"hint: this error is retryable{after}.", file=sys.stderr)


def _credits(data: dict, msg: dict) -> list[str]:
    wallet, key, limit = data["wallet"], data["credential"], data["auto_approve_limit"]
    lines = [
        msg["credits_limit"].format(
            limit=limit,
            daily_remaining=key["daily_remaining"],
            daily_credit_cap=key["daily_credit_cap"],
            route_credit_cap=key["route_credit_cap"],
        ),
        msg["credits_wallet"].format(available=wallet["available"], held=wallet["held"]),
    ]
    if limit == 0:
        lines.append(msg["credits_zero"])
    if key.get("next_release_at"):
        lines.append(msg["credits_release"].format(next_release_at=key["next_release_at"]))
    return lines


def _human(data: dict, lang: str = "en") -> list[str]:
    """Human output is a view of the same data; never invent answers or infer permission."""
    msg = _MESSAGES.get(lang, _MESSAGES["en"])
    if "dry_run" in data and "skills" in data and "hosts" in data:
        status = data["cli_status"]
        lines = [f"{status}: {data['cli']}", "Detected: " + (", ".join(data["hosts"]) or "no supported hosts")]
        lines.extend(f"  {row['action']}: {row['path']}" for row in data["skills"])
        if data["authorization"].get("logged_in"):
            lines.append("Authorized. Start a new agent session to use the UnfoldX skill.")
        if data.get("upgrade_hint"):
            lines.append(data["upgrade_hint"])
        return lines
    if "auto_approve_limit" in data:
        return _credits(data, msg)
    if "job_id" in data:
        default_status = msg["job_downloaded"] if data.get("path") else msg["job_submitted"]
        lines = [msg["job_line"].format(job_id=data["job_id"], status=data.get("status", default_status))]
        billing = data.get("billing") or {}
        if billing.get("status") in msg["billing"]:
            lines.append(msg["billing"][billing["status"]].format(credits=billing.get("credits")))
        if data.get("duration"):
            duration = data["duration"]
            measured, target, delta = (
                duration.get(k) for k in ("duration_seconds", "target_duration_seconds", "delta_ratio")
            )
            lines.append(
                msg["duration_line"].format(
                    measured=measured if measured is not None else msg["unknown"],
                    target=target if target is not None else msg["unspecified"],
                )
            )
            if delta is not None:
                lines.append(msg["duration_delta"].format(delta=delta))
            for key in ("duration_warning", "duration_note"):
                if duration.get(key):
                    lines.append(duration[key])
        if data.get("path"):
            return lines + [msg["saved"].format(path=data["path"]), f"SHA-256: {data.get('sha256', '')}"]
        if data.get("timeline"):
            lines.append(msg["timeline"].format(timeline=json.dumps(data["timeline"], ensure_ascii=False)))
        if data.get("error"):
            lines.append(str(data["error"]))
        return lines
    for collection in ("items", "kits", "voices", "styles", "accounts"):
        rows = data.get(collection)
        if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
            lines = []
            for row in rows:
                identifier = next(
                    (row[k] for k in ("material_id", "run_id", "brand_kit_id", "account_id", "draft_id", "id") if k in row),
                    "",
                )
                label = next(
                    (row[k] for k in ("title", "filename", "name", "display_name", "account_name") if row.get(k)),
                    "",
                )
                state = row.get("status") or row.get("state") or ""
                lines.append(f"{identifier}  {label}  {state}".strip())
            if data.get("next_page"):
                lines.append(msg["next_page_num"].format(next_page=data["next_page"]))
            return lines or [msg["no_results"]]
    if "run" in data:
        return _human(data["run"], lang) + (
            [msg["command_id"].format(command_id=data["command_id"])] if data.get("command_id") else []
        )
    if "workspaces" in data:
        lines = [
            msg["workspace_row"].format(
                workspace_id=row["workspace_id"],
                title=row.get("title") or msg["untitled"],
                runs=row["runs"],
            )
            for row in data["workspaces"]
        ]
        if data.get("next_cursor"):
            args = ["unfoldx", "workspaces", "list", "--cursor", data["next_cursor"]]
            query = data["query"]
            for flag, key in [("--query", "q"), ("--state", "state"), ("--limit", "limit")]:
                if query.get(key):
                    args.extend([flag, str(query[key])])
            lines.append(msg["next_page_cmd"].format(cmd=shlex.join(args)))
        return lines or [msg["no_workspaces"]]
    run_id = data.get("run_id")
    lines = []
    if run_id:
        state_suffix = msg["state_suffix"].format(state=data["state"]) if data.get("state") else ""
        lines.append(msg["run_line"].format(run_id=run_id) + state_suffix)
    if any(key in data for key in ("candidates", "selected_covers_by_aspect", "selected_cover_id")):
        if data.get("status"):
            lines.append(msg["cover_status"].format(status=data["status"]))
        by_aspect = data.get("selected_covers_by_aspect")
        if isinstance(by_aspect, dict) and by_aspect:
            order = [aspect for aspect in ("3:4", "4:3", "16:9") if aspect in by_aspect]
            order.extend(aspect for aspect in by_aspect if aspect not in order)
            pairs = ", ".join(f"{aspect}={by_aspect[aspect]}" for aspect in order)
            lines.append(msg["selected_covers"].format(pairs=pairs))
        elif data.get("selected_cover_id"):
            lines.append(msg["selected_cover"].format(cover_id=data["selected_cover_id"]))
        candidates = data.get("candidates")
        if isinstance(candidates, list) and candidates:
            lines.append(msg["cover_candidates"])
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                dims = f"{item['width']}x{item['height']}" if item.get("width") and item.get("height") else ""
                parts = [
                    str(item.get("id") or ""),
                    str(item.get("aspect") or ""),
                    dims,
                    str(item.get("source") or ""),
                    str(item.get("platform") or ""),
                    str(item.get("label") or ""),
                ]
                lines.append("  " + "  ".join(part for part in parts if part))
    if data.get("failed_file"):
        lines.append(msg["failed_file"].format(path=data["failed_file"]))
    if isinstance(data.get("uploaded_materials"), list) and data["uploaded_materials"]:
        lines.append(msg["uploaded_materials"])
        for row in data["uploaded_materials"]:
            if isinstance(row, dict) and row.get("material_id"):
                lines.append(f"  {row.get('file', '')} -> {row['material_id']}".strip())
    if "covers_changed" in data:
        if data["covers_changed"] is False:
            lines.append(msg["covers_changed_false"])
        elif data["covers_changed"] == "unknown":
            lines.append(msg["covers_changed_unknown"])
    if data.get("web_url"):
        lines.append(msg["web"].format(web_url=data["web_url"]))
    if "charged_credits" in data:
        value = data["charged_credits"] if data["charged_credits"] is not None else msg["pending"]
        lines.append(msg["charged"].format(value=value))
        for role, hold in data.get("holds", {}).items():
            lines.append(msg["hold_row"].format(role=role, credits=hold["credits"], status=hold["status"]))
    question = data.get("question")
    if question:
        lines.extend(_question(question, run_id, msg))
    if "questions" in data:
        for question in data["questions"]:
            lines.extend(_question(question, run_id, msg))
    if data.get("state") in ("queued", "running") and run_id:
        lines.append(msg["next_wait"].format(run_id=shlex.quote(run_id)))
    result = data.get("result") or data
    if result.get("message"):
        lines.append(result["message"])
    if data.get("state") == "completed" and result.get("ready") is False:
        lines.append(msg["completed_no_video"])
    if "artifacts" in result:
        for artifact in result["artifacts"]:
            lines.append(msg["download_cmd"].format(artifact_id=shlex.quote(artifact["artifact_id"])))
    if data.get("path"):
        lines.extend([msg["saved"].format(path=data["path"]), f"SHA-256: {data.get('sha256', '')}"])
    if data.get("recovery_command"):
        lines.append(msg["recover"].format(cmd=data["recovery_command"]))
    if data.get("next_action"):
        lines.append(data["next_action"])
    if data.get("failure"):
        lines.extend(_human(data["failure"], lang))
    return lines or [json.dumps(data, ensure_ascii=False, indent=2)]


def _question(card: dict, run_id: str | None, msg: dict) -> list[str]:
    lines = [card.get("text") or msg["please_confirm"]]
    for quote in (card.get("route_choice") or {}).get("quotes", []):
        lines.append(
            msg["quote_row"].format(
                route=quote["route"],
                low=quote.get("low", "?"),
                high=quote.get("high", "?"),
                hold=quote["hold"],
            )
        )
    for i, slide in enumerate((card.get("storyboard") or {}).get("slides", []), 1):
        lines.extend([f"{i}. {slide.get('title') or slide['uid']}", slide.get("spoken_text") or slide.get("narration", "")])
    if not card.get("answerable"):
        lines.append(msg["approval_only"].format(url=card.get("approval_url", "")))
    elif run_id:
        for example in card.get("answer_examples", []):
            flag, value = (
                ("--answer", example)
                if isinstance(example, str)
                else ("--answer-json", json.dumps(example, ensure_ascii=False))
            )
            cmd = shlex.join(["unfoldx", "runs", "answer", run_id, "--question", card["question_id"], flag, value])
            lines.append(msg["action_cmd"].format(cmd=cmd))
    return lines

"""Dual-mode output.

Machine mode (--json or stdout is not a TTY): stdout carries exactly one JSON
object per invocation, the same `unfoldx.v2` envelope the API uses; all
progress/log lines go to stderr. Everything passes through the redaction filter.
"""

from __future__ import annotations

import json
import shlex
import sys

from . import SCHEMA
from .errors import UnfoldxError
from .links import CLI_CAMPAIGN, tag_site_links
from .redact import redact, redact_text


class Emitter:
    def __init__(self, json_mode: bool):
        self.json_mode = json_mode

    def note(self, message: str) -> None:
        print(redact_text(message), file=sys.stderr)

    def result(self, data: dict) -> None:
        data = tag_site_links(data, CLI_CAMPAIGN)
        if self.json_mode:
            print(json.dumps(redact({"schema": SCHEMA, "ok": True, "data": data}), ensure_ascii=False))
        else:
            print("\n".join(_human(redact(data))))

    def error(self, err: UnfoldxError) -> None:
        payload = tag_site_links(err.to_payload(), CLI_CAMPAIGN)
        if self.json_mode:
            print(json.dumps(redact({"schema": SCHEMA, "ok": False, "error": payload}), ensure_ascii=False))
            return
        print(redact_text(f"error[{err.type}/{err.code}]: {err.message}"), file=sys.stderr)
        if payload.get("details"):
            print("\n".join(_human(redact(payload["details"]))), file=sys.stderr)
        if err.retryable:
            after = f" after {err.retry_after_sec}s" if err.retry_after_sec else ""
            print(f"hint: this error is retryable{after}.", file=sys.stderr)


_BILLING = {'not_started': '尚未预扣积分。', 'held': '已预扣 {credits} 积分，成片后结算，失败退回。',
            'settled': '已结算 {credits} 积分。', 'refunded': '预扣的积分已退回。'}


def _credits(data: dict) -> list[str]:
    wallet, key, limit = data['wallet'], data['credential'], data['auto_approve_limit']
    lines = [f"本 key 现在能自动确认 {limit} 积分（24 小时内剩余 {key['daily_remaining']}/{key['daily_credit_cap']}，"
             f"单次上限 {key['route_credit_cap']}）",
             f"钱包可用 {wallet['available']} 积分，生产中预扣 {wallet['held']} 积分"]
    if limit == 0:
        lines.append('每笔花费都要用户在网页上确认；这不代表账户不能花钱。')
    if key.get('next_release_at'):
        lines.append(f"最早一笔确认在 {key['next_release_at']} 后不再计入 24 小时额度")
    return lines


def _human(data: dict) -> list[str]:
    """Human output is a view of the same data; never invent answers or infer permission."""
    if 'dry_run' in data and 'skills' in data and 'hosts' in data:
        status = data["cli_status"]
        lines = [f"{status}: {data['cli']}", "Detected: " + (", ".join(data["hosts"]) or "no supported hosts")]
        lines.extend(f"  {row['action']}: {row['path']}" for row in data["skills"])
        if data["authorization"].get("logged_in"):
            lines.append("Authorized. Start a new agent session to use the UnfoldX skill.")
        if data.get("upgrade_hint"):
            lines.append(data["upgrade_hint"])
        return lines
    if 'auto_approve_limit' in data:
        return _credits(data)
    if 'job_id' in data:
        lines = [f"任务: {data['job_id']}  状态: {data.get('status', '已下载' if data.get('path') else '已提交')}"]
        billing = data.get('billing') or {}
        if billing.get('status') in _BILLING:
            lines.append(_BILLING[billing['status']].format(credits=billing.get('credits')))
        if data.get('duration'):
            duration = data['duration']
            measured, target, delta = (duration.get(k) for k in ('duration_seconds', 'target_duration_seconds', 'delta_ratio'))
            lines.append(f"成片时长: {measured if measured is not None else '未知'} 秒；目标: {target if target is not None else '未指定'} 秒。")
            if delta is not None:
                lines.append(f"时长偏差: {delta:+.1%}")
            for key in ('duration_warning', 'duration_note'):
                if duration.get(key):
                    lines.append(duration[key])
        if data.get('path'):
            return lines + [f"已保存: {data['path']}", f"SHA-256: {data.get('sha256', '')}"]
        if data.get('timeline'):
            lines.append('时间线: ' + json.dumps(data['timeline'], ensure_ascii=False))
        if data.get('error'):
            lines.append(str(data['error']))
        return lines
    for collection in ('items','kits','voices','styles','accounts'):
        rows = data.get(collection)
        if isinstance(rows,list) and all(isinstance(row,dict) for row in rows):
            lines=[]
            for row in rows:
                identifier=next((row[k] for k in ('material_id','run_id','brand_kit_id','account_id','draft_id','id') if k in row),'')
                label=next((row[k] for k in ('title','filename','name','display_name','account_name') if row.get(k)),'')
                state=row.get('status') or row.get('state') or ''
                lines.append(f'{identifier}  {label}  {state}'.strip())
            if data.get('next_page'):
                lines.append(f"下一页: --page {data['next_page']}（保持当前筛选条件）")
            return lines or ['没有匹配的结果。']
    if "run" in data:
        return _human(data["run"]) + ([f"命令 ID: {data['command_id']}"] if data.get("command_id") else [])
    if "workspaces" in data:
        lines = [f"{row['workspace_id']}  {row.get('title') or '未命名'}  ({row['runs']} 次运行)"
                 for row in data['workspaces']]
        if data.get('next_cursor'):
            args = ['unfoldx', 'workspaces', 'list', '--cursor', data['next_cursor']]
            query = data['query']
            for flag, key in [('--query', 'q'), ('--state', 'state'), ('--limit', 'limit')]:
                if query.get(key):
                    args.extend([flag, str(query[key])])
            lines.append("下一页: " + shlex.join(args))
        return lines or ['没有匹配的工作区。']
    run_id = data.get('run_id')
    lines = []
    if run_id:
        lines.append(f"运行: {run_id}" + (f"  状态: {data['state']}" if data.get('state') else ''))
    if data.get('web_url'):
        lines.append(f"网页: {data['web_url']}")
    if 'charged_credits' in data:
        lines.append(f"已结算积分: {data['charged_credits'] if data['charged_credits'] is not None else '待结算'}")
        for role, hold in data.get('holds', {}).items():
            lines.append(f"{role}: {hold['credits']} 积分 ({hold['status']})")
    question = data.get('question')
    if question:
        lines.extend(_question(question, run_id))
    if 'questions' in data:
        for question in data['questions']:
            lines.extend(_question(question, run_id))
    if data.get('state') in ('queued', 'running') and run_id:
        lines.append('下一步: unfoldx runs wait ' + shlex.quote(run_id))
    result = data.get('result') or data
    if result.get('message'):
        lines.append(result['message'])
    if data.get('state') == 'completed' and result.get('ready') is False:
        lines.append('本轮消息已结束，未交付新视频。请根据回复决定下一条消息。')
    if 'artifacts' in result:
        for artifact in result['artifacts']:
            lines.append('下载: unfoldx artifacts download ' + shlex.quote(artifact['artifact_id']) + ' --out ./out')
    if data.get('path'):
        lines.extend([f"已保存: {data['path']}", f"SHA-256: {data.get('sha256', '')}"])
    if data.get('recovery_command'):
        lines.append('恢复查询: ' + data['recovery_command'])
    if data.get('next_action'):
        lines.append(data['next_action'])
    if data.get('failure'):
        lines.extend(_human(data['failure']))
    return lines or [json.dumps(data, ensure_ascii=False, indent=2)]


def _question(card: dict, run_id: str | None) -> list[str]:
    lines = [card.get('text') or '请确认']
    for quote in (card.get('route_choice') or {}).get('quotes', []):
        lines.append(f"{quote['route']}: 预计 {quote.get('low', '?')}–{quote.get('high', '?')} 积分，预留 {quote['hold']} 积分")
    for i, slide in enumerate((card.get('storyboard') or {}).get('slides', []), 1):
        lines.extend([f"{i}. {slide.get('title') or slide['uid']}", slide.get('spoken_text') or slide.get('narration', '')])
    if not card.get('answerable'):
        lines.append('此卡片需在授权入口处理: ' + card.get('approval_url', ''))
    elif run_id:
        for example in card.get('answer_examples', []):
            flag, value = ('--answer', example) if isinstance(example, str) else ('--answer-json', json.dumps(example, ensure_ascii=False))
            lines.append('可用操作: ' + shlex.join(['unfoldx', 'runs', 'answer', run_id, '--question', card['question_id'], flag, value]))
    return lines

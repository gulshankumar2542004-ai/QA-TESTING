"""Report generation — JSON payload plus a self-contained printable HTML report."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime, timezone
from pathlib import Path

from ..config import settings
from ..db import query


def build_payload(run: dict, project: dict, user: dict) -> dict:
    results = query("SELECT * FROM results WHERE run_id=? ORDER BY created_at", (run["id"],))
    parsed = []
    for row in results:
        try:
            evidence = json.loads(row.get("evidence") or "{}")
        except ValueError:
            evidence = {}
        parsed.append(
            {
                "id": row["id"],
                "title": row["title"],
                "status": row["status"],
                "duration_ms": row["duration_ms"],
                "failure_step": row["failure_step"],
                "error_message": row["error_message"],
                "traceback": row["traceback"],
                "evidence": evidence,
                "root_cause": row["root_cause"],
                "severity": row["severity"],
                "screenshot": row["screenshot"],
                "test_case_id": row["test_case_id"],
            }
        )
    total = run.get("total") or len(parsed)
    passed = run.get("passed") or 0
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "brand": settings.app_name,
        "version": settings.version,
        "engine": run.get("engine"),
        "project": {
            "id": project["id"],
            "name": project["name"],
            "base_url": project["base_url"],
        },
        "run": {
            "id": run["id"],
            "status": run["status"],
            "started_at": run.get("started_at"),
            "finished_at": run.get("finished_at"),
            "duration_ms": run.get("duration_ms"),
            "note": run.get("note"),
            "total": total,
            "passed": passed,
            "failed": run.get("failed") or 0,
            "errored": run.get("errored") or 0,
            "pass_rate": round((passed / total) * 100, 1) if total else 0.0,
        },
        "prepared_by": {"name": user["name"], "email": user.get("email")},
        "results": parsed,
    }


def _badge(status: str) -> str:
    tone = {
        "passed": "#0f6e5c",
        "failed": "#c2410c",
        "error": "#8b1e3f",
        "skipped": "#6b7280",
    }.get(status, "#6b7280")
    return (
        f'<span class="badge" style="--tone:{tone}">{html.escape(status.upper())}</span>'
    )


def _screenshot_block(path: str | None) -> str:
    if not path:
        return ""
    file = settings.screenshot_dir / path
    if not file.exists() or file.stat().st_size > 3_000_000:
        return ""
    try:
        encoded = base64.b64encode(file.read_bytes()).decode()
    except OSError:
        return ""
    return (
        f'<figure class="shot"><img alt="Failure screenshot" src="data:image/png;base64,{encoded}"/>'
        "<figcaption>Captured at the moment of failure</figcaption></figure>"
    )


def render_html(payload: dict) -> str:
    run = payload["run"]
    project = payload["project"]
    results = payload["results"]
    rows = []
    detail_cards = []
    for item in results:
        evidence = item.get("evidence") or {}
        steps = evidence.get("steps") or []
        step_rows = "".join(
            f"<tr><td>{s.get('index', '')}</td><td><code>{html.escape(str(s.get('action', '')))}</code></td>"
            f"<td>{html.escape(str(s.get('detail', ''))[:220])}</td>"
            f"<td>{html.escape(str(s.get('status', '')))}</td><td>{s.get('ms', 0)}ms</td></tr>"
            for s in steps
        )
        console = "".join(
            f"<li><b>{html.escape(str(c.get('type', '')))}</b> {html.escape(str(c.get('text', ''))[:400])}</li>"
            for c in (evidence.get("console") or [])
        )
        network = "".join(
            f"<li><b>{r.get('status')}</b> {html.escape(str(r.get('method', '')))} "
            f"{html.escape(str(r.get('url', ''))[:200])}</li>"
            for r in (evidence.get("network") or [])
        )
        rows.append(
            "<tr>"
            f"<td>{_badge(item['status'])}</td>"
            f"<td>{html.escape(item['title'])}</td>"
            f"<td>{html.escape(item.get('severity') or '—')}</td>"
            f"<td>{item['duration_ms']}ms</td>"
            "</tr>"
        )
        if item["status"] != "passed":
            detail_cards.append(
                f"""
        <section class="card">
          <header><h3>{html.escape(item['title'])}</h3>{_badge(item['status'])}</header>
          <p class="meta">Severity <b>{html.escape(item.get('severity') or 'n/a')}</b>
             · failed step <b>{item.get('failure_step') or '—'}</b>
             · {item['duration_ms']}ms</p>
          <p class="error"><code>{html.escape(item.get('error_message') or 'No error message')}</code></p>
          <h4>Likely root cause</h4>
          <p>{html.escape(item.get('root_cause') or 'No analysis produced.')}</p>
          {_screenshot_block(item.get('screenshot'))}
          <h4>Step log</h4>
          <table class="steps"><thead><tr><th>#</th><th>Action</th><th>Target</th><th>Result</th><th>Time</th></tr></thead>
          <tbody>{step_rows or '<tr><td colspan="5">No steps recorded.</td></tr>'}</tbody></table>
          {f'<h4>Console</h4><ul class="logs">{console}</ul>' if console else ''}
          {f'<h4>Network responses ≥ 400</h4><ul class="logs">{network}</ul>' if network else ''}
        </section>"""
            )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(project['name'])} — QA report {html.escape(run['id'])}</title>
<style>
  :root {{ --ink:#14160f; --paper:#f6f3ea; --rule:#d7d0bf; --accent:#c2410c; --mint:#0f6e5c; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:48px 24px; background:var(--paper); color:var(--ink);
    font:15px/1.6 "Instrument Sans",-apple-system,"Segoe UI",Roboto,sans-serif; }}
  .wrap {{ max-width:960px; margin:0 auto; }}
  .eyebrow {{ letter-spacing:.24em; text-transform:uppercase; font-size:11px; font-weight:700; color:var(--accent); }}
  h1 {{ font-size:38px; line-height:1.05; margin:8px 0 4px; letter-spacing:-.02em; }}
  h2 {{ font-size:15px; letter-spacing:.18em; text-transform:uppercase; margin:44px 0 12px; color:#59523f; }}
  h3 {{ font-size:18px; margin:0; }}
  h4 {{ font-size:12px; letter-spacing:.16em; text-transform:uppercase; margin:22px 0 6px; color:#59523f; }}
  .lede {{ color:#59523f; margin:0; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-top:22px; }}
  .stat {{ border:1px solid var(--rule); border-radius:14px; padding:16px; background:#fffcF4; }}
  .stat b {{ display:block; font-size:30px; letter-spacing:-.02em; }}
  .stat span {{ font-size:11px; letter-spacing:.16em; text-transform:uppercase; color:#6a6353; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  th, td {{ text-align:left; padding:10px 8px; border-bottom:1px solid var(--rule); vertical-align:top; }}
  th {{ font-size:11px; letter-spacing:.14em; text-transform:uppercase; color:#6a6353; }}
  .badge {{ border:1px solid var(--tone); color:var(--tone); border-radius:99px; padding:2px 10px;
    font-size:10px; letter-spacing:.12em; font-weight:700; }}
  .card {{ border:1px solid var(--rule); border-radius:16px; padding:20px; margin:14px 0; background:#fffcF4; }}
  .card header {{ display:flex; justify-content:space-between; align-items:center; gap:12px; }}
  .meta {{ color:#6a6353; font-size:13px; margin:6px 0; }}
  .error code {{ display:block; background:#f1ece0; border-left:3px solid var(--accent);
    padding:10px 12px; border-radius:6px; font-size:12.5px; white-space:pre-wrap; word-break:break-word; }}
  .shot img {{ width:100%; border:1px solid var(--rule); border-radius:10px; display:block; }}
  figcaption {{ font-size:12px; color:#6a6353; margin-top:6px; }}
  ul.logs {{ margin:0; padding-left:18px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; }}
  footer {{ margin-top:48px; border-top:1px solid var(--rule); padding-top:14px; font-size:12px; color:#7b735f; }}
  @media print {{ body {{ padding:0; background:#fff; }} .card,.stat {{ break-inside:avoid; }} }}
</style></head>
<body><div class="wrap">
  <p class="eyebrow">{html.escape(payload['brand'])} · testing report</p>
  <h1>{html.escape(project['name'])}</h1>
  <p class="lede">{html.escape(project['base_url'])} · run <code>{html.escape(run['id'])}</code>
     · {html.escape(str(run.get('started_at') or ''))}</p>

  <div class="grid">
    <div class="stat"><b>{run['pass_rate']}%</b><span>pass rate</span></div>
    <div class="stat"><b>{run['total']}</b><span>approved tests</span></div>
    <div class="stat"><b>{run['failed']}</b><span>failed</span></div>
    <div class="stat"><b>{run['errored']}</b><span>runner errors</span></div>
    <div class="stat"><b>{round((run.get('duration_ms') or 0)/1000, 1)}s</b><span>wall clock</span></div>
  </div>
  {f"<p class='lede' style='margin-top:16px'><b>Runner note:</b> {html.escape(run['note'])}</p>" if run.get('note') else ""}

  <h2>Case outcome</h2>
  <table><thead><tr><th>Result</th><th>Test case</th><th>Severity</th><th>Duration</th></tr></thead>
  <tbody>{''.join(rows) or '<tr><td colspan="4">No results recorded.</td></tr>'}</tbody></table>

  <h2>Failure investigation</h2>
  {''.join(detail_cards) or '<p class="lede">No failures in this run.</p>'}

  <footer>
    Generated {html.escape(payload['generated_at'])} by {html.escape(payload['prepared_by']['name'])}
    ({html.escape(str(payload['prepared_by'].get('email') or 'no email'))}) · engine
    {html.escape(str(payload.get('engine') or 'playwright'))} · {html.escape(payload['brand'])} v{payload['version']}.
    Root-cause statements describe the most likely explanation for the collected evidence, not a confirmed defect.
  </footer>
</div></body></html>"""

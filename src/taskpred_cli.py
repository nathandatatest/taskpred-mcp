"""Zero-dependency CLI for navigating Taskpred with Bearer tokens (no browser required)."""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any


def _is_loopback_url(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").strip("[]").lower()
    if host in {"127.0.0.1", "localhost", "::1"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class TaskpredClient:
    """Thin stdlib HTTP client using Authorization: Bearer <token>."""

    def __init__(self, base_url: str, token: str | None = None, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def request(self, method: str, path: str, *, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> tuple[int, Any]:
        url = f"{self.base_url}{path}"
        req_headers = {"Accept": "application/json"}
        if self.token:
            req_headers["Authorization"] = f"Bearer {self.token}"
        if headers:
            req_headers.update(headers)
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method.upper())
        try:
            if _is_loopback_url(url):
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                ctx = opener.open(req, timeout=self.timeout)
            else:
                ctx = urllib.request.urlopen(req, timeout=self.timeout)
            with ctx as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                ctype = resp.headers.get("Content-Type", "")
                if "json" in ctype or raw.lstrip().startswith(("{", "[")):
                    try:
                        parsed = json.loads(raw)
                    except json.JSONDecodeError:
                        parsed = raw
                else:
                    parsed = raw
                return resp.status, parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = {"_type": "Error", "message": raw or str(exc)}
            return exc.code, parsed
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", None) or str(exc)
            return 0, {"_type": "Error", "message": f"Request failed: {reason}"}


def _emit(status: int, data: Any, *, raw_text: bool = False) -> int:
    if raw_text and isinstance(data, str):
        print(data)
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0 if 200 <= status < 300 else 1


def compute_pr_risk_assessment(
    project_id: int,
    prior_suggestion: dict[str, Any],
    linked_forecasts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Combine prior base-rate suggestion and open linked forecasts into a delivery risk band."""
    candidates: list[float] = []
    raw_prior = prior_suggestion.get("suggested_prior") if isinstance(prior_suggestion, dict) else None
    if raw_prior is not None and not isinstance(raw_prior, bool):
        try:
            prior_val = float(raw_prior)
        except (TypeError, ValueError):
            prior_val = None
        if prior_val is not None and math.isfinite(prior_val):
            candidates.append(prior_val)

    open_linked = [
        f
        for f in linked_forecasts
        if isinstance(f, dict)
        and f.get("status") == "open"
        and isinstance(f.get("probability"), (int, float))
        and not isinstance(f.get("probability"), bool)
        and math.isfinite(float(f["probability"]))
    ]
    for f in open_linked:
        candidates.append(float(f["probability"]))

    min_prob = min(candidates) if candidates else None
    risk_band = (
        "high"
        if (min_prob is not None and min_prob < 0.45)
        else ("medium" if (min_prob is not None and min_prob < 0.70) else "low")
    )
    if min_prob is None:
        advisory = "Low risk: no numeric prior suggestion or open linked forecast probabilities available."
    else:
        linked_note = f" across {len(open_linked)} open linked forecast(s)" if open_linked else ""
        if risk_band == "high":
            advisory = (
                f"High delivery risk (lowest probability {min_prob:.2f}{linked_note}); "
                "consider reducing scope or flagging blockers."
            )
        elif risk_band == "medium":
            advisory = (
                f"Medium delivery risk (lowest probability {min_prob:.2f}{linked_note}); "
                "monitor dependencies closely."
            )
        else:
            advisory = f"Low delivery risk (lowest probability {min_prob:.2f}{linked_note})."

    return {
        "project_id": project_id,
        "prior_suggestion": prior_suggestion,
        "linked_forecasts": linked_forecasts,
        "risk_band": risk_band,
        "advisory": advisory,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="taskpred-cli", description="Taskpred code-first CLI")
    parser.add_argument("--url", default=os.environ.get("TASKPRED_URL", "http://127.0.0.1:8780"))
    parser.add_argument("--token", default=os.environ.get("TASKPRED_TOKEN"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("llms", help="Fetch /llms.txt agent instructions")
    sub.add_parser("check", help="Verify /api/v3/root and /api/v3/projects connectivity")

    p_proj = sub.add_parser("projects", help="Project operations")
    proj_sub = p_proj.add_subparsers(dest="action", required=True)
    proj_sub.add_parser("list", help="List visible projects")

    p_dig = sub.add_parser("digest", help="Fetch compact single-call project digest")
    p_dig.add_argument("project_id", type=int)

    p_iss = sub.add_parser("issues", help="Issue operations")
    iss_sub = p_iss.add_subparsers(dest="action", required=True)

    p_il = iss_sub.add_parser("list")
    p_il.add_argument("--project-id", type=int)
    p_il.add_argument("--jql", default="")
    p_il.add_argument("--search", default="")
    p_il.add_argument("--status-open")
    p_il.add_argument("--status-id", type=int)
    p_il.add_argument("--type-id", type=int)
    p_il.add_argument("--priority-id", type=int)
    p_il.add_argument("--assigned-to-id", type=int)
    p_il.add_argument("--sort-by")
    p_il.add_argument("--sort-dir", choices=["asc", "desc"])
    p_il.add_argument("--limit", type=int, default=50)
    p_il.add_argument("--offset", type=int, default=0)

    p_ig = iss_sub.add_parser("get")
    p_ig.add_argument("ref")
    p_ig.add_argument("--full", action="store_true", help="Fetch full HAL issue payload instead of compact")

    p_ic = iss_sub.add_parser("create")
    p_ic.add_argument("--project-key")
    p_ic.add_argument("--project-id", type=int)
    p_ic.add_argument("--subject", required=True)
    p_ic.add_argument("--type")
    p_ic.add_argument("--status")
    p_ic.add_argument("--priority")
    p_ic.add_argument("--assignee")
    p_ic.add_argument("--sprint")
    p_ic.add_argument("--description", default="")
    p_ic.add_argument("--dry-run", action="store_true")
    p_ic.add_argument("--idempotency-key")

    p_iu = iss_sub.add_parser("update")
    p_iu.add_argument("ref")
    p_iu.add_argument("--subject")
    p_iu.add_argument("--status")
    p_iu.add_argument("--priority")
    p_iu.add_argument("--assignee")
    p_iu.add_argument("--lock-version", type=int)
    p_iu.add_argument("--dry-run", action="store_true")

    p_icm = iss_sub.add_parser("comment")
    p_icm.add_argument("ref")
    p_icm.add_argument("text")
    p_icm.add_argument("--idempotency-key")

    p_ia = iss_sub.add_parser("allowed-statuses")
    p_ia.add_argument("ref")

    p_ir = iss_sub.add_parser("restore")
    p_ir.add_argument("ref")

    p_inb = sub.add_parser("inbox", help="List unread/recent notifications")
    p_inb.add_argument("--limit", type=int, default=25)

    p_fc = sub.add_parser("forecasts", help="Team Forecast operations")
    fc_sub = p_fc.add_subparsers(dest="action", required=True)

    p_fl = fc_sub.add_parser("list")
    p_fl.add_argument("project_id", type=int)
    p_fl.add_argument("--limit", type=int, default=50)
    p_fl.add_argument("--offset", type=int, default=0)
    p_fl.add_argument("--issue-id", type=int)

    p_fg = fc_sub.add_parser("get")
    p_fg.add_argument("project_id", type=int)
    p_fg.add_argument("forecast_id", type=int)

    p_fcr = fc_sub.add_parser("create")
    p_fcr.add_argument("project_id", type=int)
    p_fcr.add_argument("--question", required=True)
    p_fcr.add_argument("--criteria", required=True)
    p_fcr.add_argument("--closes-at", required=True)
    p_fcr.add_argument("--issue-id", type=int)
    p_fcr.add_argument("--liquidity", type=int, default=50)
    p_fcr.add_argument("--prior-probability", type=float)

    p_fq = fc_sub.add_parser("quote")
    p_fq.add_argument("project_id", type=int)
    p_fq.add_argument("forecast_id", type=int)
    p_fq.add_argument("--side", choices=["yes", "no"], required=True)
    p_fq.add_argument("--shares", type=int, required=True)

    p_fc_conf = fc_sub.add_parser("confirm", help="Confirm a quoted trade with explicit quote version and idempotency key")
    p_fc_conf.add_argument("project_id", type=int)
    p_fc_conf.add_argument("forecast_id", type=int)
    p_fc_conf.add_argument("--side", choices=["yes", "no"], required=True)
    p_fc_conf.add_argument("--shares", type=int, required=True)
    p_fc_conf.add_argument("--version", type=int, required=True)
    p_fc_conf.add_argument("--idempotency-key", required=True)
    p_fc_conf.add_argument("--max-cost-ticks", type=int)
    p_fc_conf.add_argument("--rationale", type=str)
    p_fc_conf.add_argument("--shielded", action="store_true")

    p_fs = fc_sub.add_parser("sell", help="Sell existing Yes/No shares on an open forecast for an early exit")
    p_fs.add_argument("project_id", type=int)
    p_fs.add_argument("forecast_id", type=int)
    p_fs.add_argument("--side", choices=["yes", "no"], required=True)
    p_fs.add_argument("--shares", type=int, required=True)
    p_fs.add_argument("--version", type=int, required=True)
    p_fs.add_argument("--idempotency-key", required=True)
    p_fs.add_argument("--min-proceeds-ticks", type=int)
    p_fs.add_argument("--rationale", type=str)
    p_fs.add_argument("--shielded", action="store_true")

    p_fcal = fc_sub.add_parser("calibration", help="Fetch private Brier calibration metrics and opted-in leaderboard entries")
    p_fcal.add_argument("project_id", type=int)

    p_fpr = fc_sub.add_parser("pr-risk-check", help="Estimate PR or milestone delivery risk using base rates and linked forecasts")
    p_fpr.add_argument("project_id", type=int)
    p_fpr.add_argument("--issue-id", type=int)
    p_fpr.add_argument("--target-points", type=float)
    p_fpr.add_argument("--target-issues", type=int)
    p_fpr.add_argument("--days-remaining", type=int)

    p_fd = fc_sub.add_parser("dispute", help="Dispute a proposed oracle outcome while the dispute window is open")
    p_fd.add_argument("project_id", type=int)
    p_fd.add_argument("forecast_id", type=int)
    p_fd.add_argument("--reason", required=True)

    p_fos = fc_sub.add_parser("oracles-sweep", help="Trigger oracle sweep for a project")
    p_fos.add_argument("project_id", type=int)

    p_ft = fc_sub.add_parser("trade", help="Deprecated: use quote + confirm (requires --version/--idempotency-key or --legacy-auto-quote)")
    p_ft.add_argument("project_id", type=int)
    p_ft.add_argument("forecast_id", type=int)
    p_ft.add_argument("--side", choices=["yes", "no"], required=True)
    p_ft.add_argument("--shares", type=int, required=True)
    p_ft.add_argument("--version", type=int)
    p_ft.add_argument("--idempotency-key")
    p_ft.add_argument("--max-cost-ticks", type=int)
    p_ft.add_argument("--legacy-auto-quote", action="store_true")

    p_fr = fc_sub.add_parser("resolve")
    p_fr.add_argument("project_id", type=int)
    p_fr.add_argument("forecast_id", type=int)
    p_fr.add_argument("--outcome", choices=["yes", "no", "cancelled"], required=True)
    p_fr.add_argument("--note", required=True)

    p_tk = sub.add_parser("tokens", help="Manage API tokens (requires browser session + X-CSRF-Token; Bearer tokens cannot manage tokens)")
    tk_sub = p_tk.add_subparsers(dest="action", required=True)
    tk_sub.add_parser("list", help="List API tokens (session cookie required)")
    p_tkc = tk_sub.add_parser("create", help="Create API token (session cookie + X-CSRF-Token required)")
    p_tkc.add_argument("--name", required=True)
    p_tkc.add_argument("--scopes", nargs="+", default=["read", "write", "forecast"])
    p_tkc.add_argument("--project-id", type=int)
    p_tkr = tk_sub.add_parser("revoke", help="Revoke API token (session cookie + X-CSRF-Token required)")
    p_tkr.add_argument("token_id", type=int)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = TaskpredClient(args.url, args.token)

    if args.cmd == "llms":
        st, body = client.request("GET", "/llms.txt")
        return _emit(st, body, raw_text=True)
    if args.cmd == "check":
        root_st, root_body = client.request("GET", "/api/v3/root")
        if not (200 <= root_st < 300):
            return _emit(root_st, root_body)
        proj_st, proj_body = client.request("GET", "/api/v3/projects")
        if not (200 <= proj_st < 300):
            return _emit(proj_st, proj_body)
        projects_count = (
            len(proj_body.get("_embedded", {}).get("elements", []))
            if isinstance(proj_body, dict)
            else None
        )
        return _emit(
            200,
            {
                "ok": True,
                "url": client.base_url,
                "mode": root_body.get("mode") if isinstance(root_body, dict) else None,
                "projects_count": projects_count,
            },
        )
    if args.cmd == "projects":
        if args.action == "list":
            return _emit(*client.request("GET", "/api/v3/projects"))
    if args.cmd == "digest":
        st, body = client.request("GET", f"/api/team/projects/{args.project_id}/digest")
        return _emit(st, body)
    if args.cmd == "inbox":
        st, body = client.request("GET", f"/api/v3/notifications?compact=1&limit={args.limit}")
        return _emit(st, body)
    if args.cmd == "issues":
        if args.action == "list":
            params = {"compact": "1", "limit": str(args.limit), "offset": str(args.offset)}
            for arg_name, param_name in (
                ("project_id", "project_id"),
                ("jql", "jql"),
                ("search", "search"),
                ("status_open", "status_open"),
                ("status_id", "status_id"),
                ("type_id", "type_id"),
                ("priority_id", "priority_id"),
                ("assigned_to_id", "assigned_to_id"),
                ("sort_by", "sort_by"),
                ("sort_dir", "sort_dir"),
            ):
                val = getattr(args, arg_name, None)
                if val is not None and val != "":
                    params[param_name] = str(val)
            qs = urllib.parse.urlencode(params)
            return _emit(*client.request("GET", f"/api/v3/work_packages?{qs}"))
        if args.action == "get":
            qs = "" if args.full else "?compact=1"
            return _emit(*client.request("GET", f"/api/v3/work_packages/{urllib.parse.quote(args.ref)}{qs}"))
        if args.action == "create":
            payload: dict[str, Any] = {"subject": args.subject, "description": args.description}
            for k in ("project_key", "project_id", "type", "status", "priority", "assignee", "sprint"):
                v = getattr(args, k, None)
                if v is not None:
                    payload[k] = v
            hdrs = {"Idempotency-Key": args.idempotency_key} if args.idempotency_key else None
            qs = "?dry_run=1" if args.dry_run else ""
            return _emit(*client.request("POST", f"/api/v3/work_packages{qs}", payload=payload, headers=hdrs))
        if args.action == "update":
            payload = {}
            for k in ("subject", "status", "priority", "assignee", "lock_version"):
                v = getattr(args, k, None)
                if v is not None:
                    payload[k] = v
            qs = "?dry_run=1" if args.dry_run else ""
            return _emit(*client.request("PATCH", f"/api/v3/work_packages/{urllib.parse.quote(args.ref)}{qs}", payload=payload))
        if args.action == "comment":
            hdrs = {"Idempotency-Key": args.idempotency_key} if args.idempotency_key else None
            return _emit(*client.request("POST", f"/api/v3/work_packages/{urllib.parse.quote(args.ref)}/activities", payload={"comment": args.text}, headers=hdrs))
        if args.action == "allowed-statuses":
            return _emit(*client.request("GET", f"/api/v3/work_packages/{urllib.parse.quote(args.ref)}/allowed_statuses"))
        if args.action == "restore":
            return _emit(*client.request("POST", f"/api/v3/work_packages/{urllib.parse.quote(args.ref)}/restore", payload={}))
    if args.cmd == "forecasts":
        base = f"/api/team/projects/{args.project_id}/forecasts"
        if args.action == "list":
            params = {"compact": "1", "limit": str(args.limit), "offset": str(args.offset)}
            if args.issue_id is not None:
                params["issue_id"] = str(args.issue_id)
            qs = urllib.parse.urlencode(params)
            return _emit(*client.request("GET", f"{base}?{qs}"))
        if args.action == "get":
            return _emit(*client.request("GET", f"{base}/{args.forecast_id}"))
        if args.action == "create":
            payload = {"question": args.question, "criteria": args.criteria, "closes_at": args.closes_at, "liquidity": args.liquidity}
            if args.issue_id is not None:
                payload["issue_id"] = args.issue_id
            if args.prior_probability is not None:
                payload["prior_probability"] = args.prior_probability
            return _emit(*client.request("POST", base, payload=payload))
        if args.action == "quote":
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/quote", payload={"side": args.side, "shares": args.shares}))
        if args.action == "confirm":
            payload: dict[str, Any] = {
                "side": args.side,
                "shares": args.shares,
                "version": args.version,
                "idempotency_key": args.idempotency_key,
            }
            if args.max_cost_ticks is not None:
                payload["max_cost_ticks"] = args.max_cost_ticks
            if args.rationale is not None:
                payload["rationale"] = args.rationale
            if args.shielded:
                payload["is_shielded"] = True
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/trades", payload=payload))
        if args.action == "sell":
            payload = {
                "action": "sell",
                "channel": "api",
                "side": args.side,
                "shares": args.shares,
                "version": args.version,
                "idempotency_key": args.idempotency_key,
            }
            if args.min_proceeds_ticks is not None:
                payload["min_proceeds_ticks"] = args.min_proceeds_ticks
            if args.rationale is not None:
                payload["rationale"] = args.rationale
            if args.shielded:
                payload["is_shielded"] = True
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/sell", payload=payload))
        if args.action == "calibration":
            return _emit(*client.request("GET", f"{base}/calibration"))
        if args.action == "pr-risk-check":
            params = {}
            if args.target_points is not None:
                params["target_points"] = str(args.target_points)
            if args.target_issues is not None:
                params["target_issues"] = str(args.target_issues)
            if args.days_remaining is not None:
                params["days_remaining"] = str(args.days_remaining)
            qs = f"?{urllib.parse.urlencode(params)}" if params else ""
            prior_st, prior_body = client.request("GET", f"{base}/prior-suggestion{qs}")
            if not (200 <= prior_st < 300):
                return _emit(prior_st, prior_body)
            linked_forecasts: list[dict[str, Any]] = []
            if args.issue_id is not None:
                fc_qs = urllib.parse.urlencode({"compact": "1", "limit": "20", "issue_id": str(args.issue_id)})
                fc_st, fc_body = client.request("GET", f"{base}?{fc_qs}")
                if not (200 <= fc_st < 300):
                    return _emit(fc_st, fc_body)
                if isinstance(fc_body, dict) and isinstance(fc_body.get("forecasts"), list):
                    linked_forecasts = fc_body["forecasts"]
            return _emit(
                200,
                compute_pr_risk_assessment(
                    args.project_id,
                    prior_body if isinstance(prior_body, dict) else {},
                    linked_forecasts,
                ),
            )
        if args.action == "dispute":
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/dispute", payload={"reason": args.reason}))
        if args.action == "oracles-sweep":
            return _emit(*client.request("POST", f"{base}/oracles/sweep", payload={}))
        if args.action == "trade":
            print("Warning: 'forecasts trade' is deprecated; use 'forecasts quote' then 'forecasts confirm'.", file=sys.stderr)
            if args.version is not None and args.idempotency_key:
                payload = {
                    "side": args.side,
                    "shares": args.shares,
                    "version": args.version,
                    "idempotency_key": args.idempotency_key,
                }
                if args.max_cost_ticks is not None:
                    payload["max_cost_ticks"] = args.max_cost_ticks
                return _emit(*client.request("POST", f"{base}/{args.forecast_id}/trades", payload=payload))
            if not args.legacy_auto_quote:
                return _emit(
                    422,
                    {
                        "_type": "Error",
                        "message": "Auto-quoting in 'forecasts trade' is deprecated. Use 'forecasts quote' + 'forecasts confirm', or pass --version and --idempotency-key (or --legacy-auto-quote).",
                    },
                )
            q_st, quote = client.request("POST", f"{base}/{args.forecast_id}/quote", payload={"side": args.side, "shares": args.shares})
            if q_st != 200:
                return _emit(q_st, quote)
            ikey = args.idempotency_key or uuid.uuid4().hex
            payload = {"side": args.side, "shares": args.shares, "version": quote["version"], "idempotency_key": ikey}
            if args.max_cost_ticks is not None:
                payload["max_cost_ticks"] = args.max_cost_ticks
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/trades", payload=payload))
        if args.action == "resolve":
            return _emit(*client.request("POST", f"{base}/{args.forecast_id}/resolve", payload={"outcome": args.outcome, "note": args.note}))
    if args.cmd == "tokens":
        if args.action == "list":
            return _emit(*client.request("GET", "/api/team/tokens"))
        if args.action == "create":
            payload = {"name": args.name, "scopes": args.scopes}
            if args.project_id is not None:
                payload["project_id"] = args.project_id
            return _emit(*client.request("POST", "/api/team/tokens", payload=payload))
        if args.action == "revoke":
            return _emit(*client.request("DELETE", f"/api/team/tokens/{args.token_id}"))
    return 1


if __name__ == "__main__":
    sys.exit(main())

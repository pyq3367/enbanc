"""Command line entry point: python -m enbanc <command>."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from .arbiter import escalate, review
from .dispatch import Task, dispatch
from .inspect import DEFAULT_STALL_MIN, DEFAULT_THIN_TOKENS, inspect_root
from .mandate import Mandate
from .providers import CliProvider, MockProvider
from .route import route
from .scoring import describe, resolve
from .state import Run
from .verifiers import default_verifiers


def _non_negative_float(text: str) -> float:
    """A negative backoff turns into time.sleep(-1) and leaves the task running."""
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return value


def _retry_count(text: str) -> int:
    """Bound the retries: each one is a billed call and an exponential wait."""
    value = int(text)
    if value < 0 or value > 10:
        raise argparse.ArgumentTypeError("must be between 0 and 10")
    return value


def _root(args) -> Path:
    return Path(args.root or os.environ.get("ENBANC_ROOT", "runs"))


def _factory(args):
    if args.provider == "mock":
        quality = 1.0 if args.quality >= 0.5 else 0.3

        def make(role: str):
            return MockProvider(quality=quality, seed=role)

        return make

    if args.provider != "cli":
        raise SystemExit("不支持该 provider；账户登录与模型权限需要用户人工确认，未调用模型")

    template = shlex.split(args.provider_cli or "")
    if not template:
        raise SystemExit("--provider cli requires --provider-cli")

    def make(role: str):
        return CliProvider(template, name=f"cli:{role}")

    return make


def cmd_init(a):
    run = Run.init(a.run_id, Path(a.requirement_file).read_text(encoding="utf-8")
                   if a.requirement_file else a.requirement, _root(a), a.main_model or "")
    print(run.render())
    print(f"frozen at {run.requirement_path}")
    return 0


def cmd_render(a):
    run = Run.load(a.run_id, _root(a))
    print(run.render())
    return 0


def cmd_collect(a):
    run = Run.load(a.run_id, _root(a))
    changes = run.collect()
    for c in changes:
        print("  " + c)
    if not changes:
        print("already consistent")
    print(run.render())
    return 0


def cmd_stage(a):
    run = Run.load(a.run_id, _root(a))
    try:
        run.set_stage(a.set, force=a.force, reason=a.reason or "",
                      accept_residual=bool(getattr(a, "accept_residual", False)),
                      allow_solo=bool(getattr(a, "allow_solo", False)),
                      force_kind=getattr(a, "force_kind", "user_stop") or "user_stop",
                      allow_degraded=bool(getattr(a, "allow_degraded", False)))
    except (PermissionError, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return getattr(e, "code", 1)
    print(run.render())
    if run.state.get("solo_waiver"):
        w = run.state["solo_waiver"]
        print(f"⚠ single-handed run waived at {w.get('stage')}: {w.get('reason')} "
              "— list it as a degraded path in the delivery note")
    if run.state.get("force_skip_quantity_gate"):
        print("⚠ quantity gate forced past — recorded in force_skip_quantity_gate")
    if run.state.get("degraded_stages"):
        d = run.state["degraded_stages"][-1]
        print(f"⚠ entered {d.get('stage')} with no finished path: {d.get('reason')}")
    if run.state.get("outcome") == "stopped_by_user":
        print(f"⚠ delivered as stopped_by_user: {run.state.get('outcome_reason')}")
    if run.state.get("outcome") == "degraded_delivery":
        factors = run.state.get("outcome_degrade_factors") or []
        print(f"⚠ delivered as degraded_delivery ({len(factors)} factor(s)): {run.state.get('outcome_reason')}")
        for f in factors:
            print(f"  - {f}")
    if run.state.get("outcome") == "accepted_with_residual":
        print("⚠ delivered with %d accepted finding(s) — list them in the delivery note"
              % len(run.state.get("outcome_residual") or []))
    if a.set == "P5" and run.is_passed():
        last = run.last_review() or {}
        open_items = len(last.get("issues") or [])
        if open_items:
            print(f"⚠ pass with {open_items} open finding(s) — list them in the delivery note")
    return 0


def cmd_sub(a):
    run = Run.load(a.run_id, _root(a))
    try:
        task = run.register_sub(a.id, a.status, model=a.model or "",
                                channel=a.channel or "native",
                                artifact=a.artifact or "", note=a.note or "",
                                timeout=a.timeout)
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    print(f"registered {a.id}: {task.get('status')} on channel {task.get('channel')}")
    print(Run.load(a.run_id, _root(a)).render())
    return 0


def cmd_abandon(a):
    run = Run.load(a.run_id, _root(a))
    try:
        run.abandon(a.reason or "")
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    print(Run.load(a.run_id, _root(a)).render())
    print("abandoned: no delivery recorded; the cursor is kept for review")
    return 0


def cmd_queue(a):
    run = Run.load(a.run_id, _root(a))
    q = run.queue()
    if not q["tasks"]:
        print("queue is empty")
        return 0
    for tid, t in sorted(q["tasks"].items()):
        print(f"  {tid:<14} {t.get('status','?'):<12} round={t.get('round','?')}")
    return 0


def cmd_dispatch(a):
    run = Run.load(a.run_id, _root(a))
    spec = json.loads(Path(a.tasks).read_text(encoding="utf-8"))
    tasks = [Task(**{k: v for k, v in t.items() if k in Task.__dataclass_fields__}) for t in spec]
    results = dispatch(run, tasks, _factory(a), max_parallel=a.max_parallel,
                       force=a.force, resume=a.resume, retries=a.retries,
                       backoff_base=a.backoff_base)
    for r in results:
        print(f"  {r['id']:<14} {r['status']}")
    print(run.render())
    return 0 if all(r["status"] in ("done", "degraded", "skipped") for r in results) else 2


def cmd_review(a):
    run = Run.load(a.run_id, _root(a))
    entries = []
    for tid, t in (run.state.get("tasks") or {}).items():
        art = t.get("artifact")
        if art:
            entries.append((tid, run.dir / art))
    if not entries:
        print("no artifacts to review; run dispatch first", file=sys.stderr)
        return 1
    criteria = run.state.get("criteria") or []
    try:
        record = review(run, entries, _factory(a), default_verifiers(), criteria, a.round,
                        min_review_tokens=getattr(a, "min_review_tokens", 120),
                        require_usage=bool(getattr(a, "require_usage", False)),
                        allow_same_judge=bool(getattr(a, "allow_same_judge", False)))
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 9
    print(f"round {record['round']}: {record['verdict']} ({len(record['issues'])} findings)")
    for i in record["issues"]:
        print(f"  [{i['severity']}/{i['type']}] {i['where']}: {i['detail'][:90]}")
    if record.get("escalation_due"):
        print("⚠ escalation due: the same judge failed again — run `enbanc escalate` "
              "before reviewing this artifact with it once more")
    print(run.render())
    return 0 if record["verdict"] == "pass" else 1


def cmd_escalate(a):
    run = Run.load(a.run_id, _root(a))
    chain = json.loads(Path(a.chain).read_text(encoding="utf-8"))
    res = escalate(run, chain)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("escalated") else 3


def cmd_mandate(a):
    run = Run.load(a.run_id, _root(a))
    m = Mandate(run)
    if a.action == "init":
        data = m.init(allow=a.allow, deny=a.deny, acceptance=a.acceptance, cwd=a.cwd,
                      record_paths=getattr(a, "record_paths", None))
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    if a.action == "check":
        changed = None
        if a.changed_file:
            changed = [x.strip() for x in Path(a.changed_file).read_text(encoding="utf-8").splitlines() if x.strip()]
        res = m.check(changed)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 3
    print(m.load() or {"mandate": None})
    return 0


def cmd_route(a):
    run = Run.load(a.run_id, _root(a))
    res = route(run, a.round)
    print(f"routed {res['routed']}/{res['total']}: {res['by_owner']}")
    for u in res["unrouted"]:
        print(f"  unrouted: {u['issue'].get('where')}")
    return 0 if not res["unrouted"] else 2


def cmd_inspect(a):
    root = _root(a)
    try:
        findings = inspect_root(root, a.stall_min, a.thin_tokens)
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    if not findings:
        print("inspect: no findings")
        return 0
    for f in findings:
        print(f"  {f['run']:<28} {f['code']:<13} {f['detail']}")
    print(f"inspect: {len(findings)} finding(s); read-only, nothing was changed")
    return 10


def cmd_doctor(a):
    from .doctor import run_offline

    return run_offline()


def cmd_scoring(a):
    """认一次本地面板的成本形态并记住，或查看当前结论。

    只读 --models 显式给出的清单，不猜宿主配置文件的位置：面板格式不统一，
    猜错会给出「看起来正常但不再区分贵贱」的排序。
    """
    models = None
    if a.models:
        payload = json.loads(Path(a.models).read_text(encoding="utf-8"))
        models = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(models, list):
            print("scoring: --models must hold a list or an object with a 'data' list")
            return 2
    mode, evidence = resolve(models, override=a.mode or None, refresh=a.refresh)
    if not a.quiet:
        print(f"scoring: {mode or 'unset'}")
        for key in ("price_coverage", "credits_coverage", "models", "note", "forced"):
            if key in evidence:
                print(f"  {key}: {evidence[key]}")
        if not a.models and mode:
            print("  use --models <file> to re-detect from a panel listing, --refresh to probe again")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="enbanc", description="long-haul verification for high-value artifacts")
    ap.add_argument("--root", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, **kwargs):
        p = sub.add_parser(name, **kwargs)
        p.set_defaults(fn=fn)
        return p

    p = add("doctor", cmd_doctor, help="离线便携性检查，不验证账户登录或模型权限")
    p.add_argument("--offline", action="store_true", default=True,
                   help="仅离线检查（默认），不读取认证配置或执行账户 CLI")

    p = add("scoring", cmd_scoring,
            help="识别并记住成本口径（price 单价 / credits 倍率），首次运行自动认一次")
    p.add_argument("--models", default="", help="模型清单 JSON（list 或含 data 列表）；不给则只读已记录结论")
    p.add_argument("--mode", choices=["price", "credits"], default="",
                   help="强制指定口径并写回记录")
    p.add_argument("--refresh", action="store_true", help="忽略缓存重新识别")
    p.add_argument("--quiet", action="store_true", help="只写记录，不打印")

    p = add("init", cmd_init)
    p.add_argument("--run-id", required=True)
    p.add_argument("--requirement", default="")
    p.add_argument("--requirement-file")
    p.add_argument("--main-model", default="")

    p = add("render", cmd_render)
    p.add_argument("--run-id", required=True)

    p = add("collect", cmd_collect)
    p.add_argument("--run-id", required=True)

    p = add("stage", cmd_stage)
    p.add_argument("--run-id", required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--force", action="store_true")
    p.add_argument("--reason", default="")
    p.add_argument("--accept-residual", action="store_true", dest="accept_residual",
                   help="allow delivery when the last verdict is conditional_pass")
    p.add_argument("--allow-solo", action="store_true", dest="allow_solo",
                   help="waive the two-task requirement; --reason is mandatory")
    p.add_argument("--force-kind", choices=["user_stop", "degraded_delivery"],
                   default="user_stop", dest="force_kind",
                   help="how a forced close describes itself; degraded_delivery records its factors")
    p.add_argument("--allow-degraded", action="store_true", dest="allow_degraded",
                   help="advance into review with no finished path; --reason is mandatory")

    p = add("sub", cmd_sub,
            help="record a sub-agent the host dispatched itself; --artifact makes it reviewable")
    p.add_argument("--run-id", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--status", required=True,
                   choices=["running", "done", "degraded", "failed", "timeout", "unverified"])
    p.add_argument("--model", default="")
    p.add_argument("--channel", default="native")
    p.add_argument("--artifact", default="", help="path as review reads it, e.g. sub/name/report.md")
    p.add_argument("--note", default="")
    p.add_argument("--timeout", type=float, default=900.0)

    p = add("abandon", cmd_abandon, help="close as abandoned: terminal, not a delivery")
    p.add_argument("--run-id", required=True)
    p.add_argument("--reason", required=True)

    p = add("inspect", cmd_inspect,
            help="read-only sweep of every run: no_state, stalled, zero_sub, thin_review, "
                 "zombie, bogus_waiver, mislabeled_stop, retry_exhausted, no_escalation")
    p.add_argument("--stall-min", type=float, default=DEFAULT_STALL_MIN,
                   help="minutes parked at P0/P1 before a run counts as stalled")
    p.add_argument("--thin-tokens", type=int, default=DEFAULT_THIN_TOKENS,
                   help="completion-token floor below which a verdict is a stamp")

    p = add("queue", cmd_queue)
    p.add_argument("--run-id", required=True)

    for name, fn in (("dispatch", cmd_dispatch), ("review", cmd_review)):
        p = add(name, fn)
        p.add_argument("--run-id", required=True)
        p.add_argument("--provider", choices=["mock", "cli"], default="mock",
                       help="默认 mock 离线；cli 为用户显式命令，未实现 workbuddy 账户适配")
        p.add_argument("--provider-cli", default="")
        p.add_argument("--quality", type=float, default=1.0)

    p = sub.choices["dispatch"]
    p.add_argument("--tasks", required=True)
    p.add_argument("--max-parallel", type=int, default=3)
    p.add_argument("--force", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--retries", type=_retry_count, default=2,
                   help="extra attempts per task on a transient failure, 0-10 (default 2)")
    p.add_argument("--backoff", type=_non_negative_float, default=2.0, dest="backoff_base",
                   help="first retry waits this many seconds, then doubles (default 2)")

    p = sub.choices["review"]
    p.add_argument("--round", type=int)
    p.add_argument("--min-review-tokens", type=int, default=120, dest="min_review_tokens",
                   help="a verdict below this many completion tokens is not a review")
    p.add_argument("--require-usage", action="store_true", dest="require_usage",
                   help="treat a judge that reports no usage as an insufficient review")
    p.add_argument("--allow-same-judge", action="store_true", dest="allow_same_judge",
                   help="override the escalation gate: allow re-review after escalation_due "
                        "without escalating first (recorded as an explicit exception)")

    p = add("escalate", cmd_escalate)
    p.add_argument("--run-id", required=True)
    p.add_argument("--chain", required=True, help="JSON file: [{name: judge-1}, ...]")

    p = add("mandate", cmd_mandate)
    p.add_argument("--run-id", required=True)
    p.add_argument("action", choices=["init", "check", "show"])
    p.add_argument("--allow", action="append")
    p.add_argument("--deny", action="append")
    p.add_argument("--record", action="append", dest="record_paths",
                   help="extra process-record pattern (matched on basename or full path); "
                        "defaults cover state/queue/mandate/progress, *.log, *.jsonl, review-*, route-*")
    p.add_argument("--acceptance", action="append")
    p.add_argument("--cwd")
    p.add_argument("--changed-file")

    p = add("route", cmd_route)
    p.add_argument("--run-id", required=True)
    p.add_argument("--round", type=int)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())

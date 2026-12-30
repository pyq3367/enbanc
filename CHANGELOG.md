# Changelog

## 0.2.8 — 2026-12-31

### Fixed

- **Escalation gate**: after a review round sets `escalation_due`, `review()`
  now refuses to run the next round on the same judge while `judge_index` has
  not moved (`ValueError`, CLI exit 9). Call `escalate()` first, or pass
  `allow_same_judge=True` / `--allow-same-judge` to record an explicit
  exception. Review records now include `judge_index`. (From the 2026-12-21 to
  12-28 usage records: round 2 set the signal, round 3 went back to the same
  judge and passed.)
- **Failure classification**: Chinese timeout wording (超时 / 僵死) is now
  classified as `timeout` instead of falling through to `unknown` /
  `empty_output`.

### Changed

- **Sub-agent naming guidance** (`SKILL.md`): interface-visible, named child
  agents only come from the host's native sub-agent channel; a CLI subprocess
  dispatcher produces no interface cards. On WorkBuddy 5.14.2 a Chinese
  `subagent_type` yields a Chinese card name (measured: `name: 摘要归纳-1`);
  when the native tool no longer accepts a model field, do not pass one.

### Tests

- 2 new smoke tests (escalation gate, Chinese timeout classification).

## 0.2.7 — 2026-12-31

### Changed

- License changed from MIT to **MITNC-1.1** (MIT + No Capture License, SPDX:
  `LicenseRef-MITNC-1.1`). The text is the upstream `the-shop/mitnc` v1.1
  license, with only the copyright line set to `enbanc contributors`. It is a
  source-available license, not OSI-approved open source: commercial use
  remains permitted for non-excluded parties, while AI labs and their
  affiliates that impose asymmetric research restrictions or asymmetric VIP
  gating lose the grant. `LICENSE`, `pyproject.toml`, `README.md`,
  `README.en.md`, `SKILL.md`, `.github/CONTRIBUTING.md` and
  `docs/003-operations.md` are updated accordingly.
- No code or workflow behavior changes in this release.

## 0.2.6 — 2026-12-20

A rule that is written in the guide but never shows up in the run state is a
rule that gets skipped. Review rounds went back to the judge that had just
failed the artifact, runs whose input was a review packet were mechanically
checked as if the packet were the deliverable, a run's own review logs were
reported as out-of-scope changes, and a delivery registered through the host's
own sub-agent never derived as waiting for review. This release gives each of
those a signal on disk.

### Added

- **`escalation_due` on every non-pass review.** When the same judge name
  carries two or more consecutive non-pass rounds and no escalation was
  recorded at or after the previous round, the review record says
  `escalation_due: true`. `render` appends `escalation due (same judge N
  rounds)`, and `review` prints the next command instead of leaving it to
  memory. An `escalate` call buys the new judge one round before the signal
  returns.
- **`no_escalation` in `inspect`.** The read-only inspector alarms when a run
  is still not passing after the same judge failed it for two consecutive
  rounds without an escalation in between. Exit code stays 10 with the rest.
- **`record_paths` in `mandate`.** The run's own bookkeeping — `state.json`,
  `queue.json`, `mandate.json`, `progress.txt`, `*.log`, `*.jsonl`, `review-*`,
  `route-*` — is excused by default when checking changed paths, matched on
  basename or full path. `enbanc mandate init --record <pattern>` adds more.
  Deliverables are still governed by the allow list.
- **Verifiers skip process records and binary outputs.** `is_process_artifact`
  and `is_binary_artifact` in `verifiers.base` keep state/review/route files
  and formats such as PNG or PDF out of text checks; they remain in the review
  payload so the judge can still read them.

### Fixed

- **A delivery registered through `sub` now derives as `review` when it is
  newer than the last review.** The old check only looked at
  `sub/<id>/out.json`, which only `dispatch` writes, so a native sub-agent's
  finished artifact left the run looking idle with unreviewed work on disk.
  Every non-empty task artifact now counts, alongside `out.json`.
- `review` no longer hands run bookkeeping to a verifier because a task's
  `artifact` points at it; a review input or preview image is checked as what
  it is, not as a document.

### Documentation

- `SKILL.md`: model selection now notes that a host's tool schema may not
  accept a model parameter at all (do not pass it; say "inherits the main
  session model"); sub-agent type identifiers default to ASCII unless the
  current host is verified to accept a Chinese name, in which case one batch
  and its receipt stay consistent; verifiers cover deliverables, not process
  records or binaries; a second failing round from the same judge must
  escalate; superseded runs are closed with `abandon`; `no_escalation` added
  to the inspector table.
- `docs/reference/rules.md` (§5, §6, §12), `docs/003-operations.md` and
  `docs/002-verifiers.md` updated to match.

### Tests

- 119 → 123: same-judge second round sets `escalation_due` and inspects as
  `no_escalation` (and clears after `escalate`); process records and binary
  artifacts produce zero mechanical findings; default mandate record patterns
  excuse bookkeeping and still flag a deliverable; a native artifact newer
  than its review derives as `review`.

### Why

Every item above came from a run reviewed after delivery, not from a bug
report: a reviewer asked the same model six and thirteen times in a row; a
packet named `review-input-r2.md` was reported as "missing conclusion" by the
deterministic check; a PNG was read as text and produced a "placeholder"
finding; its own `review-r1.log` was reported as an out-of-scope change. Each
was fixed at the signal rather than in prose, because prose had already said
the right thing.

## 0.2.4 — 2026-11-29

A failed path used to be one word. Five ways of failing looked identical in the
ledger, so the only available response was to try again — which is the wrong
answer three times out of five. This release names the failure, retries only the
kinds that can succeed on a second attempt, and stops a retry from hiding the
reason it was needed.

### Added

- **`enbanc.errors`** — one classifier over the only portable evidence a
  provider gives us, the message text. Retried freely: `rate_limit`, `timeout`,
  `network`. Retried once: `unknown`. Not retried: `auth`, `not_found`,
  `bad_request`, `header_non_ascii`, `empty_output`, `budget`, `unspecified`.
  `backoff_seconds()` is exponential and capped.
- **`--retries N` (default 2) and `--backoff SECONDS` (default 2.0) on
  `enbanc dispatch`.** Each task is retried only on a transient kind. A wrong
  request is not retried, because it fails the same way and the log only grows.
- **`retry_exhausted` in `enbanc inspect`.** A path that was retried and still
  failed now reports the count and the kind, so the next step is "change the
  budget or the credentials" rather than "run it again".
- `out.json` and the task ledger record `error_kind` and `attempts`. A retry
  that succeeded is not filed as a failure: the last attempt decides, while
  `attempts > 1` still shows the path was retried.

### Why `header_non_ascii` gets its own kind

A dispatch whose identifier is not ASCII fails at the transport with a message
that mentions a header, not the caller's argument. It looks like an outage and
invites a retry loop. Naming it points at the real fix — use an ASCII
identifier — which is exactly what one deployment needed after five parallel
paths failed this way in a single run.

### Fixed

- A retry now waits between attempts instead of hammering the endpoint; the
  sleep is injectable so the test suite does not actually sleep.
- **An unfamiliar failure is retried once, not to the limit.** A transient fault
  often arrives in wording we do not recognise, but a permanent one repeats
  verbatim; three identical failures only pad the bill.
- **A silent failure is `unspecified`, not `empty_output`.** The latter now means
  exactly one thing — success with nothing in it — because the two facts lead to
  different next steps.
- **An adapter that raises no longer leaves the task busy forever.** The
  exception becomes a failed reply, so it is classified, retried where sensible,
  and written to `out.json`; previously it escaped and the task stayed `running`
  with no artifact.
- `--backoff` rejects a negative value and `--retries` is bounded to 0–10: a
  negative wait turned into `time.sleep(-1)`, which killed the worker thread
  while the task still read as running.
- `error_kinds` records every failed attempt, so the reason for a retry that
  eventually succeeded is not lost when `error_kind` is cleared.

## 0.2.3 — 2026-11-25

A close that names the wrong cause is worse than no close: it cannot be audited
later. This release separates the two ways a run ends without a pass, refuses to
close while work is still moving, and stops a review from opening with nothing
finished. It also makes paths the host dispatched itself visible to the ledger.

### Added

- **`enbanc sub`** — registers a sub-agent the host dispatched with its own
  tooling: id, status, model, channel, and the artifact that review should read.
  Without it a natively dispatched path is invisible — absent from the counts,
  absent from review, and `inspect` can only report that nobody worked.
- **`enbanc abandon`** — closes a run as `abandoned` with a reason. Terminal,
  not a delivery, and the stage cursor is kept so the run can still be traced.
- **Two inspection codes.** `bogus_waiver` flags a single-handed waiver whose
  reason means the dispatch had not happened yet — the gate being talked past.
  `mislabeled_stop` flags historical runs recorded as a user stop while paths
  had failed or no review existed.
- Derived states `abandoned` and `degraded`, so a degraded delivery does not
  read as a clean one.

### Changed

- **`--force` now has to say which close it is.** `--force-kind user_stop`
  (default) is for a run that was fine until the user spoke: it requires no
  failed path, at least one review, and an artifact, and is refused with exit
  code 9 otherwise, pointing at the other kind. `--force-kind degraded_delivery`
  records `outcome=degraded_delivery` plus `outcome_degrade_factors` — failed
  paths, unverified paths, missing review, missing artifact — each as one line.
- **No forced close while any task is still recorded as running.** Collect
  first; a close written over moving work is a guess wearing a timestamp.
- **Entering `P3` or `P4` with tasks recorded and none finished is refused.**
  Advancing deliberately requires `--allow-degraded --reason`, recorded in
  `degraded_stages`.
- `stage` events now carry `from`, `reason`, `force_kind`, `loose` and `running`,
  so why a run was closed is reconstructable from the log alone.
- `render` prints the degraded factors and the accepted residual count instead
  of leaving the outcome field as the only witness.

### Why

One audit run dispatched five paths, lost two to failure and one to timeout,
never reached a review, and was forced to `P5` anyway. The record said
`stopped_by_user` — so the statistic read "the user changed their mind", not
"the run collapsed". A second family of runs wrote `subagents=0` while five
paths were dispatched natively: nothing in the ledger, nothing to review, and an
inspection that could only say no work had happened.

Tests: 98 → 108, with each new case naming the incident it pins.

## 0.2.2 — 2026-11-15

Cost has a shape, and reading it wrongly fails quietly. This release names the
shape, detects it once, and writes the rule down for the two other things that
were also being assumed: what a sub-agent is called, and how many ways one
model may cover.

### Added

- **`enbanc scoring`** — detects whether a panel publishes a credits
  multiplier or per-token prices, records the answer in `scoring-mode.json`
  under `ENBANC_HOME` (default `~/.enbanc`), and reads that record on later
  runs. `--models <file>` detects from a listing, `--mode` forces a shape,
  `--refresh` re-probes after a panel change. `doctor` prints the recorded
  state as one `scoring:` line and stays offline.
- **`src/enbanc/scoring.py`** — blend (`3:1` prompt:completion, cache reads
  excluded), relative rate against an anchor, coverage-based detection with an
  explicit floor, and a note when neither shape covers the list. A published
  `0` is treated as a price, so free tiers stay free instead of drifting to the
  expensive end.

### Changed

- **Sub-agent names must be readable.** The display name is generated by the
  host as `<type>-<index>`; the task-level name does not reach it. `SKILL.md`
  now asks for role-named custom sub-agents in the user's language, and for an
  explicit "card names are not controllable, use this table" note when the host
  cannot do it — instead of a column of `general-purpose-1/2/3`.
- **Model reuse is classified before it is capped.** Partitioned work (each
  path produces an interchangeable block, nobody reads the others) may put any
  number of paths on one cheap model. Complementary or sequential work
  (produce→review, upstream→downstream, different faces of one artifact) caps
  at three paths per model. The first limit is about cost, the second is about
  independence: several paths on one model agree because they share its bias.
- **Time-of-day tiers are gone.** Cost comes from the panel, not from a clock.

### Why

A ranking that silently loses its cost term keeps producing plausible orderings
while it has stopped discriminating — the failure is invisible in the output and
invisible in the logs. Naming the shape, detecting it once, and recording the
decision turns that into a readable state a person can check.

## 0.2.1 — 2026-11-13

The primary README is now written in Chinese, with English kept as a
switchable translation, and the release gate points the same way.

### Changed

- **`README.md` is Chinese; `README.en.md` is the translation.** GitHub shows
  the primary file, so the repository opens in the language the project is
  written in. The line under the title switches between the two, and the parity
  check reads in that direction as well: every mechanism label in the Chinese
  text must appear in the English one.
- **The contact address is allowed in the translated README.** The privacy
  allow-list named the old file; a translation that cannot carry the public
  contact would have to drop it silently.
- **The quick-start block no longer trips the quantity gate unannounced.** The
  demo closes a single-producer run at `P5`, which the gate added in 0.2.0
  refuses; the command now carries the waiver and the prose says why.

### Why

A repository whose main text is a translation reads like documentation written
for someone else. The gate had to move with it: a parity check that only looks
for English literals inside Chinese text stops meaning anything once the two
swap places.

## 0.2.0 — 2026-11-13

Four gates against the ways a run fakes progress: work that was never split,
a review that cost a few tokens, parallelism nobody derived, and a run
nobody watched.

### Added

- **A quantity gate with a solo waiver.** Entering `P2`–`P5` with fewer than
  two dispatched tasks is refused by default: work that was never divided
  cannot have been seen by anyone else. The waiver is explicit —
  `--allow-solo --reason "<why one worker suffices>"` — recorded in
  `state.solo_waiver` and surfaced in the delivery summary's degradation
  section. `--force` still crosses the gate, but writes
  `force_skip_quantity_gate` as it does, so forcing is countable, never
  silent.
- **A review-usage gate.** A reviewer that spends a handful of tokens to
  answer `pass` has not reviewed anything. When the reviewer reports
  `completion_tokens` below a threshold (default 120) and the verdict is
  `pass` or `conditional_pass`, the verdict is rewritten to
  `insufficient_review` and treated as a failure — it cannot reach `P5`.
  Whether usage is reported at all is the provider's decision, so a missing
  report is not an offence by default; only an explicit `--require-usage`
  turns absence into failure. Without evidence the run marks the review
  unverified rather than asserting laziness.
- **Write-set parallelism.** Tasks may declare the paths they write
  (`writes`). The scheduler groups by conflict: disjoint write sets run in
  parallel; overlapping ones — the same file, or one path inside the
  other's directory — share a group and run serially. Two tasks with no
  declared write set that target the same output file are refused before
  dispatch: serial is not a licence to overwrite.
- **An external inspector.** The main session is not a trustworthy monitor:
  it gets compacted, interrupted, and displaced by the next task. The
  inspector is a separate read-only pass — run once, read once, print,
  exit — and changes no state. It alarms with exit code 10 on `no_state`,
  `stalled`, `zero_sub`, `thin_review`, `zombie` or `bad_state`, and runs
  at three fixed points: after decomposition, before delivery, and once a
  day.

### Why

All four close the same failure shape: a run reporting progress nobody
verified. Work that was never split cannot have been independently seen; a
review that cost a handful of tokens is a stamp, not a check; parallelism
decided by hand collides silently; and a run left unwatched drifts while
the session that owned it moves on. Each gate turns one of these into
something countable on disk instead of something assumed.

## 0.1.4 — 2026-11-10

A sub-agent that inherits the main model is indistinguishable from the main
session afterwards. Say which model you dispatched, and say it when you do.

### Added

- **Every dispatch declares its model, and every dispatch is reported back.**
  A sub-agent without an explicit model usually inherits the main session's
  model — same model, same rate — so afterwards the usage statistics cannot
  tell a genuine fan-out from a single session talking to itself. `P1` now
  requires an explicit model per sub-agent, a stated fallback ("inherits the
  main model") when the host cannot choose one, and an immediate receipt table
  with one row per dispatch: index, sub-agent, model, work title, expected
  output.
- **A receipt that does not match reality counts as a failure**, and is
  reported in the delivery summary.
- **Self-review by the main model is not independent review.** When the
  reviewer shares the main model's family, the run may only claim
  "same-model independent context check" — never cross-model verification.

### Why

A user reading token usage concluded no sub-agents had been dispatched at all.
Nothing was broken in the accounting: the sub-agents were running on the main
model precisely because no model was named, which is exactly what makes them
invisible. The fix is disclosure at dispatch time, not better bookkeeping
afterwards.

## 0.1.3 — 2026-11-08

A pass with open findings is no longer a pass. Three outcomes, three exits.

### Added

- **`conditional_pass` is its own verdict.** A judge that returns `pass` while
  still listing findings used to be recorded as a pass; the delivery gate only
  read the verdict, so runs shipped with known defects and the report said
  "passed". Now `pass` + findings normalises to `conditional_pass`, and
  `stage --set P5` refuses unless the caller passes `--accept-residual`.
  Accepted runs record `outcome=accepted_with_residual` plus the residual
  findings, so "shipped with known defects" is countable after the fact.
- **Derived state treats it as `needs_human`**, not `idle` — fixing or
  accepting is a person's decision, not the orchestrator's.

### Why

Two real runs (`p2-closeout`, `rack-pdu`) passed with one or two open findings
and were reported as delivered. The information was in `review-rN.json` the
whole time; nothing read it at the gate.

### Documentation

- The READMEs were rewritten around what the tool does, where it fits, and how
  it works, instead of why it was started. The "Why I made it" section is gone;
  "What it can do" replaces it, and the author page now describes how the
  implementation was actually assembled.
- `docs/reference/rules.md`, `docs/001-model.md` and `docs/003-operations.md`
  now describe the three verdicts and the `accepted_with_residual` outcome.
  `docs/000-why.md` keeps the original audit but points at the current rules.
- Both READMEs are 178 lines and share the same section order, tables and links.

### Tests

3 new smoke tests pin the outcome: `pass` + finding becomes `conditional_pass`,
delivery is refused without explicit acceptance, and the accepted run records
its residual. 62/62 pass with `python tests/run.py`.

Format: keep it short. What changed, and why it matters to someone using this.

## 0.1.1 — 2026-11-06

Two fixes for state that described itself incorrectly. Both came out of
auditing real runs, not out of reading the code.

### Fixed

- **The delivery record is revocable.** A run that passed early and then came
  back `revise` kept `outcome=completed` forever — the field said delivered, the
  derived state said `needs_human`, and anything reading the field believed the
  run was finished. A non-passing review now clears the record and writes
  `outcome_revoked` with the reason; a re-review that passes while the cursor is
  already at `P5` restores it.
- **A pass with open findings is labelled.** `render` appends `, N open` when
  the final verdict is `pass` but findings remain, and `stage --set P5` prints
  them. Low-severity deferred work is allowed; being quiet about it is not.
  `docs/reference/rules.md` §2 documents both rules.
- **Nothing to review is refused.** A review with an empty or missing artifact
  set used to return `pass` — the judge was answering an empty payload. Three
  audited runs reached delivery with an empty directory that way. `review()` now
  raises before calling a judge, and `set_stage("P5")` refuses delivery when no
  non-empty artifact exists (force still works, with a reason).

## 0.1.0 — 2026-11-05

First public release.

### Workflow

- **Derived state.** Eight states computed from evidence on disk. The stage
  cursor is separate and cannot by itself mark a run delivered.
- **Delivery gate.** `P5` requires a passing verdict, or an explicit forced
  stop with a reason.
- **Report contract.** `ready` is the only path to `done`; text without a report
  is `unverified`.
- **Verifiers.** `document`, `page`, `deck`, `code`. Mechanical findings outrank
  a judge's opinion.
- **Escalation chain.** Each judge gets one shot; exhaustion produces
  `needs_human` rather than a lowered bar.
- **Idempotent dispatch.** Re-dispatching the same round is a no-op.
- **Mandate.** Scope is checked mechanically, with `unavailable` reported
  instead of guessed when there is no ground truth.
- **Routing.** Findings go back to the task that owns them; unmatched findings
  are surfaced, not guessed.

### Packaging

- Self-contained WorkBuddy skill using host models and relative resources; no
  author gateway, model matrix or credentials are required.
- Optional offline environment checks, and a minimal skill ZIP export containing
  the public instructions, safety rules and MIT license.
- Positive public-file list, index and history checks, and mandatory checks
  before push; sync state and logs stay local.
- CLI environment inheritance limited to system essentials plus explicit
  settings.
- General safety rules, privacy limits, and contribution and contact
  information.

### Repository

- Issue and pull-request templates, and a private security reporting path.
- CI on Python 3.10, 3.12 and 3.13: run the tests, install the package, smoke
  the console script.
- The publish gate now admits `.github/` Markdown and workflow files. They go
  through the same privacy scan as every other file; the allow-list was widened,
  not bypassed.

### Known gaps

- no cost tracking; that belongs in the provider adapter
- no render step for visual artifacts; structural checks only
- one process, no distributed workers
- account-based cloud calls and desktop skill import are untested here; offline
  tests are not evidence of model entitlement

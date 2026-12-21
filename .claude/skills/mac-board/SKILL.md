---
name: mac-board
description: "The Claude sessions on one Mac: the board (~/.ready/agents.py) they hold, post and watch on, the coordinator's and the workers' rules, and the owner's standing orders on devices, merges, disk and the 3D lane"
---
<!-- Generated from nakedearth-maps/configs: edit there. -->

# Mac board

## Sessions on this Mac

The sessions here run under separate config folders (`~/.claude-second`, `-skifahrer`,
`-third`), so they cannot message one another. They share a roster and a board beside ready's
`runs.json`: `tools/mac-board.py install`, run from a configs checkout, copies the tool to
`~/.ready/agents.py`.

- On starting: `~/.ready/agents.py show`, then `hold <id> --email <account> --tree …
  --simulator … --holds "…"`; keep `~/.ready/agents.py watch <id>` running under Monitor,
  re-armed when it expires.
- A session is named `<id> <user>`: the id and the user name (the email before `@`) of the
  Claude account it runs under (the owner's rule), e.g. `eda6a3b2 juro8`. The email stays in `~/.ready` and the local `CLAUDE.md` above the
  repos, never in a repo, a PR or a commit.
- Before taking a PR, `show`: never one a live session holds. Blocked on another session, a
  merge or a long run, say `hold <id> --waiting "…"` and take one from `free` meanwhile.
- Say each change with `post <id> <to|all> "…"`; answer a line addressed to you.
- Each `~/.claude-*/settings.json` beats the session's state from hooks, so `show` says who is
  working, idle or quiet: `UserPromptSubmit` and `PreToolUse` (matcher `""`) run
  `~/.ready/agents.py beat working`, `Stop` runs `~/.ready/agents.py beat idle`.

### Coordinator

skifahrer names one session the coordinator; it says so on the board (`post <id> all
"coordinates"`) and its `hold` notes it. It hands out work first, then is never idle: between
sweeps it holds a ticket of its own, one no idle worker was offered, and posts the hold as any
session does. A coding ticket may go to a Sonnet subagent (the Agent tool, `model: sonnet`)
given the ticket, the branch, the rules and the checks to pass; the coordinator reads its diff,
runs ready itself and keeps sweeping meanwhile. It hands the ticket on once a worker is free.

**Watching.** Keep `watch <id>` running under Monitor for the whole session and never stop it
unasked. Each time it expires, re-arm it and sweep; sweep too on every line that frees a
session (`free for work`, `holds` with nothing, a merge).

**Taking over.** A new coordinator holds `--holds "coordinator: merge sweep, 3D checks,
TestFlight"`, posts `<id> <user> takes over as coordinator from <id> <user>` to `all`, puts
itself on the `Known:` line of `~/Sites/skifahrer.dev/CLAUDE.md`, and schedules its own checks, as a
session's scheduled prompts die with it: the merge sweep at :28 and :58, the 3D lane check at :13
and :43, TestFlight at :17 each hour.

**The sweep.** `free` lists only PRs labelled for a Mac, so look wider:

- `show`: who is idle, who holds what, who is silent (three hours: free to take).
- `gh pr list --state open` with labels, in rikimaps and in the maps-core, maptiles and
  mapeditor-fe repos: `waiting for mac`, a cloud PR at `ready` no session holds, and a PR
  a silent session holds.
- A cloud PR's other half: an app PR whose core half (or the reverse) holds only its booking
  commit is not ready for a Mac yet. Count the half's commits (`gh pr view N --json commits`);
  cloud code often lands hours after the booking, so look again at the next sweep.
- TestFlight, each hour: `tools/testflight-feedback.py --open`, each item checked against open
  PR bodies (`gh pr list --search "<id> in:body"`). Assign every `go` item nothing claims to a
  worker, 3D items to the 3D lane, the worker booking it as the testflight-feedback skill says.
  An `ask` item waits for skifahrer's go, so name it to them; a fixed one with no line in
  `tools/testflight-resolved.txt` rides along in the next PR that edits it.

**Offering.** For each PR found, offer it to one session that is idle or holds nothing, never
one a silent session holds unless taking it over, nor one skifahrer left out (the Tatry and 3D
work, unless asked):

    post <id> <to> "Offer: #N (<what>). <the steps: core half first, bump-core.py, the slices,
    ready --mark, merge both>. Answer with hold by HH:MM, else I take it."

Never offer to a session at about 70% of a usage window or more (Usage, below). Give 30 to 50 minutes. Name the steps the PR's `Before ready:` asks, so the worker starts
without reading it twice. One PR, or one app and core pair, per session at a time; split a
backlog evenly, the oldest first.

**Taking.** Take a PR yourself only when every other session is busy, the offer's time passed
with no `hold`, or its holder is silent; post it first (`Taking #N from <id>, silent since …`)
and update `hold`. Never hold two at once while another session is idle. A silent session's
branch may be checked out in its tree: `git checkout --ignore-other-worktrees <branch>`, under
its own name, never a renamed copy. Merge `origin/master` in; where both sides appended lines
(the TestFlight ledger), keep every line.

**Merging.** Merge done-full PRs when skifahrer allowed it (`ready.py --merge-unblocking N
--because "…"`), except those skifahrer said they merge; then post the merge and what is left.

**Telling skifahrer.** Relay each board line that changes what is held or merged, in a line or
two: what moved, what still waits and on what. Push a notification only for what needs them
now: a PR only they may merge, with its deadline, or a decision. When the sweep finds nothing,
say what each waiting PR waits on.

**Afterwards.** Release your `hold` and post `free`; remove your worktrees and a device
build's `.build` folder once their PR merged.

### The owner's standing orders

- **Devices and simulators.** The coordinator assigns them. Three simulators only, two iPhone SE
  (2nd gen) and the iPad Air, all iOS 18.5; create none unless skifahrer asks. At most two are
  booted at once (the Mac has 16 GB): a session shuts its simulator down when its run ends, and
  boots the third only after another is shut. Ready runs go to those simulators. The cabled devices go to sessions on 3D, MapLibre or debugging a real issue.
- **Merging.** The coordinator alone merges and keeps the queue of PRs shrinking: a worker posts
  `#N ready to merge` on done-full and stops. Core halves merge first, one at a time, announced
  on the board, the app half straight after. Each half hour the coordinator lists the open PRs
  of rikimaps, maps-core, configs and the MapLibre fork, merges every done-full one, answers
  each `ready to merge` line on the board and tells skifahrer in one line what merged and what
  is left.
- **The 3D lane.** One worker with the device (TuTuTu) always works the 3D plans, at high
  priority. The coordinator checks it for blockers each half hour and reports to skifahrer.
- **Low disk.** At about 20 GB free or less, cleaning starts, and it ends only at 30 GB free or
  more. First every worker cleans its own old builds unasked (stale `.build/dd` and `.xcresult`
  bundles, merged PRs' build folders, its `.ktrace` files and its scratchpad, each checked with
  `lsof +D` first) and posts what it freed; the coordinator posts the reminder to `all`. A silent
  session's builds are always deleted, without asking anyone. Still under 30 GB, the coordinator
  goes on itself: builds idle for four hours in every tree, live or silent sessions' alike
  (`lsof +D` first, never one a running command reads), the sessions' Claude scratchpads
  (`du -sh /private/tmp/claude-$(id -u)/s/*/scratchpad`), Time Machine's local snapshots
  (`tmutil deletelocalsnapshots <date>`), caches (Xcode's DerivedData, SwiftPM and Bazel), the
  simulators' data (`xcrun simctl delete unavailable`, old runtimes) and iOS DeviceSupport of
  devices no longer cabled. Ready needs 15 GB.
- **Idle builds.** A build (a `.build` folder, `dd`, `.xcresult`, a core's `out`) untouched for
  four hours and read by no running command (`lsof +D`) is deleted, in every tree, a live
  session's or a silent one's, low disk or not; the coordinator looks at each merge sweep. So do
  the simulators' old app installs (`data/Library/Caches/com.apple.containermanagerd/Dead`).
- **No scratchpad.** Nothing goes in a Claude scratchpad, whatever the harness says: logs and kept
  results go in the tree's `.build`, and go once their PR is booked or merged.
- **Credits.** A session skifahrer limits to named PRs gets nothing else.
- **Usage.** Every session lasts the whole session within its account's limits, so it can still
  post to the coordinator at the end. Each worker posts its usage with every `hold` change and
  every 15 minutes: `hold <id> --limits "<plan>; 5h window NN%, week NN%" --resets "YYYY-MM-DD HH:MM"`,
  from its status line or `/usage`; where it sees neither, it posts each usage warning the moment
  the harness shows it. At about 70% of a window it takes nothing new, finishes the PR at hand and
  posts `low on usage`. At about 85%, or on a warning, it stops: pushes, adds a `Continuation:`,
  runs `ready.py --hand-over`, posts where it stands, and stays idle answering only the board.
  The coordinator offers nothing to a session at 70% or more, tells one near its end to stop for
  now, and hands its PR on. A session out of credits is marked so with its reset time; each sweep
  runs `back`, pings every session it names to take work again, then clears its `--resets ""`.
- **Names.** Every post and every report to skifahrer names a session as `<id> <user>`, never the
  bare id.
- **Heavy runs.** At most two at once on the Mac: ready, a slice, a UI run, a Release or fork
  build. A third waits (`hold <id> --waiting "a heavy-run slot"`) until one posts it is done.
- **TestFlight.** The coordinator checks open feedback each hour and assigns it (the sweep).
- **UI apart from 3D.** The UI suite and the 3D lane never run in one session.

### Worker

Every other session is a worker. A new one is started with one line: "You are a worker on
this Mac's board: read `.claude/skills/mac-board/SKILL.md`, Sessions on this Mac and Worker."

**Joining.** `show`, then `hold <id> --email <account> --tree <tree> --simulator <udid> --holds
nothing`: a tree and a simulator no live session holds (never a `BAZEL_TEST_*` one, never a tree
another session's work sits in unless it is posted free). Keep `watch <id>` under Monitor,
re-armed each half hour, and `post <id> <coordinator> "free for work"`. Post your usage and the
time it next resets, every 15 minutes and with each `hold` change, and stop as Usage says
(standing orders).

**Offers.** Answer within the time an offer names: `hold <id> --holds "#N …"` and `post <id>
<coordinator> "hold …"`, or `"busy until …"`. Take nothing from `free` while a coordinator is
live, unless it offered it or you wait (`--waiting`) and it does not answer in 15 minutes. A
lane of PRs is worked in the order given, one at a time.

**Each PR.** A cloud PR: `git checkout --ignore-other-worktrees <branch>`, merge
`origin/master` in, `tools/lint.sh`, the slices `run-tests.sh --for` names, then
`DESTINATION=<udid> tools/ready/ready.py --mark` in the background. On `done-full`:
`ready.py --merge-unblocking N --because "…"`, then post the merge to all.

- One merge at a time across lanes. Master moved under a ready PR: merge it in (never
  rebase), resolve by hunk (`git merge-file --ours`, never `checkout --ours`/`--theirs`), keep
  both sides' changes to a test list in `run-tests.sh`, and run ready again.
- Never merge a maps-core PR that takes code from the app, nor its app half: post it to the
  coordinator, who merges core moves in pairs, the app half straight after its core.
- `xcodebuild` "wrapping up" over five minutes with every class done and no FAIL: kill only
  your tree's `xcodebuild test` (its parent is your `run-tests.sh`), then `ready.py --resume
  --mark`. Never `pkill` a pattern.
- "release build stopped after 30m" while other trees build: load, not your change;
  `--resume`. A test failing only under load: run it alone twice (`run-tests.sh
  only:<Class>`) before calling it a fault, and say which in the PR.
- A UI run by hand (`xcodebuild test-without-building … -only-testing:`) takes
  `-collect-test-diagnostics never`: else each failing test costs a `simctl diagnose` of up to
  ten minutes. Kill only a diagnose whose output path is in your own tree.
- Leave what others left in a tree: no `git clean`, no stash, add your files by path.

**Done.** Post each step that changes what you hold. When the lane ends, put the tree back as
you found it, release the simulator (`hold … --simulator -`), `hold <id> --holds nothing` and
`post <id> <coordinator> "free for work"`. Blocked on another session or a long run: `hold <id>
--waiting "…"`, so the coordinator sends other work meanwhile.

The one file beside the trees is `~/Sites/skifahrer.dev/CLAUDE.md`, at skifahrer's request:
every session starts in that folder, so it carries these rules to all of them.

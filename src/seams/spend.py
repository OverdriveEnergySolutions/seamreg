"""The run record and real spend for a paid seamreg run.

`seams run start` opens a run with its preset, settings and estimate. Three plugin hooks then watch it:

- Before each seamreg agent starts (PreToolUse on the Agent tool), the hook refuses the start unless
  the Agent call names the model and the effort the run's settings give its step. The refusal names
  both, so the session can start the agent again with them. An allowed start is recorded as a start
  file in the run's folder.
- When the agent starts (SubagentStart), it joins the run that is open in its session, and stays in that
  run. The hook writes the agent's running file in the run's folder, uses up one allowed start of its
  step if one waits there, and links the agent's id to the run in this user's state folder. A resumed
  agent starts again with the same id: its link stays, and it counts as running in its own run again.
  With no open run, the agent gets no link.
- When the agent ends (SubagentStop), the hook finds its run by the link alone, never by the session's
  folder, the session id, or the last run. Its transcript gives what it really cost, with each message
  counted once, and the model and effort it ran at. /clear splits the transcript between two session
  folders, so the files of the same name beside it count too. An end whose cost cannot be read keeps
  what an earlier end of the agent counted, and the agent still shows as a cost not known.

`seams run finish` waits while an allowed start or a running file is left. `seams run stop` closes the
run at once: an agent still running is recorded in it when it ends. A new run never waits.

Spend is recorded and reported against the estimate, never capped: some repos need more than any
estimate, and a cap would stop a run half done.

A target repo can commit its own .seams-scan, run record included. So `seams run start` also writes
the run's id, preset and settings to a marker outside the repo, in this user's state folder. The hooks
act only on the run that marker names, check starts against the marker's own copy of the settings, and
stop checking once `finish` or `stop` closes the marker. A planted or edited record sets no model, no
effort and no text in a refusal.

Everything lives under .seams-scan/runs/. Each record is its own file, written to a temporary
name and renamed, so agents that finish together cannot overwrite each other. Only the parent
session's agents count: the first allowed start, or the first agent's start, binds the run to that session.

The plugin's hooks run this file by its path, `python3 -I <plugin>/src/seams/spend.py <event>`: a hook
starts inside the target repo, and isolated mode keeps that repo's files off the import path. The hooks
never fail a session: an error lets the call through. One case differs. When the run record stays
locked, a start is refused.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the plugin's own src, nothing else

from seams import OUT_DIR, check, presets

RUNS = "runs"
HEADER = "runs.json"
# The only run ids and agent ids that name a folder or a file. A record in the target repo is not
# trusted: an id like "../x" or "/x" would send the hooks' writes outside the record folder.
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
AGENT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
STEP_OF = {agent: step for step, agent in presets.AGENT.items()}


class OpenRun(Exception):
    def __init__(self, state):
        super().__init__("a run is still open")
        self.state = state


def _now():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def _write(path, data):
    """Write JSON to a temporary name, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


try:
    import fcntl  # POSIX: the OS drops the lock when its holder dies, so no lock is ever broken by age
except ImportError:  # Windows
    fcntl = None


@contextlib.contextmanager
def _locked(folder, wait=8.0, stale=60.0):
    """One hook at a time per run. Agents started in one message get their hooks run side by side,
    and only the first may bind the run to its session. Raises TimeoutError after `wait` seconds."""
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / ".lock"
    deadline = time.monotonic() + wait
    if fcntl is not None:
        fd = os.open(lock, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        raise TimeoutError("the run record stayed locked")
                    time.sleep(0.02)
            yield
        finally:
            os.close(fd)  # closing releases the lock
        return
    # Without flock: a lock file holding its owner's token. A lock older than `stale` belongs to a hook
    # that died. It is moved aside under a unique name first, so two waiters cannot both break it.
    token = f"{os.getpid()}-{uuid.uuid4().hex}"
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, token.encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale:
                    aside = lock.with_name(f".lock.stale-{uuid.uuid4().hex}")
                    os.replace(lock, aside)
                    aside.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise TimeoutError("the run record stayed locked")
            time.sleep(0.02)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            if lock.read_text() == token:
                lock.unlink()


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- what a transcript cost --------------------------------------------------

_PARTS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")


def _parts(u):
    """Token counts in the price table's order. A cache write is 5-minute unless the usage
    splits out 1-hour writes, which cost more."""
    def n(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0  # a malformed count is unknown, so it adds nothing
    written = n(u.get("cache_creation_input_tokens"))
    split = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    hour = n(split.get("ephemeral_1h_input_tokens"))
    return (n(u.get("input_tokens")), n(u.get("output_tokens")), max(written - hour, 0), hour,
            n(u.get("cache_read_input_tokens")))


def transcript_cost(paths):
    """Dollars, models and efforts of one agent's transcript, which /clear can split into several files. A
    response written as several lines repeats one usage under one message id, so each id counts once (its
    last line wins), in one file or across files."""
    usage, model_of, efforts = {}, {}, set()
    lines = []
    for path in [paths] if isinstance(paths, (str, Path)) else paths:
        try:
            lines += Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
    if not lines:
        return {"dollars": None, "messages": 0, "models": [], "efforts": [], "unpriced": [], "tokens": {}}
    for line in lines:
        if '"usage"' not in line:  # most lines are tool results and prompts: skip them unparsed
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        if not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
            continue
        if not any(_parts(m["usage"])):  # Claude Code's own notices (model "<synthetic>") cost nothing
            continue
        key = m.get("id") or d.get("requestId") or f"line{len(usage)}"
        usage[key] = m["usage"]
        model_of[key] = m.get("model") or "unknown"
        if isinstance(d.get("effort"), str) and d["effort"]:
            efforts.add(d["effort"])
    parts = {k: _parts(u) for k, u in usage.items()}
    tokens = {f: sum(p[i] for p in parts.values()) for i, f in enumerate(_PARTS)}
    unpriced = sorted({model_of[k] for k in usage if model_of[k] not in presets.PRICES})
    dollars = None
    if usage and not unpriced:
        dollars = sum(sum(n * price for n, price in zip(parts[k], presets.PRICES[model_of[k]])) / 1e6
                      for k in usage)
    return {"dollars": dollars, "messages": len(usage), "models": sorted(set(model_of.values())),
            "efforts": sorted(efforts), "unpriced": unpriced, "tokens": tokens}


# --- the record ----------------------------------------------------------

def _dir(out):
    return Path(out) / RUNS


def _header(out, repair=True):
    """The header, or a fresh one. A damaged header is set aside, with a warning. A hook passes
    repair=False: it only reads, so it never moves a file in the user's repo."""
    path = _dir(out) / HEADER
    if not path.exists():
        return {"runs": []}
    data = _read(path)
    if isinstance(data, dict) and isinstance(data.get("runs"), list):
        return data
    if not repair:
        return {"runs": []}
    aside = path.with_name(f"{HEADER}.damaged-{datetime.datetime.now():%Y%m%d%H%M%S}")
    os.replace(path, aside)
    print(f"seams: the run record was damaged; set aside as {aside.name}", file=sys.stderr)
    return {"runs": []}


def _last(head):
    """The last run, when `start` wrote it. Any other record is ignored."""
    runs = head["runs"]
    run = runs[-1] if runs else None
    return run if isinstance(run, dict) and RUN_ID.fullmatch(str(run.get("id"))) else None


def _open_of(head):
    run = _last(head)
    return run if run and run.get("status") == "open" else None


def open_run(out, repair=True):
    return _open_of(_header(out, repair))


def last_run(out):
    """The last run, open or closed."""
    return _last(_header(out))


def last_finished(out, repair=True):
    for run in reversed(_header(out, repair)["runs"]):
        if run.get("status") in ("finished", "stopped"):
            return run
    return None


def _state():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "seamreg"


def _key(*parts):
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def _marker(out):
    """This user's marker for the record at `out`, outside any repo: the id of the run `start` opened."""
    return _state() / "runs" / f"{_key(str(Path(out).resolve()))}.json"


def _link(agent_id):
    """This user's link from one agent to the run it started in, outside any repo. It names the agent by its
    id alone: after /clear, the agent's end comes with a new session id."""
    return _state() / "agents" / f"{_key(str(agent_id))}.json"


def _trusted(out, run, open_only=True):
    """The run as this user's own `seams run start` opened it here, with the preset and settings taken
    from the marker, not from the record in the repo. None when the marker does not name this run, or
    (with open_only) when the run was closed."""
    if run is None:
        return None
    mark = _read(_marker(out))
    if not isinstance(mark, dict) or mark.get("run") != run.get("id"):
        return None
    if open_only and mark.get("status") != "open":
        return None
    return {**run, "preset": mark.get("preset"), "settings": mark.get("settings") or {}}


def start(out, settings, estimate, per_packet):
    """Open a run. Refuses while another is open, carrying that run's state."""
    head = _header(out)
    if _open_of(head):
        raise OpenRun(state(out))
    run = {"id": datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6],
           "status": "open", "started": _now(), "preset": settings["preset"],
           "fingerprint": settings["fingerprint"], "settings": presets.plain(settings),
           "sources": {s: {k: v["source"] for k, v in f.items()} for s, f in settings["steps"].items()},
           "estimate": estimate, "per_packet": per_packet}
    head["runs"].append(run)
    # The marker goes first. A failed marker write then leaves no open run that the hooks would not enforce.
    marker = _marker(out)
    _write(marker, {"run": run["id"], "record": str(Path(out).resolve()), "started": run["started"],
                    "status": "open", "preset": run["preset"], "settings": run["settings"],
                    "per_packet": per_packet})
    try:
        _write(_dir(out) / HEADER, head)
    except BaseException:
        with contextlib.suppress(OSError):
            marker.unlink()
        raise
    return run


def _update_open(out, **fields):
    head = _header(out)
    run = _open_of(head)
    if run is None:
        raise ValueError("no run is open. Start one with `seams run start`.")
    run.update(fields)
    _write(_dir(out) / HEADER, head)
    return run


def finish(out, status="finished"):
    """Close the run. A finish waits for every agent, and for each start the hook allowed but whose agent
    has not begun yet. A stop closes with agents still running, and each one's real cost is still recorded
    in this run when it ends. An agent that begins after the stop joins no closed run, so a stop drops the
    allowed starts that have not begun."""
    run = open_run(out)
    if run is None:
        raise ValueError("no run is open. Start one with `seams run start`.")
    st = state(out, run)
    running = _running(out, run)
    if running and status == "finished":
        raise ValueError(f"{running} agent(s) of run {run['id']} are still running or about to start. Wait for "
                         "them to end, or close the run now with `seams run stop`: an agent that still runs is "
                         "then recorded in this run when it ends.")
    closed = _update_open(out, status=status, ended=_now(), actual=st["recorded"],
                          running=len(_files(out, run, "running")))
    mark = _read(_marker(out))
    if isinstance(mark, dict) and mark.get("run") == run["id"]:
        _write(_marker(out), {**mark, "status": status})
    for path in (_dir(out) / run["id"]).glob("start-*.json"):
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
    return state(out, closed)


def _files(out, run, prefix):
    folder = _dir(out) / run["id"]
    return [d for d in (_read(p) for p in sorted(folder.glob(f"{prefix}-*.json"))) if isinstance(d, dict)]


def _running(out, run):
    """Starts the hook allowed whose agent has not begun, and agents that began and have not ended."""
    return len(_files(out, run, "start")) + len(_files(out, run, "running"))


def state(out, run=None):
    """Recorded spend against the estimate, agents still running, each agent, and model and effort
    differences."""
    run = run or open_run(out)
    if run is None:
        return {"run": None}
    agents = _files(out, run, "agent")
    running = _running(out, run)
    recorded = sum(a["counted"] for a in agents)
    diffs = []
    for a in agents:
        want = run["settings"].get(a["step"], {})
        effort, model = want.get("effort"), presets.MODEL_IDS.get(want.get("model"))
        if effort and a["efforts"] and a["efforts"] != [effort]:
            diffs.append({"agent_id": a["agent_id"], "step": a["step"], "setting": "effort",
                          "expected": effort, "ran": a["efforts"]})
        if model and a["models"] and a["models"] != [model]:
            diffs.append({"agent_id": a["agent_id"], "step": a["step"], "setting": "model",
                          "expected": model, "ran": a["models"]})
    session = _read(_dir(out) / run["id"] / "session.json") or {}
    return {"run": run["id"], "preset": run["preset"], "status": run["status"], "session": session.get("id"),
            "estimate": run["estimate"], "recorded": round(recorded, 4), "running": running,
            "over_estimate": run["estimate"] is not None and recorded > run["estimate"],
            "agents": agents, "unknown": [a["agent_id"] for a in agents if a["dollars"] is None],
            "differences": diffs}


# --- the hooks -----------------------------------------------------------

def _step(agent_type):
    """seam-reviewer, or seams:seam-reviewer as a plugin names it, to its step."""
    return STEP_OF.get(str(agent_type or "").rsplit(":", 1)[-1])


def _out_for(payload):
    """The run record's folder: the nearest folder at or above the session's working folder that
    holds a run record or seams.json. A first review has a run record before it has seams.json."""
    start_dir = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    for d in (start_dir, *start_dir.parents):
        if (d / OUT_DIR / RUNS / HEADER).is_file() or (d / check.REGISTRY).is_file():
            return d / OUT_DIR
    return None


def _guarded(out):
    """True when no level of the record is a symlink. A hook checks this before it reads, renames or
    writes anything of the run record."""
    return not any(p.is_symlink() for p in (Path(out), _dir(out), _dir(out) / HEADER))


def _hook_folder(out, run):
    """The run's folder, for the hooks to write in, or None. A target repo can commit its own
    .seams-scan, so a symlink at any level of the record (or out of the repo) is refused: the
    hooks then write nothing."""
    folder = _dir(out) / run["id"]
    for level in (Path(out), _dir(out), folder):
        if level.is_symlink():
            return None
    real = Path(out).resolve()
    if folder.exists() and folder.resolve().parent != real / RUNS:
        return None
    return folder


def _bound(folder, session_id):
    """Bind the run to the session of its first allowed start. Called under the run's lock."""
    _write(folder / "session.json", {"id": session_id, "bound": _now()})


def _deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def on_pre_tool_use(payload):
    """Refuse a seamreg agent that does not name its step's model and effort. None means allow."""
    if payload.get("tool_name") not in ("Agent", "Task"):
        return None
    tool_input = payload.get("tool_input") or {}
    step = _step(tool_input.get("subagent_type"))
    if not step:
        return None
    out = _out_for(payload)
    run = _trusted(out, open_run(out, repair=False)) if out and _guarded(out) else None
    folder = _hook_folder(out, run) if run else None
    if folder is None:
        return None
    session = (_read(folder / "session.json") or {}).get("id")
    if session is not None and session != payload.get("session_id"):
        return None
    wrong = mismatch(run, step, tool_input)
    if wrong:
        return _deny(wrong)
    try:
        with _locked(folder):
            bound = (_read(folder / "session.json") or {}).get("id")
            if bound is None:
                _bound(folder, payload.get("session_id"))
            elif bound != payload.get("session_id"):
                return None  # another start bound the run to a different session while this one waited
            _write(folder / f"start-{uuid.uuid4().hex}.json", {"step": step, "at": _now()})
    except TimeoutError:
        return _deny("seams: the run record is busy, so this start cannot be recorded. "
                     "Wait a moment and start the agent again.")
    return None


def _model_names(alias):
    return {alias, presets.MODEL_IDS.get(alias)} - {None}


def mismatch(run, step, tool_input, env=None):
    """Why this Agent call does not run at its step's settings, or None when it does. The model may be
    named by its alias or its full id. CLAUDE_CODE_EFFORT_LEVEL would override the call's effort."""
    env = os.environ if env is None else env
    want = (run.get("settings") or {}).get(step) or {}
    model, effort = want.get("model"), want.get("effort")
    # Only known values reach the refusal text, so the record cannot put words in it.
    if model not in check.MODELS or effort not in check.EFFORTS or run.get("preset") not in check.PRESETS:
        return None
    got_model, got_effort = tool_input.get("model"), tool_input.get("effort")
    wrong = []
    if model and str(got_model or "") not in _model_names(model):
        wrong.append(f"model {got_model!r}" if got_model else "no model")
    if effort and str(got_effort or "") != effort:
        wrong.append(f"effort {got_effort!r}" if got_effort else "no effort")
    override = env.get("CLAUDE_CODE_EFFORT_LEVEL")
    if not wrong and effort and override and override != effort:
        return (f"seams: CLAUDE_CODE_EFFORT_LEVEL={override} overrides the effort on every agent, and this "
                f"run's {presets.STEP_TEXT[step]} needs effort {effort!r}. Tell the user. The run cannot keep its "
                "preset until Claude Code is restarted without that variable.")
    if not wrong:
        return None
    return (f"seams: this {presets.STEP_TEXT[step]} agent must start with model {model!r} and effort {effort!r}, "
            f"the {run['preset']} preset's settings for this step, but the call gave {' and '.join(wrong)}. "
            "Start it again with both set on the Agent call.")


def _agent(payload):
    """The step, agent id and session of a seamreg agent's start or end event, or None. An id that is not a
    plain name is replaced by its hash, the same at the start and the end, so it never names a path."""
    step, aid, session = _step(payload.get("agent_type")), str(payload.get("agent_id") or ""), payload.get("session_id")
    if not (step and aid and isinstance(session, str) and session):
        return None
    return step, aid if AGENT_ID.fullmatch(aid) else _key(aid), session


def _linked(link):
    """The run folder that an agent's link names, or None. The link is this user's own, outside any repo,
    but the folder it names is in a repo, so it gets the same checks as any folder a hook writes in."""
    if not (isinstance(link, dict) and RUN_ID.fullmatch(str(link.get("run"))) and link.get("step") in STEP_OF.values()
            and isinstance(link.get("record"), str) and link["record"]):
        return None
    out = Path(link["record"])
    if not _guarded(out):
        return None
    folder = _hook_folder(out, {"id": link["run"]})
    return folder if folder is not None and folder.is_dir() else None


def on_subagent_start(payload):
    """Tie a starting seamreg agent to its run: the run open in its session when it starts. An agent with a
    link was resumed, and counts as running again in its own run, open or closed. Any other agent joins the
    run the user's marker names, if that run is open and bound to this session. A run with no session yet,
    because the start check of its first agent failed, is bound here. A start that the check allowed for
    this step is then used up. With no open run, the agent gets no link, and its end is not recorded."""
    agent = _agent(payload)
    if agent is None:
        return None
    step, aid, session = agent
    link = _read(_link(aid))
    if link is not None:
        folder = _linked(link)
        if folder is not None:
            _write(folder / f"running-{aid}.json", {"step": link["step"], "at": _now()})
        return None
    out = _out_for(payload)
    run = _trusted(out, open_run(out, repair=False)) if out and _guarded(out) else None
    folder = _hook_folder(out, run) if run else None
    if folder is None:
        return None
    try:
        with _locked(folder):
            bound = (_read(folder / "session.json") or {}).get("id")
            if bound is None:
                _bound(folder, session)
            elif bound != session:
                return None
    except TimeoutError:
        return None
    per = (_read(_marker(out)) or {}).get("per_packet")
    try:
        per = float((per if isinstance(per, dict) else {}).get(step) or 0)
    except (TypeError, ValueError):
        per = 0.0
    _write(_link(aid), {"record": str(Path(out).resolve()), "run": run["id"], "step": step, "per_packet": per,
                        "linked": _now()})
    _write(folder / f"running-{aid}.json", {"step": step, "at": _now()})
    for path in sorted(folder.glob("start-*.json")):  # after the running file, so the count never dips
        if (_read(path) or {}).get("step") == step:
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            break
    return None


def _transcripts(path, aid):
    """Every transcript file of this agent. After /clear the agent writes on in a file of the same name in
    the new session's folder, beside the old one: <project>/<session>/subagents/agent-<id>.jsonl."""
    if not path:
        return []
    path = Path(path)
    found = {path}
    if path.parent.name == "subagents" and path.name == f"agent-{aid}.jsonl":
        found.update(path.parent.parent.parent.glob(f"*/subagents/agent-{aid}.jsonl"))
    return sorted(found)


def on_subagent_stop(payload):
    """Record an ended seamreg agent in the run its link names, and end its running file there."""
    agent = _agent(payload)
    if agent is None:
        return None
    _, aid, _ = agent
    link = _read(_link(aid))
    folder = _linked(link)
    if folder is None:
        return None
    _record(folder, link, aid, payload, transcript_cost(_transcripts(payload.get("agent_transcript_path"), aid)))
    with contextlib.suppress(FileNotFoundError):
        (folder / f"running-{aid}.json").unlink()
    return None


def _record(folder, link, aid, payload, cost):
    step = link["step"]
    try:
        per = float(link.get("per_packet") or 0)
    except (TypeError, ValueError):
        per = 0.0
    counted = cost["dollars"]
    if counted is None:
        # An end with no known cost keeps what an earlier end of this agent counted, and stays marked unknown.
        prior = _read(folder / f"agent-{aid}.json")
        earlier = prior.get("counted") if isinstance(prior, dict) else None
        counted = earlier if isinstance(earlier, (int, float)) and not isinstance(earlier, bool) else per
    _write(folder / f"agent-{aid}.json", {
        "agent_id": aid, "step": step, "agent_type": payload.get("agent_type"), "at": _now(),
        "dollars": cost["dollars"], "counted": counted, "models": cost["models"], "efforts": cost["efforts"],
        "tokens": cost["tokens"], "unpriced": cost["unpriced"]})


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        handler = {"pre-tool-use": on_pre_tool_use, "subagent-start": on_subagent_start,
                   "subagent-stop": on_subagent_stop}[argv[0]]
        result = handler(payload)
        if result:
            print(json.dumps(result))
    except Exception as e:  # a hook must never fail the session
        print(f"seams spend hook: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())

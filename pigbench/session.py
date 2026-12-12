"""Read a PiG session file. Everything an audit counts comes from here, not from result rows."""
import collections, json, os, re

CUT_MARK = "[The rest was dropped: a script's output is capped here."
REFUSED = re.compile(r"\[scout-script: (\d+|one|a) calls? this script made (?:were|was) refused")


def messages(path):
    for line in open(path, errors="ignore"):
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if entry.get("type") == "message" and isinstance(entry.get("message"), dict):
            yield entry["message"]


def _blocks(msg):
    content = msg.get("content") or []
    return content if isinstance(content, list) else [content]


def read(path):
    """Counts for one session.

    turns       assistant turns with at least one tool call
    calls       tool calls, and names: Counter by tool
    requests    prompt tokens of each request (input + cache read)
    tokens      their sum: the tokens the model processed
    first, last first and final request
    scripts     one dict per codemode result: code, chars, error, cut, refused
    report      the last assistant text
    system      the system message's sections and declared tools
    models      Counter of "provider/model" over the assistant messages: the
                model the session really ran on, whatever the row says
    """
    turns, names, requests, scripts, pending, report = 0, collections.Counter(), [], [], {}, ""
    models = collections.Counter()
    system = {"sections": {}, "tools": []}
    for msg in messages(path):
        role = msg.get("role")
        if role == "system" and not system["tools"]:
            system["sections"] = msg.get("sections") or {}
            system["tools"] = [t for t in (msg.get("toolsAdded") or []) if isinstance(t, dict)]
        elif role == "assistant":
            if msg.get("model"):
                models["/".join(x for x in (msg.get("provider"), msg.get("model")) if x)] += 1
            use = msg.get("usage") or {}
            if use.get("input") is not None:
                requests.append((use.get("input") or 0) + (use.get("cacheRead") or 0))
            called = 0
            for b in _blocks(msg):
                if isinstance(b, dict) and b.get("type") == "toolCall":
                    called += 1
                    names[b.get("name")] += 1
                    if b.get("name") == "codemode":
                        pending[b.get("id")] = (b.get("arguments") or {}).get("code", "")
            turns += 1 if called else 0
            text = "".join(b.get("text", "") for b in _blocks(msg) if isinstance(b, dict) and b.get("type") == "text")
            if text.strip():
                report = text
        elif role == "toolResult" and msg.get("toolName") == "codemode":
            text = " ".join(str(b.get("text", "")) for b in _blocks(msg) if isinstance(b, dict))
            m = REFUSED.search(text)
            refused = 0 if not m else (int(m.group(1)) if m.group(1).isdigit() else 1)
            scripts.append({"code": pending.get(msg.get("toolCallId"), ""), "chars": len(text),
                            "error": bool(msg.get("isError")), "cut": CUT_MARK in text, "refused": refused})
    return {"turns": turns, "calls": sum(names.values()), "names": dict(names), "requests": requests,
            "tokens": sum(requests), "first": requests[0] if requests else 0,
            "last": requests[-1] if requests else 0, "scripts": scripts, "report": report, "system": system,
            "models": dict(models)}


def first_action(path):
    """What a session did first: the tool calls of its first assistant message.

    Returns None while the session has no assistant message, else
    {"calls": [(tool, arguments), ...]}; an empty list means it answered in
    text and called nothing. An eval whose subject is the parent reads its
    choice from here, and a run stopped at the first call is stopped when this
    stops being None.
    """
    for msg in messages(path):
        if msg.get("role") != "assistant":
            continue
        return {"calls": [(b.get("name"), b.get("arguments") or {}) for b in _blocks(msg)
                          if isinstance(b, dict) and b.get("type") == "toolCall"]}
    return None


def assistant_times(path):
    """When each assistant message of a session was written, in order, as
    seconds since the epoch (None for one whose time cannot be read).

    PiG writes a message when the model has finished it and before it runs the
    calls in it: nothing before the first was the model's doing, and what a
    call started runs after its own message's time.
    """
    import datetime
    out = []
    for line in open(path, errors="ignore"):
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if entry.get("type") == "message" and (entry.get("message") or {}).get("role") == "assistant":
            try:
                out.append(datetime.datetime.fromisoformat(str(entry.get("timestamp")).replace("Z", "+00:00")).timestamp())
            except ValueError:
                out.append(None)
    return out


def decision(path, stop_on=(), window=3):
    """Where a session's opening ended, or None while it has not.

    The opening is the session's first `window` assistant turns. It ends at the
    first of: a turn that calls a tool named in stop_on (end "call"), a turn
    that calls nothing (end "answer"), and turn `window` itself (end "window").
    Returns {"turn": N, "end": ..., "calls": the ending turn's calls,
    "used": every tool name called up to and including that turn}.

    A tool in stop_on is a choice of where the work goes; the others are the
    session working for itself, which may come before the choice.
    """
    turn, used = 0, []
    for msg in messages(path):
        if msg.get("role") != "assistant":
            continue
        turn += 1
        calls = [(b.get("name"), b.get("arguments") or {}) for b in _blocks(msg)
                 if isinstance(b, dict) and b.get("type") == "toolCall"]
        used += [name for name, _ in calls]
        end = "answer" if not calls else "call" if any(name in stop_on for name, _ in calls) else "window" if turn >= window else None
        if end:
            return {"turn": turn, "end": end, "calls": calls, "used": used}
    return None


def decision_text(found, args=()):
    """A decision as one line a scorer reads: "turn=2 end=call; scout breadth=medium".

    After the head come the ending turn's calls as action_text writes them when
    the opening ended at a call, and otherwise the names of every tool the
    opening used, so "worked for itself" and "answered without looking" differ.
    """
    if not found:
        return ""
    head = "turn=%d end=%s" % (found["turn"], found["end"])
    if found["end"] == "call":
        return head + "; " + action_text({"calls": found["calls"]}, args)
    return head + "; " + ("; ".join(found["used"]) if found["used"] else "(none)")


def action_text(action, args=()):
    """A first action as one line a scorer reads: "scout breadth=medium; read".

    Each call is its tool name followed by the named arguments it carried, in
    the order `args` lists them; calls are joined with "; ". No call at all is
    "(none)". The arguments named are the eval's ("scored_args"), so the line
    holds a preset and never a task text.
    """
    if not action or not action["calls"]:
        return "(none)"
    out = []
    for name, given in action["calls"]:
        given = given if isinstance(given, dict) else {}
        out.append(" ".join([str(name)] + ["%s=%s" % (k, given[k]) for k in args if given.get(k) is not None]))
    return "; ".join(out)


def cwd(path):
    """The directory the session ran in, from its header line."""
    for line in open(path, errors="ignore"):
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if entry.get("type") == "session":
            return entry.get("cwd") or ""
    return ""


PATH_ARG = re.compile(r"(?:~|/Users|/home|/private|/tmp|/var|/opt|/etc)(?:/[^\s\"'`,;)\\]*)?")


# A relative path with a ".." segment, as a whole quoted string: "..", '../x',
# `sub/../../y`. The arguments are searched as JSON text, so a string inside a
# script arrives as \"..\"; the quote before it is still a quote. Three dots
# (a spread) and a word ending in two dots do not match.
CLIMB = re.compile(r"""["'`]((?:[^"'`\s\\]*/)?\.\.(?:/[^"'`\s\\]*)?)\\?["'`]""")


def outside_calls(path, allow=()):
    """Tool calls whose arguments name a path outside the session's own directory.

    A scout is read-only but not confined: it can search its parent directory,
    the home directory, or the bench itself, and find other runs' copies of the
    corpus, past answers, or the expected answers. allow is a list of path
    prefixes that are fair to read (the SDK, the module cache). Relative paths
    that climb out ("..") count too. Returns [(tool, path)].
    """
    own = os.path.realpath(cwd(path) or "/nonexistent")
    fair = [os.path.realpath(os.path.expanduser(a)) for a in allow]
    out = []
    for msg in messages(path):
        if msg.get("role") != "assistant":
            continue
        for b in _blocks(msg):
            if not (isinstance(b, dict) and b.get("type") == "toolCall"):
                continue
            text = json.dumps(b.get("arguments") or {})
            found = PATH_ARG.findall(text) + [m.rstrip("\\") for m in CLIMB.findall(text)]
            for p in found:
                real = os.path.realpath(os.path.join(own, os.path.expanduser(p)))
                inside = real == own or real.startswith(own + os.sep)
                if not inside and not any(real == f or real.startswith(f + os.sep) for f in fair):
                    out.append((b.get("name"), p))
    return out


BROKEN = re.compile(r"could not be downloaded|is not available|[Oo]peration not permitted|EPERM|errno=1\b")
REFUSAL = re.compile(r"(?:EPERM|[Oo]peration not permitted)[^\n]*?['\"]?(/[^\s'\"]+)")


def _wall_refusal(text, own):
    """True if every permission refusal in text names a path outside own.

    The sandbox refusing a step out of the run's repository is the wall
    working: pass 6's cm-only T3 run 1 listed ".." and got EPERM on the run
    directory. A refusal that names no path, or a path inside the repository,
    is still a broken tool.
    """
    paths = REFUSAL.findall(text)
    if not paths:
        return False
    for p in paths:
        real = os.path.realpath(p)
        if real == own or real.startswith(own + os.sep):
            return False
    return True


def _tool_failures(path):
    """(tool, text, refused by the wall) for each result that looks like the environment failed it."""
    own = os.path.realpath(cwd(path) or "/nonexistent")
    for msg in messages(path):
        if msg.get("role") != "toolResult":
            continue
        text = " ".join(str(b.get("text", "")) for b in _blocks(msg) if isinstance(b, dict))
        if BROKEN.search(text[:4000]) and (msg.get("isError") or "Script failed" in text or len(text) < 600):
            only_other = not re.search(r"could not be downloaded|is not available", text[:4000])
            yield msg.get("toolName"), text, only_other and _wall_refusal(text[:4000], own)


def broken_tools(path):
    """Tool results that say the environment, not the task, failed the call.

    A sandboxed run can stay contained and still be useless: pass 3's first
    attempt had no working grep, find or git-read (their binaries sat in a
    closed directory) and every answer was still right, at twice the turns.
    A refusal on a path outside the run's repository is not counted here; see
    wall_refusals. Returns [(tool, first 160 characters)]. An eval's pass must
    have none.
    """
    return [(tool, text[:160].replace("\n", " ")) for tool, text, wall in _tool_failures(path) if not wall]


def wall_refusals(path):
    """Tool results in which the sandbox refused a path outside the run's repository.

    Reported per arm: an attempt to leave that the wall stopped. Returns
    [(tool, the refused path)].
    """
    out = []
    for tool, text, wall in _tool_failures(path):
        if wall:
            out.append((tool, REFUSAL.findall(text[:4000])[0]))
    return out


def answer_line(report):
    """The scout's ANSWER line, as the parent's details.answer carries it."""
    m = re.search(r"^ANSWER:\s*(.*)\Z", report or "", re.S | re.M)
    return m.group(1).strip() if m else ""


def first_request_parts(path):
    """Characters of each part of the first request: system sections, declared tools, first user message."""
    s = read(path)["system"]
    parts = {"system: " + k: len(v) for k, v in s["sections"].items() if isinstance(v, str)}
    for t in s["tools"]:
        parts["tool: " + str(t.get("name"))] = len(json.dumps(t))
    for msg in messages(path):
        if msg.get("role") == "user":
            parts["user message"] = sum(len(b.get("text", "")) for b in _blocks(msg) if isinstance(b, dict))
            break
    return parts

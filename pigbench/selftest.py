"""Self-test of the session parser and the audit on a made-up session. Run by check.sh."""
import json, os, sys, tempfile
from . import audit, session


def _session(path, script_text):
    msgs = [
        {"role": "system", "content": "", "sections": {"preamble": "x" * 40}, "toolsAdded": [{"name": "read"}, {"name": "codemode"}]},
        {"role": "user", "content": [{"type": "text", "text": "task"}]},
        {"role": "assistant", "usage": {"input": 100, "cacheRead": 900},
         "content": [{"type": "toolCall", "id": "a", "name": "codemode", "arguments": {"code": "return 1"}},
                     {"type": "toolCall", "id": "b", "name": "read", "arguments": {}}]},
        {"role": "toolResult", "toolCallId": "a", "toolName": "codemode", "content": [{"type": "text", "text": script_text}]},
        {"role": "assistant", "usage": {"input": 50, "cacheRead": 1950},
         "content": [{"type": "text", "text": "Evidence.\n\nANSWER: pkg/a.go, pkg/b.go"}]},
    ]
    with open(path, "w") as f:
        f.write(json.dumps({"type": "session"}) + "\n" + "not json\n")
        for m in msgs:
            f.write(json.dumps({"type": "message", "message": m}) + "\n")


def main(argv=None):
    bad = []
    def want(name, got, expect):
        if got != expect:
            bad.append("%s: got %r, want %r" % (name, got, expect))
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "s.jsonl")
        _session(p, "out\n\n" + session.CUT_MARK + " Return less.]\n\n[scout-script: 554 calls this script made were refused and returned nothing]")
        s = session.read(p)
        want("turns", s["turns"], 1)
        want("calls", s["calls"], 2)
        want("tokens", s["tokens"], 3000)
        want("first", s["first"], 1000)
        want("last", s["last"], 2000)
        want("cut", s["scripts"][0]["cut"], True)
        want("refused", s["scripts"][0]["refused"], 554)
        want("answer line", session.answer_line(s["report"]), "pkg/a.go, pkg/b.go")
        _session(p, "the word truncated in a script's own output is not a cut")
        want("no false cut", session.read(p)["scripts"][0]["cut"], False)
        ev = {"void": [{"rule": "status", "arms": "*", "is": "cancelled", "reason": "cancelled"},
                       {"rule": "direct_calls_only", "arms": ["only"], "tools": ["codemode"], "reason": "direct"},
                       {"rule": "max_first_request", "arms": ["mixed"], "tokens": 500, "reason": "big"},
                       {"rule": "tool_declared", "arms": ["mixed"], "tools": ["codemode"], "reason": "absent"}]}
        s = session.read(p)
        want("void only", audit.void_reasons(ev, "only", s, "ok"), ["direct"])
        want("void mixed", audit.void_reasons(ev, "mixed", s, "ok"), ["big"])
        want("void base", audit.void_reasons(ev, "base", s, "ok"), [])
        want("child on the eval's model", audit.wrong_model({"model": "omlx/m"}, {"models": {"omlx/m": 9}}), [])
        want("child on another model", audit.wrong_model({"model": "omlx/m"}, {"models": {"omlx/other": 9}}),
             ["the child ran on omlx/other; the eval names omlx/m"])
        want("child on two models", len(audit.wrong_model({"model": "omlx/m"}, {"models": {"omlx/m": 5, "omlx/other": 4}})), 1)
        want("a session with no model recorded is not judged", audit.wrong_model({"model": "omlx/m"}, {"models": {}}), [])
        want("session models read", s.get("models"), {})
        G = {"group_lines": {"trace": {"tokens_max_share_of_base": 0.9}}, "tokens_max_share_of_base": 0.75}
        want("token bar of a kind", audit.token_bar(G, "trace"), 0.9)
        want("token bar falls back", audit.token_bar(G, "mechanical"), 0.75)
        from pigbench import run as runmod
        for wrong_path in ("**Method.** From `subagent/runs.go`", "ANSWER: subagent/agent.go, subagent/child.go", "results.jsonl\nmore", "work/results.json", "x" * 300 + ".jsonl"):
            try:
                runmod.results_path(wrong_path)
                want("results path refused: %r" % wrong_path[:30], "accepted", "refused")
            except SystemExit:
                pass
        want("results path accepted", runmod.results_path("/tmp/x/results-pass9.jsonl"), "/tmp/x/results-pass9.jsonl")
        # The kernel's record of a refusal, and what kind of attempt it was.
        m = runmod.DENIED.match("Sandbox: cat(83370) deny(1) file-read-data /Users/x/Library/Application Support/a b")
        want("refusal parsed", m and (m.group(1), m.group(3), m.group(4)), ("cat", "file-read-data", "/Users/x/Library/Application Support/a b"))
        want("an allow is not a refusal", runmod.DENIED.match("Sandbox: ReportCrashService(1) allow file-read-data /bin/cat"), None)
        want("reading is content", runmod.refusal_kind("file-read-data"), "content")
        want("writing is content", runmod.refusal_kind("file-write-create"), "content")
        want("the network is content", runmod.refusal_kind("network-outbound"), "content")
        want("a stat is metadata", runmod.refusal_kind("file-read-metadata"), "metadata")
        want("a system query is other", runmod.refusal_kind("system-info"), "other")
        tagged = runmod.sandbox_profile("/x", ["/x"], ["/x"], closed=True, tag="pigbench-t")
        want("a closed profile has no blanket read", "(allow file-read*)" in tagged, False)
        want("a tagged profile says its tag on refusal", '(deny default (with message "pigbench-t"))' in tagged, True)
        plain = runmod.sandbox_profile("/x", ["/x"], ["/x"])
        want("an untagged open profile is as it was", "(deny default)\n" in plain and "(allow file-read*)\n" in plain and "with message" not in plain, True)
        t = os.path.join(d, "times.jsonl")
        with open(t, "w") as f:
            f.write(json.dumps({"type": "message", "timestamp": "2026-12-12T10:22:49.208Z", "message": {"role": "user"}}) + "\n")
            f.write(json.dumps({"type": "message", "timestamp": "2026-12-12T10:22:51.098Z", "message": {"role": "assistant"}}) + "\n")
            f.write(json.dumps({"type": "message", "timestamp": "2026-12-12T10:22:54.096Z", "message": {"role": "assistant"}}) + "\n")
        want("assistant message times", [round(x - 1797070971, 3) for x in session.assistant_times(t)], [0.098, 3.096])
        want("total correct: a tie with base passes", audit.no_fewer(30, 30), True)
        want("total correct: one more passes", audit.no_fewer(31, 30), True)
        want("total correct: one fewer fails", audit.no_fewer(29, 30), False)
        want("token bar absent", audit.token_bar({"group_lines": {"trace": {}}}, "trace"), None)
        want("void cancelled", audit.void_reasons(ev, "base", None, "cancelled"), ["cancelled"])
        want("no outside call in the made-up session", session.outside_calls(p), [])
        climb = lambda text: session.CLIMB.findall(json.dumps({"code": text}))
        want("climb: bare ..", climb('tools.ls({path: ".."})'), [".."])
        want("climb: ../x and a/../../y", climb("f('../x'); g(`a/../../y`)"), ["../x", "a/../../y"])
        want("climb: not a spread, not a word", climb('h(...args); log("loading.."); log("a..b")'), [])
        own = "/private/tmp/pigbench-selftest/run/repo"
        want("wall: refusal above the repository", session._wall_refusal("Error: EPERM: operation not permitted, scandir '/private/tmp/pigbench-selftest/run'", own), True)
        want("wall: refusal inside the repository is a broken tool", session._wall_refusal("EPERM: operation not permitted, open '%s/a.go'" % own, own), False)
        want("wall: a refusal that names no path is a broken tool", session._wall_refusal("fd: Operation not permitted", own), False)
        # The parent as the subject: its first action, the line a scorer reads,
        # and the defaults that keep an eval written before these fields as it was.
        want("first action", session.first_action(p), {"calls": [("codemode", {"code": "return 1"}), ("read", {})]})
        want("action text", session.action_text(session.first_action(p), ("code",)), "codemode code=return 1; read")
        want("action text names only the asked arguments", session.action_text({"calls": [("scout", {"task": "long", "breadth": "quick"})]}, ("breadth", "depth")), "scout breadth=quick")
        want("no call is (none)", session.action_text({"calls": []}), "(none)")
        want("no action is (none)", session.action_text(None), "(none)")
        empty = os.path.join(d, "empty.jsonl")
        open(empty, "w").write(json.dumps({"type": "session"}) + "\n")
        want("a session with no assistant message has no first action", session.first_action(empty), None)
        evd = os.path.join(d, "ev")
        os.makedirs(evd)
        json.dump([{"id": "A", "kind": "k", "expect": ["x"]}], open(os.path.join(evd, "tasks.json"), "w"))
        def load(extra, model=None):
            spec = {"name": "t", "tasks": "tasks.json", "scorer": "score_route_v1"}
            spec.update(extra)
            json.dump(spec, open(os.path.join(evd, "eval.json"), "w"))
            return audit.load_eval(evd, model)
        one = load({"model": "omlx/a"})
        want("defaults: subject, stop, models", (one["subject"], one["stop"], one["models"], one["model"]), ("child", "end", ["omlx/a"], "omlx/a"))
        want("one model keeps the results name", audit.results_name(one), "results.jsonl")
        want("one model keeps the slot name", audit.slot_name(one, "base", "T1", 2), "base-T1-2")
        two = load({"models": ["omlx/a", "omlx/b-2"], "subject": "parent", "stop": "first_call"}, "omlx/b-2")
        want("the model of a pass", two["model"], "omlx/b-2")
        want("the first model when none is asked", load({"models": ["omlx/a", "omlx/b-2"]})["model"], "omlx/a")
        want("several models: a results file each", audit.results_name(two), "results-b-2.jsonl")
        want("several models: the slot carries the model", audit.slot_name(two, "base", "T1", 2), "b-2-base-T1-2")
        for wrong in ({"model": "omlx/a", "subject": "nobody"}, {"model": "omlx/a", "stop": "soon"}, {}):
            try:
                load(wrong)
                want("eval refused: %r" % wrong, "accepted", "refused")
            except SystemExit:
                pass
        try:
            load({"models": ["omlx/a"]}, "omlx/zzz")
            want("a model the eval does not name", "accepted", "refused")
        except SystemExit:
            pass
        want("the wrong-model reason names the subject", audit.wrong_model({"model": "omlx/m", "subject": "parent"}, {"models": {"omlx/o": 1}}),
             ["the parent ran on omlx/o; the eval names omlx/m"])
        # The opening: where the parent's first turns ended, and the line that says so.
        def opening_file(turns):
            path = os.path.join(d, "o.jsonl")
            with open(path, "w") as f:
                for calls in turns:
                    f.write(json.dumps({"type": "message", "message": {"role": "assistant", "content":
                            [{"type": "toolCall", "name": n, "arguments": a} for n, a in calls] or [{"type": "text", "text": "done"}]}}) + "\n")
                    f.write(json.dumps({"type": "message", "message": {"role": "toolResult", "content": []}}) + "\n")
            return path
        stop = ("scout", "web_fetch")
        found = session.decision(opening_file([[("ls", {})], [("scout", {"breadth": "quick", "task": "t"})], [("read", {})]]), stop, 3)
        want("opening ends at the call the eval stops on", (found["turn"], found["end"], found["used"]), (2, "call", ["ls", "scout"]))
        want("decision text: a call", session.decision_text(found, ("breadth",)), "turn=2 end=call; scout breadth=quick")
        found = session.decision(opening_file([[("read", {})], []]), stop, 3)
        want("opening ends at an answer", session.decision_text(found), "turn=2 end=answer; read")
        want("answered without a call", session.decision_text(session.decision(opening_file([[]]), stop, 3)), "turn=1 end=answer; (none)")
        found = session.decision(opening_file([[("ls", {})], [("grep", {})], [("read", {})], [("scout", {})]]), stop, 3)
        want("opening ends with its window", session.decision_text(found), "turn=3 end=window; ls; grep; read")
        want("an opening still going has no decision", session.decision(opening_file([[("ls", {})], [("grep", {})]]), stop, 3), None)
        want("no decision is an empty line", session.decision_text(None), "")
        want("a scratch directory is beside the run directory", audit.scratch_dir("/x/slot/repo"), "/x/slot/scratch")
        want("fair paths: the eval's allow list, and no scratch unless the eval gives one", audit.fair_paths({"contained": {"allow": ["/a"]}}, p), ["/a"])
        dec = load({"model": "omlx/a", "stop": "decision", "task_defaults": {"turn_weights": [1, 0.5]}})
        want("task defaults reach the tasks", dec["task_list"][0]["turn_weights"], [1, 0.5])
        from pigbench import run as runprofile
        text = runprofile.sandbox_profile("/x", [], [], "localhost:8787,8000")
        want("named loopback ports and no other", ('"localhost:8787"' in text, '"localhost:8000"' in text, '"localhost:*"' in text), (True, True, False))
        want("localhost alone is every loopback port", '"localhost:*"' in runprofile.sandbox_profile("/x", [], [], "localhost"), True)
        task = {"kind": "k"}
        want("scored: answer", audit.scored_text({"scored": {"k": "answer"}}, task, {"report": "R"}, "A", p), "A")
        want("scored: report", audit.scored_text({"scored": {"k": "report"}}, task, {"report": "R"}, "A", p), "R")
        want("scored: first call", audit.scored_text({"scored": {"k": "first_call"}, "scored_args": []}, task, {"report": "R"}, "A", p), "codemode; read")
    for b in bad:
        print("   " + b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

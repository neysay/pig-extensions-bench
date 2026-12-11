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
    for b in bad:
        print("   " + b)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Freeze the code under test and the corpus a run reads.

An eval has two trees. The corpus is the repository the child reads: a commit
exported with git archive, named in eval.json. The code under test is the tree
the extensions are loaded from, which is usually a working copy with changes
git does not have: it is frozen to a tarball with a manifest, because it cannot
be rebuilt from a commit alone.

Nothing here imports anything outside the standard library. Written against
Python 3.9.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

MANIFEST = "manifest.json"


def hash_tree(path, prefix=""):
    """The hash a results row carries: every path under the root and its bytes.

    The walk and the twelve hex characters are the bench's own, so a tree
    frozen before this file existed keeps the hash its rows carry.
    """
    h = hashlib.sha256()
    for root, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(root, name)
            h.update(full[len(path):].encode())
            with open(full, "rb") as fh:
                h.update(fh.read())
    return (prefix + "-" if prefix else "") + h.hexdigest()[:12]


def same_hash(got, want):
    """Two hashes name the same tree if their hex tails agree.

    Rows written before this file existed carry twelve hex characters with a
    prefix ("arm3-b5261d55c8d9"); a manifest may carry sixteen without one.
    """
    def hexpart(value):
        return value.split("-")[-1].lower()
    a, b = hexpart(got), hexpart(want)
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return long.startswith(short) and len(short) >= 8


def freeze(source, dest_dir, name, prefix="", commit=None, note=""):
    """Tar a working tree with a manifest beside it. Returns the manifest."""
    os.makedirs(dest_dir, exist_ok=True)
    archive = os.path.join(dest_dir, name + ".tar.gz")
    manifest_path = os.path.join(dest_dir, name + ".json")
    if os.path.exists(manifest_path):
        return json.load(open(manifest_path))
    sha = hash_tree(source, prefix)
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source, arcname=name)
    manifest = {
        "name": name,
        "sha": sha,
        "archive": os.path.basename(archive),
        "source": os.path.abspath(source),
        "commit": commit,
        "note": note,
        "frozen": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with open(manifest_path, "w") as fh:
        json.dump(manifest, fh, indent=1)
        fh.write("\n")
    return manifest


def thaw(trees_dir, spec, into):
    """Unpack a frozen tree from eval.json's `{"file": ..., "sha": ...}` into
    `into`, replacing what is there, and check the hash it unpacks to."""
    archive = os.path.join(trees_dir, spec["file"])
    if not os.path.exists(archive):
        raise SystemExit("no tree archive %s" % archive)
    if os.path.isdir(into):
        shutil.rmtree(into)
    os.makedirs(os.path.dirname(into), exist_ok=True)
    staging = into + ".unpack"
    if os.path.isdir(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)
    with tarfile.open(archive) as tar:
        tar.extractall(staging)
    tops = [n for n in os.listdir(staging) if not n.startswith(".")]
    if len(tops) != 1:
        raise SystemExit("tree %s: expected one top directory, found %s" % (spec["file"], tops))
    os.replace(os.path.join(staging, tops[0]), into)
    shutil.rmtree(staging)
    got = hash_tree(into, spec.get("prefix", ""))
    want = spec.get("sha")
    if want and not same_hash(got, want):
        raise SystemExit("tree %s: hash %s, eval.json says %s" % (spec["file"], got, want))
    return {"sha": got, "file": spec["file"]}


def export_corpus(repo, commit, into):
    """git archive a commit into a directory. Returns the commit's short hash."""
    if os.path.isdir(into):
        shutil.rmtree(into)
    os.makedirs(into)
    full = subprocess.run(["git", "-C", repo, "rev-parse", commit],
                          capture_output=True, text=True, check=True).stdout.strip()
    archive = subprocess.run(["git", "-C", repo, "archive", full],
                             capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", into], input=archive, check=True)
    return full[:7]


def main(argv):
    if len(argv) < 2:
        print("usage: tree.py freeze <source> <dest-dir> <name> [prefix] | "
              "thaw <dest-dir> <name> <into> | hash <path> [prefix] | "
              "corpus <repo> <commit> <into>", file=sys.stderr)
        return 2
    cmd = argv[1]
    if cmd == "freeze":
        print(json.dumps(freeze(argv[2], argv[3], argv[4], argv[5] if len(argv) > 5 else ""), indent=1))
    elif cmd == "thaw":
        print(json.dumps(thaw(argv[2], argv[3], argv[4]), indent=1))
    elif cmd == "hash":
        print(hash_tree(argv[2], argv[3] if len(argv) > 3 else ""))
    elif cmd == "corpus":
        print(export_corpus(argv[2], argv[3], argv[4]))
    else:
        print("unknown command %r" % cmd, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Keep one branch per module in step with main. A module branch holds only that folder, at its root.

    python tools/modules.py status          what differs
    python tools/modules.py sync            both directions, every module
    python tools/modules.py sync cloud      one module
    python tools/modules.py check           self-check on a throwaway repository

A change made only on a module branch lands in main's folder; a change made only on main lands on
the branch; if both changed, the two are merged and a conflict stops the run without changing
anything. Nothing is pushed. After a sync, main records the branch tips,
so push main and the changed branches together.
"""
import os
import subprocess
import sys
import tempfile

MODULES = ("universapos", "pos-ai", "pos-agent", "desktop-app", "mobile-app", "cloud", "deploy")
MARK = "Module-Sync:"


def git(*args, env=None, check=True):
    done = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **(env or {})})
    if check and done.returncode:
        raise SystemExit(f"git {' '.join(args)}\n{done.stderr.strip()}")
    return done.stdout.strip()


def commit(tree, parents, message):
    args = ["commit-tree", tree, "-m", message]
    for parent in parents:
        args += ["-p", parent]
    return git(*args)


def with_folder(base, folder, tree):
    """The tree of ``base`` with ``folder`` replaced by ``tree``."""
    with tempfile.TemporaryDirectory() as scratch:
        env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
        git("read-tree", base, env=env)
        git("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", f":(top){folder}", env=env)
        git("read-tree", f"--prefix={folder}/", tree, env=env)
        return git("write-tree", env=env)


def look(module):
    ref = f"refs/heads/{module}"
    if not git("rev-parse", "-q", "--verify", ref, check=False):
        return None
    base = git("log", "-1", "--format=%H", f"--grep=^{MARK}", ref)
    if not base:
        raise SystemExit(f"{module}: the branch has no '{MARK}' commit to compare from")
    head = git("rev-parse", ref)
    main = git("rev-parse", f"refs/heads/main:{module}")
    return {"ref": ref, "head": head, "main": main, "branch": git("rev-parse", f"{head}^{{tree}}"),
            "base": git("rev-parse", f"{base}^{{tree}}")}


def state(s):
    if s["main"] == s["branch"]:
        return "in step"
    if s["branch"] == s["base"]:
        return "main is ahead"
    if s["main"] == s["base"]:
        return "branch is ahead"
    return "both changed"


def move_main(new):
    old = git("rev-parse", "refs/heads/main")
    if git("branch", "--show-current") == "main":
        if git("status", "--porcelain", "--untracked-files=no"):
            raise SystemExit("main has uncommitted changes: commit them first")
        git("merge", "-q", "--ff-only", new)
    else:
        git("update-ref", "refs/heads/main", new, old)


def sync(module):
    s = look(module)
    if s is None:
        return "no branch"
    what = state(s)
    if what == "in step":
        return what
    if what == "main is ahead":
        merged = s["main"]
    elif what == "branch is ahead":
        merged = s["branch"]
    else:
        done = subprocess.run(["git", "merge-tree", "--write-tree", f"--merge-base={s['base']}",
                               s["main"], s["branch"]], capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise SystemExit(f"{module}: main and the branch changed the same lines. Resolve by hand.\n{done.stdout}")
        merged = done.stdout.split()[0]
    head = s["head"]
    if merged != s["main"]:  # main takes the branch's work, keeping its commits and authors
        main = git("rev-parse", "refs/heads/main")
        move_main(commit(with_folder(main, module, merged), [main, head], f"Merge module {module}"))
    tip = commit(merged, [head], f"Sync {module} with main\n\n{MARK} {git('rev-parse', '--short', 'refs/heads/main')}")
    if git("worktree", "list", "--porcelain").find(f"branch {s['ref']}\n") >= 0:
        path = next(block.split("\n")[0][9:] for block in git("worktree", "list", "--porcelain").split("\n\n")
                    if f"branch {s['ref']}" in block)
        if git("-C", path, "status", "--porcelain", "--untracked-files=no"):
            raise SystemExit(f"{module}: {path} has uncommitted changes: commit them first")
        git("-C", path, "merge", "-q", "--ff-only", tip)
    else:
        git("update-ref", s["ref"], tip, head)
    return what + " -> synced"


def join():
    """Record every synced branch tip in main's history, changing no file: otherwise the branches look
    ahead of main and GitHub keeps offering pull requests that would put their files in the wrong place."""
    main = git("rev-parse", "refs/heads/main")
    heads = [s["head"] for s in map(look, MODULES) if s and state(s) == "in step"]
    loose = [h for h in heads if git("merge-base", h, main, check=False) != h]
    if loose:
        move_main(commit(git("rev-parse", f"{main}^{{tree}}"), [main, *loose], "Record synced module branches"))


def check():
    here = os.getcwd()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as repo:
        os.chdir(repo)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "check")
        git("config", "user.email", "check@example.invalid")
        os.makedirs("cloud")

        def write(path, text, message):
            open(path, "w", encoding="utf-8", newline="\n").write(text)
            git("add", "-A")
            git("commit", "-q", "-m", message)

        lines = "one\ntwo\nthree\nfour\nfive\n"
        open("other.txt", "w").write("untouched\n")
        write("cloud/a.txt", lines, "start")
        git("update-ref", "refs/heads/cloud",
            commit(git("rev-parse", "main:cloud"), [], f"start\n\n{MARK} start"))

        def on_branch(text):
            git("checkout", "-q", "cloud")
            write("a.txt", text, "on branch")
            git("checkout", "-q", "main")

        assert sync("cloud") == "in step"
        on_branch(lines.replace("one", "ONE"))
        assert sync("cloud").startswith("branch is ahead")
        assert open("cloud/a.txt").read().startswith("ONE") and os.path.exists("other.txt")
        write("cloud/a.txt", open("cloud/a.txt").read().replace("two", "TWO"), "on main")
        assert sync("cloud").startswith("main is ahead")
        assert "TWO" in git("show", "cloud:a.txt")
        on_branch(git("show", "cloud:a.txt").replace("five", "FIVE") + "\n")
        write("cloud/a.txt", open("cloud/a.txt").read().replace("ONE", "uno"), "main again")
        assert sync("cloud").startswith("both changed")
        assert git("show", "main:cloud/a.txt") == git("show", "cloud:a.txt")
        assert "uno" in git("show", "cloud:a.txt") and "FIVE" in git("show", "cloud:a.txt")
        join()
        assert git("rev-list", "--count", "main..cloud") == "0" and sync("cloud") == "in step"
        on_branch("branch\n")
        write("cloud/a.txt", "main\n", "clash")
        before = git("rev-parse", "main", "cloud")
        try:
            sync("cloud")
            raise AssertionError("a conflict must stop the run")
        except SystemExit:
            pass
        assert git("rev-parse", "main", "cloud") == before
        assert "on branch" in git("log", "--format=%s", "main")
        os.chdir(here)
    print("modules self-check ok")


def main(args):
    if args[:1] == ["check"]:
        return check()
    if not args or args[0] not in ("status", "sync"):
        raise SystemExit(__doc__)
    for module in args[1:] or MODULES:
        if module not in MODULES:
            raise SystemExit(f"unknown module {module}; one of: {', '.join(MODULES)}")
        if args[0] == "sync":
            print(f"{module:12} {sync(module)}")
        else:
            s = look(module)
            print(f"{module:12} {state(s) if s else 'no branch'}")
    if args[0] == "sync":
        join()


if __name__ == "__main__":
    main(sys.argv[1:])

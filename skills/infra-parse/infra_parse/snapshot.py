import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def merge_base(repo, ref) -> str:
    if not ref or ref.startswith("-"):
        raise ValueError("--base %r is not a ref" % ref)
    commit = _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", "%s^{commit}" % ref)
    if commit is None:
        raise ValueError("--base %r names no commit" % ref)
    shared = _git(repo, "merge-base", commit, "HEAD")
    if shared is None:
        raise ValueError("--base %r shares no history with HEAD" % ref)
    return shared


def base_tree(repo, commit) -> Path:
    target = Path(tempfile.mkdtemp(prefix="infra-parse-base-"))
    try:
        with tempfile.TemporaryDirectory(prefix="infra-parse-index-") as scratch:
            env = {**os.environ, "GIT_INDEX_FILE": str(Path(scratch) / "index")}
            for argv in (["read-tree", commit], ["checkout-index", "-a", "--prefix=%s/" % target]):
                subprocess.run(["git", "-C", str(repo)] + argv, env=env, capture_output=True, check=True)
        _drop_links(target)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    _TREES.add(str(target))
    return target


def _drop_links(root):
    for folder, dirs, names in os.walk(root):
        for name in dirs + names:
            path = os.path.join(folder, name)
            if os.path.islink(path):
                os.unlink(path)


def listed_files(repo):
    if str(repo) in _TREES:
        return None
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-co", "--exclude-standard", "-z"],
                            capture_output=True)
    if listed.returncode != 0:
        return None
    return sorted({name for name in listed.stdout.decode("utf-8", "surrogateescape").split("\0") if name})


def show(repo, commit, path):
    shown = subprocess.run(["git", "-C", str(repo), "show", "%s:%s" % (commit, path)], capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else None


def _git(repo, *argv):
    done = subprocess.run(["git", "-C", str(repo)] + list(argv), capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None



_TREES = set()

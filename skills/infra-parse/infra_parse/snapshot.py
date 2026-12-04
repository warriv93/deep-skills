import io
import subprocess
import tarfile
import tempfile
from pathlib import Path


def base_tree(repo, ref) -> Path:
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", ref],
        capture_output=True, check=True,
    ).stdout
    target = Path(tempfile.mkdtemp(prefix="infra-parse-base-"))
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, members=[m for m in tar.getmembers() if _inside(m.name)])
    return target


def _inside(name):
    path = Path(name)
    return not path.is_absolute() and ".." not in path.parts


def show(repo, ref, path):
    shown = subprocess.run(["git", "-C", str(repo), "show", "%s:%s" % (ref, path)], capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else None

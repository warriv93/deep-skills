import shutil
import subprocess
import textwrap
from pathlib import Path


def committed_repo(tmp, base):
    repo = Path(tmp) / "repo"
    shutil.copytree(base, repo)
    git = ["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "base"], check=True)
    return repo


def repo_with(tmp, files):
    source = Path(tmp) / "source"
    for rel, text in files.items():
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / rel).write_text(textwrap.dedent(text))
    return committed_repo(tmp, source)

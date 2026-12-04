import shutil
import subprocess
from pathlib import Path


def committed_repo(tmp, base):
    repo = Path(tmp) / "repo"
    shutil.copytree(base, repo)
    git = ["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t"]
    subprocess.run(git[:3] + ["init", "-q"], check=True)
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "base"], check=True)
    return repo

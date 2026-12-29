import hashlib
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

BASE_WORK_DIR = Path(tempfile.gettempdir()) / "migraforge_repos"
BASE_WORK_DIR.mkdir(parents=True, exist_ok=True)


def _rmtree_force(path: Path) -> None:
    def _onexc(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onexc=_onexc)


def get_repo_id(source: str) -> str:
    return hashlib.sha1(source.encode("utf-8")).hexdigest()[:12]


def import_repository(source: str) -> tuple[str, Path]:
    repo_id = get_repo_id(source)
    local_path = Path(source)

    if local_path.exists() and local_path.is_dir():
        return repo_id, local_path.resolve()

    if source.startswith("http://") or source.startswith("https://"):
        dest = BASE_WORK_DIR / repo_id
        _rmtree_force(dest)
        result = subprocess.run(
            ["git", "clone", "--depth", "1", source, str(dest)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise RuntimeError(f"git clone failed: {result.stderr.strip()}")
        return repo_id, dest

    raise ValueError(f"Source must be a valid GitHub URL or local directory: {source}")

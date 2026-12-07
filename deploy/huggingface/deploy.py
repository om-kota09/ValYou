"""Publish the committed HEAD to a Hugging Face Docker Space.

    HF_TOKEN=... uv run --no-project --with huggingface_hub python deploy/huggingface/deploy.py <user>/<space>

Only tracked files at HEAD are sent (via `git archive`), so uncommitted changes are never deployed
and shell scripts keep their LF line endings on Windows checkouts.
"""

import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[2]
INCLUDE = ["backend", "apps/web", "models/metadata", "deploy/container", "deploy/huggingface"]


def main() -> None:
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        sys.exit("usage: deploy.py <user>/<space>")
    repo_id = sys.argv[1]
    archive = subprocess.run(
        ["git", "archive", "--format=tar", "HEAD", *INCLUDE], cwd=ROOT, check=True, capture_output=True
    ).stdout
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(out, filter="data")
        (out / "Dockerfile").write_bytes((out / "deploy" / "container" / "Dockerfile").read_bytes())
        (out / "README.md").write_bytes((out / "deploy" / "huggingface" / "SPACE_README.md").read_bytes())
        api = HfApi()
        api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
        api.upload_folder(
            repo_id=repo_id,
            repo_type="space",
            folder_path=out,
            commit_message=f"Deploy {commit}",
            delete_patterns=["*"],
        )
    print(f"deployed {commit} to https://huggingface.co/spaces/{repo_id}")


if __name__ == "__main__":
    main()

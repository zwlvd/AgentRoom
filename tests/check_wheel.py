"""Check the built wheel outside the checkout without pip, desktop clients or site packages."""

import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def check(dist):
    [wheel] = dist.glob("*.whl")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        package = root / "pkg"
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(package)
        launcher = package / "agentroom" / "launch.py"

        def run(entry, *args):
            return subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-X", "utf8", entry, *args],
                cwd=root,
                check=True,
                timeout=30,
                capture_output=True,
                encoding="utf-8",
            ).stdout

        run(launcher, "board", "--demo", "--export", "sample.html")
        page = (root / "sample.html").read_text(encoding="utf-8")
        assert "登录方式设计" in page and "/*SCRIPT*/" not in page and "/*STYLE*/" not in page
        run(launcher, "skill-install", "--zip", "skill.zip")
        with zipfile.ZipFile(root / "skill.zip") as skill:
            skill.extractall(root / "skills")
        script = root / "skills/agentroom-collab/scripts/room.py"
        status = run(script, "-w", package, "--home", root / "state", "status")
        assert "not_configured" in status
        print(f"{wheel.name}: packaged offline board and portable skill passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]))

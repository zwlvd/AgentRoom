"""Build a local x64 Windows folder. Offline once two pinned, verified archives are cached."""

import hashlib
import io
import os
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agentroom import __version__, hub, skill

SDK = "1.0.3537.50"
PY = "3.13.11"


def fetch(url, file, checksum):
    file.parent.mkdir(parents=True, exist_ok=True)
    if not file.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            raw = response.read()
        if hashlib.sha256(raw).hexdigest() != checksum:
            raise ValueError("Unexpected download digest")
        file.write_bytes(raw)
    if hashlib.sha256(file.read_bytes()).hexdigest() != checksum:
        raise ValueError("Unexpected digest for " + file.name)
    return zipfile.ZipFile(file)


def icon(path):
    """Render AgentRoom's three tilted bars at native Windows icon scales."""

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload))

    def color(x, y):
        if max(abs(x) - 0.59, 0) ** 2 + max(abs(y) - 0.59, 0) ** 2 > 0.37**2:
            return 0, 0, 0, 0
        u, v = 0.883 * x - 0.469 * y, 0.469 * x + 0.883 * y
        for i in (-1, 0, 1):
            if (u - i * 0.34) ** 2 + max(abs(v) - (0.32 if i else 0.55), 0) ** 2 < 0.135**2:
                return 255, int(107 + v * 26), 56, 255
        return 31, 33, int(55 - 10 * y), 255

    sizes = (16, 24, 32, 48, 64, 128, 256)
    content = io.BytesIO()
    table = struct.pack("<HHH", 0, 1, len(sizes))
    for n in sizes:
        rows = bytearray()
        for j in range(n):
            rows.append(0)
            for i in range(n):
                px = [
                    color((2 * i + dx) / n - 1, (2 * j + dy) / n - 1)
                    for dx in (0.5, 1.5)
                    for dy in (0.5, 1.5)
                ]
                rows.extend(sum(c) // 4 for c in zip(*px))
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")
        table += struct.pack(
            "<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), 6 + 16 * len(sizes) + content.tell()
        )
        content.write(png)
    path.write_bytes(table + content.getvalue())


def build():
    if os.name != "nt":
        raise SystemExit("Use 64-bit Windows with .NET Framework 4.8 build tools.")
    work = ROOT / ".local"
    out = ROOT / "app"
    engine = out / "engine"
    runtime = out / "runtime"
    ui = out / "ui"
    cache = work / "WebViewSDK"
    release = ROOT / "dist" / __version__
    for directory in (runtime, ui, engine / "agentroom", release, cache):
        directory.mkdir(parents=True, exist_ok=True)
    files = [out / "AgentRoom.exe", engine / "worker.py", ui / "index.html"]
    with fetch(
        f"https://www.python.org/ftp/python/{PY}/python-{PY}-embed-amd64.zip",
        work / f"python-{PY}-embed-amd64.zip",
        "1ec066fb61ba5e8c73e29e048cd07c26850f74585e3a116005135b31b8004890",
    ) as archive:
        archive.extractall(runtime)
        files.extend(runtime / name for name in archive.namelist())
    with fetch(
        f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{SDK}/microsoft.web.webview2.{SDK}.nupkg",
        cache / f"Microsoft.Web.WebView2.{SDK}.zip",
        "5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa",
    ) as archive:
        for name in (
            "lib/net462/Microsoft.Web.WebView2.Core.dll",
            "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
            "runtimes/win-x64/native/WebView2Loader.dll",
            "LICENSE.txt",
            "NOTICE.txt",
        ):
            (out / Path(name).name).write_bytes(archive.read(name))
            files.append(out / Path(name).name)
    for module in (*skill.MODULES, "board_view", "hub"):
        files.append(engine / "agentroom" / (module + ".py"))
        shutil.copyfile(ROOT / "agentroom" / (module + ".py"), engine / "agentroom" / (module + ".py"))
    shutil.copyfile(ROOT / "windows/worker.py", engine / "worker.py")
    (ui / "index.html").write_text(hub.shell(), encoding="utf-8")
    logo = cache / "AgentRoom.ico"
    icon(logo)
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/t:winexe",
            "/platform:x64",
            "/optimize+",
            "/codepage:65001",
            "/r:System.Windows.Forms.dll",
            "/r:System.Drawing.dll",
            "/r:System.Web.Extensions.dll",
            "/r:System.Net.Http.dll",
            "/r:Microsoft.Web.WebView2.WinForms.dll",
            "/r:Microsoft.Web.WebView2.Core.dll",
            "/win32icon:" + str(logo),
            "/win32manifest:" + str(ROOT / "windows/AgentRoom.manifest"),
            "/out:AgentRoom.exe",
            ROOT / "windows/AgentRoom.cs",
        ],
        cwd=out,
        timeout=40,
        check=True,
    )
    package = release / f"AgentRoom-{__version__}-Windows-x64.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as z:
        # Only program files belong in the redistributable. Never include the local catalog.
        for file in sorted(files):
            z.write(file, Path("AgentRoom") / file.relative_to(out))
    print(package)


if __name__ == "__main__":
    build()

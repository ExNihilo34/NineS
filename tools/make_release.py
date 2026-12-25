"""Release helper (2.0.0): writes docs/RELEASE_MANIFEST.json, and can lay a release out as a version folder.

    python tools/make_release.py manifest             rewrite docs/RELEASE_MANIFEST.json from the files git tracks
    python tools/make_release.py check                exit 1 when the manifest does not match the files
    python tools/make_release.py folder <parent>      copy the tracked files to <parent>/NineS_v<VERSION>
    python tools/make_release.py zip <folder>         zip the tracked files as <folder>/NineS_v<VERSION>_release_<date>.zip

Only files git tracks are listed, copied or zipped, so keys, travel data and logs can never get into a release.
Standard library only (git itself must be on the PATH).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "docs/RELEASE_MANIFEST.json"


def version() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def tracked() -> list:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True, check=True).stdout.decode("utf-8")
    return sorted(n for n in out.split("\0") if n and n != MANIFEST and (ROOT / n).is_file())


def other_endings() -> list:
    """Files whose line ends on this PC are not the ones a fresh copy from git gets: their checksum would be wrong there."""
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--eol"], capture_output=True, check=True).stdout.decode("utf-8")
    rows = [line.split("\t", 1) for line in out.splitlines() if "\t" in line]
    return [name for how, name in rows if ("eol=lf" in how and ("w/crlf" in how or "w/mixed" in how)) or ("eol=crlf" in how and "w/lf" in how)]


def build() -> dict:
    wrong = other_endings()
    if wrong:
        raise SystemExit("These files have other line ends than git gives out: " + ", ".join(wrong))
    files = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in tracked()}
    return {"agent": "NineS", "version": version(), "package": "nines", "files": files}


def manifest() -> str:
    data = build()
    (ROOT / MANIFEST).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    return f"{MANIFEST}: {len(data['files'])} files, version {data['version']}"


def check() -> str:
    want = build()
    have = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    if have.get("version") != want["version"] or have.get("files") != want["files"]:
        diff = sorted(set(want["files"].items()) ^ set((have.get("files") or {}).items()))
        raise SystemExit(f"{MANIFEST} is out of date ({len(diff)} entries differ, e.g. {diff[:3]}). "
                         "Run: python tools/make_release.py manifest")
    return f"{MANIFEST} matches {len(want['files'])} files."


def folder(parent: str) -> str:
    check()
    dest = Path(parent) / f"NineS_v{version()}"
    if dest.exists():
        raise SystemExit(f"{dest} already exists; nothing was copied.")
    for name in tracked() + [MANIFEST]:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return str(dest)


def zip_release(where: str) -> str:
    check()
    out = Path(where) / f"NineS_v{version()}_release_{time.strftime('%Y-%m-%d')}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in tracked() + [MANIFEST]:
            z.write(ROOT / name, f"NineS_v{version()}/{name}")
    return str(out)


def main(argv: list) -> int:
    if len(argv) >= 2 and argv[1] == "manifest":
        print(manifest())
    elif len(argv) >= 2 and argv[1] == "check":
        print(check())
    elif len(argv) == 3 and argv[1] == "folder":
        print(folder(argv[2]))
    elif len(argv) == 3 and argv[1] == "zip":
        print(zip_release(argv[2]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

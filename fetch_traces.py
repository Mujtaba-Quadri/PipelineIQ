"""Fetch and verify the complete pinned WfCommons Pegasus archive."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

BASE = Path(".local")
SHA = "b84cba5e61e7ad7cad5d11cf8eaef99204f91739"


def main():
    root = BASE / "traces"
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    manifest = BASE / "tree.json"
    if not manifest.exists():
        url = f"https://api.github.com/repos/wfcommons/pegasus-instances/git/trees/{SHA}?recursive=1"
        with urllib.request.urlopen(url, timeout=90) as response:
            manifest.write_bytes(response.read())
    tree = json.loads(manifest.read_text(encoding="utf-8-sig"))
    files = [f for f in tree["tree"] if f["path"].endswith(".json")]
    if tree["truncated"] or tree["sha"] != SHA or len(files) != 135:
        raise ValueError("Unexpected archive manifest. Check .local/tree.json.")
    for entry in files:
        target = root / entry["path"]
        if not target.resolve().is_relative_to(root):
            raise ValueError("Invalid archive path")
        target.parent.mkdir(parents=True, exist_ok=True)
    archive = BASE / "pegasus.zip"
    if not zipfile.is_zipfile(archive):
        try:
            urllib.request.urlretrieve("https://codeload.github.com/wfcommons/pegasus-instances/zip/" + SHA, archive)
        except OSError:
            print("Archive unavailable. Fetching individual files.")
    source = zipfile.ZipFile(archive) if zipfile.is_zipfile(archive) else None

    def get(entry):
        name = entry["path"]
        target = root / name
        if source:
            data = source.read(f"pegasus-instances-{SHA}/{name}")
        else:
            url = f"https://raw.githubusercontent.com/wfcommons/pegasus-instances/{SHA}/{name}"
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read()
        blob = b"blob " + str(len(data)).encode() + b"\0" + data
        if hashlib.sha1(blob).hexdigest() != entry["sha"]:
            raise ValueError(f"Verification failed for {name}")
        target.write_bytes(data)

    try:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(get, files))
    finally:
        if source:
            source.close()
    print("Verified", len(files), "files,", sum(f["size"] for f in files), "bytes")


if __name__ == "__main__":
    main()

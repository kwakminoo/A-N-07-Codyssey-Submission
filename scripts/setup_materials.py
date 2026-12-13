import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def setup(root=ROOT):
    source = next(root.glob("A-N-07_*하네스까지"))
    manifest_path = root / "docs/provided_manifest.json"
    hashes = {}
    copies = []
    for original in sorted(source.rglob("*")):
        if not original.is_file():
            continue
        relative = original.relative_to(source).as_posix()
        target_name = "docs/PROVIDED_README.md" if relative == "README.md" else relative
        content = original.read_bytes()
        target = root / target_name
        if target.exists() and target.read_bytes() != content:
            raise ValueError(f"Refusing to overwrite changed material: {target_name}")
        copies.append((target, content))
        hashes[target_name] = hashlib.sha256(content).hexdigest()
    manifest = {"source_directory": source.name, "files": hashes}
    content = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    if manifest_path.exists() and manifest_path.read_text(encoding="utf-8") != content:
        raise ValueError("Provided material baseline changed; investigate, do not rebaseline")
    for target, data in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    manifest_path.write_text(content, encoding="utf-8", newline="\n")
    print(f"Copied and SHA-256 verified {len(hashes)} provided files")


if __name__ == "__main__":
    setup()

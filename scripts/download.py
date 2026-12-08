import hashlib
import json
import sys
from pathlib import Path
from urllib.request import urlopen

TAG = "v3.13.6"
REPOSITORY = "https://github.com/prometheus/prometheus"
RAW_URL = "https://raw.githubusercontent.com/prometheus/prometheus"
PAGES = (
    "basics.md",
    "operators.md",
    "functions.md",
    "examples.md",
    "api.md",
    "remote_read_api.md",
)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 download.py OUTPUT_DIR")

    output_dir = Path(sys.argv[1]) / "prometheus" / TAG
    downloads = {}
    documents = []

    for filename in PAGES:
        source_path = f"docs/querying/{filename}"
        with urlopen(f"{RAW_URL}/{TAG}/{source_path}", timeout=30) as response:
            content = response.read()

        if not content.strip():
            raise ValueError(f"Empty document: {source_path}")

        downloads[filename] = content
        documents.append({
            "file": filename,
            "url": f"{REPOSITORY}/blob/{TAG}/{source_path}",
            "sha256": hashlib.sha256(content).hexdigest(),
        })

    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, content in downloads.items():
        (output_dir / filename).write_bytes(content)

    manifest = {"source": "prometheus", "version": TAG, "documents": documents}
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Saved {len(documents)} documents and manifest to {output_dir}")


if __name__ == "__main__":
    main()

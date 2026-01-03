#!/usr/bin/env python3
import json
from pathlib import Path
from collections import defaultdict

IN_FILE = "classified.jsonl"
OUT_FILE = "archives_grouped.json"

def main():
    archives = defaultdict(list)

    for line in Path(IN_FILE).read_text().splitlines():
        entry = json.loads(line)
        if entry["label"] == "REVIEW_ARCHIVE":
            path = Path(entry["path"])
            base = path.name.split(".part")[0]
            archives[base].append(entry["path"])

    grouped = [
        {"archive": k, "parts": v}
        for k, v in archives.items()
    ]

    Path(OUT_FILE).write_text(json.dumps(grouped, indent=2))
    print(f"Grouped {len(grouped)} multi-part archives")

if __name__ == "__main__":
    main()

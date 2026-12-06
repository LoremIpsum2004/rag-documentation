import argparse
import json
import re
from pathlib import Path

HEADING = re.compile(r"^ {0,3}(#{2,3})[ \t]+(.+)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def split_markdown(lines):
    start = 0
    if lines and lines[0].strip() == "---":
        start = next(i + 1 for i, line in enumerate(lines[1:], 1)
                     if line.strip() == "---")

    headings = []
    section_start = start
    fence = None

    for i in range(start, len(lines)):
        line = lines[i]
        marker = FENCE.match(line)
        if fence is not None:
            if (
                marker
                and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue

        heading = HEADING.match(line)
        if heading:
            yield headings, section_start, i
            level = len(heading[1])
            headings = [(depth, title) for depth, title in headings if depth < level]
            headings.append((level, heading[2].strip()))
            section_start = i + 1

    yield headings, section_start, len(lines)

def split_long_section(lines, start, end, target=1800):
    part_start = start
    last_boundary = None
    size = 0
    fence = None

    for i in range(start, end):
        line = lines[i]
        marker = FENCE.match(line)

        if fence is not None:
            if (
                marker
                and marker[1][0] == fence[0]
                and len(marker[1]) >= len(fence)
                and not marker[2].strip()
            ):
                fence = None
        elif marker:
            fence = marker[1]
        elif (
            not line.strip()
            and i + 1 < end
            and lines[i + 1].strip()
            and not lines[i + 1].startswith(("    ", "\t"))
        ):
            last_boundary = i + 1

        size += len(line) + 1
        if size > target and last_boundary is not None:
            yield part_start, last_boundary
            part_start = last_boundary
            size = sum(len(item) + 1 for item in lines[part_start:i + 1])
            last_boundary = None

    yield part_start, end

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("markdown", type=Path)
    path = parser.parse_args().markdown

    manifest = json.loads(path.with_name("manifest.json").read_text(encoding="utf-8"))
    source = next(item for item in manifest["documents"] if item["file"] == path.name)
    lines = path.read_text(encoding="utf-8").splitlines()

    parts = (
        (headings, part_start, part_end)
        for headings, section_start, section_end in split_markdown(lines)
        for part_start, part_end in split_long_section(lines, section_start, section_end)
    )

    for headings, start, end in parts:
        while start < end and not lines[start].strip():
            start += 1
        while start < end and not lines[end - 1].strip():
            end -= 1
        if start == end:
            continue

        print(json.dumps({
            "file": path.name,
            "version": manifest["version"],
            "headings": [title for _, title in headings],
            "url": f"{source['url']}#L{start + 1}-L{end}",
            "text": "\n".join(lines[start:end]),
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()

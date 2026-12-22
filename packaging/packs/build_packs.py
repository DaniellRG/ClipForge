"""Build the downloadable content packs from sources fetched by hand (see README.md).

Usage:
    python packaging/packs/build_packs.py <openmoji-618x618-color.zip> <openmoji.json> <fonts_dir> <out_dir>

`fonts_dir` holds the .ttf files plus their licence texts named `<family>-OFL.txt` / `<family>-LICENSE.txt`.
Writes one zip per pack into `out_dir` and prints the catalog fields (size_bytes, sha256) for each.
Nothing is downloaded here.
"""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

OPENMOJI_LICENSE = """OpenMoji - the open-source emoji and icon project. https://openmoji.org
Licensed under the Creative Commons Attribution-ShareAlike 4.0 International License (CC BY-SA 4.0).
https://creativecommons.org/licenses/by-sa/4.0/
These images are unmodified 618x618 colour PNGs from the OpenMoji 17.0.0 release, renamed after their
annotations. Attribution when used: "OpenMoji".
"""

# (group, subgroup) pairs per pack; subgroup None takes the whole group.
PACKS = {
    "openmoji-stickers": [("smileys-emotion", None), ("people-body", "hand-fingers-open"),
                          ("people-body", "hand-fingers-partial"), ("people-body", "hand-single-finger"),
                          ("people-body", "hand-fingers-closed"), ("people-body", "hands"),
                          ("activities", "event"), ("activities", "award-medal"), ("travel-places", "sky-weather")],
    "shapes-arrows": [("symbols", "arrow"), ("symbols", "geometric"), ("symbols", "other-symbol"),
                      ("symbols", "punctuation"), ("symbols", "warning"), ("symbols", "av-symbol"),
                      ("extras-openmoji", "ui-element")],
}
MAX_ENTRIES = 480          # the app accepts at most 500 entries per pack


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:80] or "emoji"


def pick(emojis, rules):
    chosen = []
    for e in emojis:
        if e.get("skintone"):
            continue
        if any(e["group"] == g and (s is None or e["subgroups"] == s) for g, s in rules):
            chosen.append(e)
    return chosen[:MAX_ENTRIES]


def write_zip(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members:
            z.writestr(name, data)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(openmoji_zip, openmoji_json, fonts_dir, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    emojis = json.loads(Path(openmoji_json).read_text(encoding="utf-8"))
    results = {}
    with zipfile.ZipFile(openmoji_zip) as src:
        available = {Path(n).name.upper(): n for n in src.namelist() if n.lower().endswith(".png")}
        for pid, rules in PACKS.items():
            members, used = [], set()
            for e in pick(emojis, rules):
                member = available.get(f"{e['hexcode'].upper()}.PNG")
                if not member:
                    continue
                name, n = slug(e["annotation"]), 2
                while name in used:
                    name, n = f"{slug(e['annotation'])}-{n}", n + 1
                used.add(name)
                members.append((f"{name}.png", src.read(member)))
            members.append(("LICENSE.txt", OPENMOJI_LICENSE.encode()))
            path = out_dir / f"{pid}.zip"
            write_zip(path, members)
            results[pid] = (path, len(members) - 1)
    fonts = sorted(Path(fonts_dir).glob("*.ttf"))
    licences = sorted(Path(fonts_dir).glob("*.txt"))
    path = out_dir / "google-fonts-display.zip"
    write_zip(path, [(f.name, f.read_bytes()) for f in fonts] + [(f.name, f.read_bytes()) for f in licences])
    results["google-fonts-display"] = (path, len(fonts))
    for pid, (path, items) in results.items():
        print(json.dumps({"id": pid, "items": items, "size_bytes": path.stat().st_size, "sha256": digest(path)}))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])

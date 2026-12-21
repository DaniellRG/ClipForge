"""Batch file-presence checks for the media library."""
import os
from collections import defaultdict


def files_exist(paths):
    """Check asset paths with one directory scan per parent, preserving immediate deletion detection."""
    paths = list(paths)
    result = [False] * len(paths)
    grouped = defaultdict(list)
    for index, raw_path in enumerate(paths):
        if not raw_path:
            continue
        absolute = os.path.abspath(os.fspath(raw_path))
        parent, name = os.path.split(absolute)
        grouped[parent].append((index, os.path.normcase(name)))

    for parent, items in grouped.items():
        present = set()
        try:
            with os.scandir(parent) as entries:
                for entry in entries:
                    try:
                        if entry.is_file(follow_symlinks=True):
                            present.add(os.path.normcase(entry.name))
                    except OSError:
                        continue
        except OSError:
            continue
        for index, name in items:
            result[index] = name in present
    return result

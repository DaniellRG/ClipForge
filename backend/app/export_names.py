"""File names for exported videos, taken from what the user typed in the export dialog."""
import re

MAX_LEN = 200          # longest name accepted from the dialog
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def validate(value):
    """None when absent; else the raw string. Raises ValueError (Spanish) for anything that is not a short string."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("El nombre del archivo tiene que ser un texto.")
    if len(value) > MAX_LEN:
        raise ValueError(f"El nombre del archivo es muy largo (máximo {MAX_LEN} caracteres).")
    return value


def clean(value):
    """A name safe on Windows, macOS and Linux, without folders or extension; '' when nothing usable is left."""
    s = re.sub(r"\.mp4\s*$", "", value or "", flags=re.I)
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", s)      # path separators and characters Windows forbids
    s = re.sub(r"\s+", " ", s).strip().strip(".").strip()
    s = s[:120].rstrip(" .")
    if s.split(".")[0].upper() in _RESERVED:
        s += "_"
    return s


def reserve(folder, stem):
    """Claim `stem.mp4` (or `stem (2).mp4`, `stem (3).mp4`…) in `folder` by creating it empty and exclusively,
    so an export still rendering keeps its name and a second one never gets the same file.
    The caller replaces it with the finished video, or deletes it if the export fails."""
    n = 1
    while True:
        name = f"{stem}.mp4" if n == 1 else f"{stem} ({n}).mp4"
        try:
            with open(folder / name, "x"):
                return name
        except FileExistsError:
            n += 1

"""Downloadable content packs (stickers, fonts, GIFs) hosted on this repository's GitHub Releases.

The catalog is embedded below (an identical copy lives in packaging/packs/catalog.json; a test keeps them in
sync) so it works inside the PyInstaller build without extra data files. A pack is a flat zip that is
downloaded as a job, verified against the catalog's SHA-256, extracted with strict checks into a temporary
folder and then moved into <storage>/packs/<id>/ in one rename. The client never supplies a URL.
"""
import base64
import hashlib
import json
import re
import shutil
import stat
import threading
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import unquote

from flask import Blueprint, jsonify, request, send_file

from . import ingest, updates
from .config import IMPORTS, STORAGE
from .jobs import get_job, start_job

bp = Blueprint("packs", __name__)

PACKS = STORAGE / "packs"
TIMEOUT = 15
KIND_EXTS = {
    "stickers": {".png", ".webp", ".gif"},
    "fonts": {".ttf", ".otf"},
    "gifs": {".gif", ".webp"},
    "overlay": {".mp4", ".jpg"},   # generated loops meant for screen blending, plus their preview frame
}
# Licence/attribution texts travel inside every pack (CC BY-SA, OFL and Apache require it); they are never items.
DOC_EXTS = {".txt"}
MIME = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".ttf": "font/ttf", ".otf": "font/otf",
        ".mp4": "video/mp4", ".jpg": "image/jpeg"}
PREVIEW_PREFIX = "data:image/jpeg;base64,"
MAX_PREVIEW_BYTES = 8 * 1024
LOOP_MARK = "_loop_"    # imported overlay files carry it so the renderer and the editor loop them (timeline_render.is_looping_asset)
MAX_ZIP_BYTES = 200 * 1024 * 1024
MAX_ENTRIES = 500
MAX_ENTRY_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
MANIFEST = "pack.json"
RELEASE_PREFIX = updates.REPO_DOWNLOAD_PREFIX
SHA_RE = re.compile(r"[0-9a-f]{64}")
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}

_LOCK = threading.RLock()            # install / delete / fonts rebuild
_DOWNLOAD_LOCK = threading.Lock()    # one pack download at a time, without holding the render job lock
_running = {}                        # pack id -> job id

# Keep identical to packaging/packs/catalog.json ("packs"); tests/test_packs.py compares them.
BUNDLED_CATALOG = [
    {
        "id": "openmoji-stickers",
        "kind": "stickers",
        "label": "Stickers OpenMoji",
        "size_bytes": 3166937,
        "sha256": "a171281ce3fb032f5a03c2af08e6b0b7e4d77689ebcf2e85773cb75ffba01e45",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/openmoji-stickers.zip",
        "license": "CC BY-SA 4.0",
        "attribution": "OpenMoji",
        "items_preview": [
            "Caras",
            "Gestos",
            "Corazones",
            "Fuego",
            "Estrellas"
        ]
    },
    {
        "id": "google-fonts-display",
        "kind": "fonts",
        "label": "Tipografías para títulos",
        "size_bytes": 663677,
        "sha256": "616c3a8e68afebfba06a4763ae872ac26498be50e7cb85d50a7f41eafbfa8bf7",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/google-fonts-display.zip",
        "license": "SIL OFL 1.1",
        "attribution": "Google Fonts",
        "items_preview": [
            "Anton",
            "Bebas Neue",
            "Montserrat ExtraBold",
            "Poppins Black",
            "Bangers",
            "Permanent Marker",
            "Pacifico",
            "Luckiest Guy"
        ]
    },
    {
        "id": "shapes-arrows",
        "kind": "stickers",
        "label": "Formas y flechas",
        "size_bytes": 1028883,
        "sha256": "d551b975a360a08975e3ca61acad3296df4f7b7ca6bd0aed3ef73561edf97352",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-1/shapes-arrows.zip",
        "license": "CC BY-SA 4.0",
        "attribution": "OpenMoji",
        "items_preview": [
            "Flechas",
            "Formas",
            "Señales",
            "Símbolos",
            "Botones"
        ]
    },
    {
        "id": "overlay-nieve",
        "kind": "overlay",
        "label": "Nieve",
        "category": "Clima",
        "size_bytes": 223507,
        "sha256": "1024d6743cceea40c795acb77438acfffe142f146abfb20d6907052cbb9faa2a",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-nieve.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-lluvia",
        "kind": "overlay",
        "label": "Lluvia",
        "category": "Clima",
        "size_bytes": 396270,
        "sha256": "c85e5aad0ee7846afef4e88e7a9589141acd36c9f4d6b71622ff5ef74a8f6c0d",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-lluvia.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-humo",
        "kind": "overlay",
        "label": "Humo y niebla",
        "category": "Clima",
        "size_bytes": 186803,
        "sha256": "08c839e8d9541b9ebbf305fc75fc594eb8038bfdc738af6d2994fb00cd72f1d0",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-humo.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-bokeh",
        "kind": "overlay",
        "label": "Destellos bokeh",
        "category": "Luz",
        "size_bytes": 152723,
        "sha256": "174a67cd5fa36194687a030afdaace219999ec968522a808250341de453643d6",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-bokeh.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-luz-pelicula",
        "kind": "overlay",
        "label": "Luces de película",
        "category": "Luz",
        "size_bytes": 300155,
        "sha256": "bddcd35b36c79c027eba0e58e72e4ce10f7bd036081abd3c81ddf44218f6a491",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-luz-pelicula.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-rayos",
        "kind": "overlay",
        "label": "Rayos de luz",
        "category": "Luz",
        "size_bytes": 185788,
        "sha256": "1c85b39e01ee73578814955b8a3a2318f1b226fde7e8be15229afae19dd90731",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-rayos.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-particulas",
        "kind": "overlay",
        "label": "Partículas brillantes",
        "category": "Luz",
        "size_bytes": 84771,
        "sha256": "8948448502bcf0b951c43341e5fa3786f768f0e5d2463009bb03ba58fcec297b",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-particulas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-polvo-rayas",
        "kind": "overlay",
        "label": "Polvo y rayas",
        "category": "Retro",
        "size_bytes": 65959,
        "sha256": "a91246c1b141a275c55922cbfd551a7abbbbe4f51c7044868ce6680bf6f54e44",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-polvo-rayas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgICAkICQsLCwsLCw0MDQ0NDQ0NDQ0NDQ0ODg4REREODg4NDQ4OEBARERITEhERERETExQUFBgYFxccHB0iIin/xACKAAACAwEBAQAAAAAAAAAAAAAAAwECBAUGBwEBAQEBAQEBAAAAAAAAAAAAAAECAwQFBhAAAgIBAgMFBgYBBQEBAAAAAAERAgMSBCExQVFhBYEisXHBMxOCkTLRI2JSoeHCFRRC8XIRAQEBAQACAQQCAwEBAAAAAAARAQIDIRJBMQRhMpGx8HFRE//AABEIAMAAwAMBIgACEQADEQD/2gAMAwEAAhEDEQA/APfyEi5CT5MfqjJCRchIgZISLkJ7RAyQkrZ11PTMdJ5lZEDJCRchIgZISLkJEDJCRchJIGyRIuQkQMkJFyElgZISLkJJAyQkXISIHK0NOE4fJ8mFr6rNwlLmFyXchMhJYhchIuSNRuBshKF6iNQhTZCRcsNQhTJIkXISIUyQlC9QSIU2QkVISIGyEitQahCmyiJFyGoQpkkyKkNQhTZCRUhIhTZCRUhIgbISKkNQgXISLkJOkZXkJKSRIimyAuSJEQ2QFyRIgZISUkJEF5JkXISIGBIqSZEDJIkpJEiKbISKkJEQ2QkW2RIgb0kJFyRIgbJElJCRAqQkXqIk6RDZCRWoJEDZCRchIgZISLkJEKZISLkJEDJCRcgIGSTIuSZJFXkiSoCC8kSVkiSwXkJFyEiIZJElJCRAyQkXqIkQqkhIqQk6RKbISKkJEKbJEi5CRCmyEipCRCmSTIqSZED6umm2pWduGhpwk546lHHhy5FZKJkomhhYhDVUxuqoA3SGklUkqxrqKsazUVIkgrJrEXkJFyRJYU2QkXJEiFLkJFSEnSMmagkXISIGyElLOvDTPJTMc+vLp2FZEDZCRUhIgbJMiZLJkinpjaiKmihjpcPrU01oUxo20oebvqOmYV9Mh4zaqEOhy+bUxzbUE3r6V5nQvUx5V6a+Z246rHWMNhTG3ENno5Y0SRJRsiTpGTNQSLkiRAqQkpISdYlXkJFyEiFMkJFyTIhTJCRchIhTC6YiS6ZncGqjNWMw0Zrx2OPeN46eI6FDm4rHRx2PD5XbPs0ohgmQ2cGfqz5EYM35V5m3LY5+a3pXmejxr0w5DLZjsljLZnu5xx1DZElGysnWMmSRIvUGo1BSSJFyRJ0jJskyKkJEDZCRUhIgZJMipCSQpskpiZOXu9+1NMT99/hX9SRnvyZ48uu+rpPi0vM10ueAbb4ty+/ibNrv8+2fB6q9a24ry7DPXFcefy8vvmZ/2voOO5vplPNbTfY9zWaPj1q/zL/TvOlXKePyeJ7uO83Lm3HcWUh5TlrMVvuFVNtpJc2+CRw/+Lp8mvJlMWa/pr5nC3Pj2Cjax1tl716a/i+L/Az/APOVtWmvG6p6uKtqjj7kenjw7mfZ5uvyfFZ88/39urexntYp9auSqtVqyfVC3Y9PPK2rtlZF6iJOkZNkiRchIgVISLkVlzVxLi+PRdTpGd3Ocu+mmQk4mTcZMnWF2IyWz48T9WWtH32SftM15t/KzN9c3P6emkJORi3lklLV69q5/jyZ0KZa5FNXPtLnt248vPf2/r6nyTIqTHn3UJ1o5fb2e4u5F77zjLo3e5hfTpz/APT7O79TmEgYfP773vbqAJAjCaXvjsrUbrZcmjt4fGbJRlpP8q/o/gzhgNzNdOPJ34/47P19Ho7+N40vRS9n/KKr4s4u53ufdv8Act6elFwqvLq+9mYCZzmL35vJ5PW76/8AM9KjbfLx/f7UUGtN0xrvt7UVyW224tt7dtX+avxXedyuRXqrJymeddWm01DXNPox2DcrA4s/S+18u9Fx6PD5fh637f4dyRl743WirTS0ou9Tetzzjpw4QZVaVKcomTce42SJFyZM26VOFOL7eiG+meu84y7rmYfG8G4rFf279a3aX4PkyMmWtZvkul32aPDFlW1phNwpccYS6vu7xuX6vk9efvv+Xt2d34q7TTBKXW/V/wD5XT38zittuXxb6kAMyOW7W3abzJtb8ONH+anxXYz1ePJXJVXo5T5NHhzpeH73/rX03+XZ8f4v+y+JNxrjqPVu1nztZ+ZUlNNJqGnxT7QMO33QBg3PiWDbt1+ZbsrEL3v/AOmGnjXH14eH8bS/8pFms/LHdATg3GLcV1Y7T29q966DyNIFZstMFHe7hL8X3LvG2da1drNJLi2+SPJb7ePd5OHClfyr/c+9/wCC5lZ62YNzv824tzdK9K1ft7WKw7zPgc1u+9NzV+T+BmA3HG69TtvE8OdRd/Tv2N+l+5/BnUvlpjx47661h2atqS5NcUzwQ6/ycX3+1E+LXz12t54vqdlhepudWW3GW+bU833s4V72yW1Ws7PtbkoBcyM7tdjw7xbLsrKlm8mHrV8699X8OR7Gu8xWqrVlpqVEfqfNjreG776NvpZH+3Z8H/R/o+vYN3fo7+L8jvjJfX7+j1uTcWvwXpX+TOSBz3da663rbvt4MtW96TptaupOtobU1fOrjmn1RUDq8oLaLaVfTbS26q0PTKUtTymHyKltdtOjVbSm7KsvTL4NxymFzAqAABs2++z7ZRS01/rZSvLs8i+bxLc5lpdlRdVRaZ975mEgkwugAAqGYsuTDZWpZ1a6r49qO1j8aen9zFL7auJ8nJwQJK1nW437vf5d16X6af1XX3vr7DAAFTfYAAAB1/lYvv8AahI6/wArF9/tQCQAAAAJA6O28Tz7eunhkr0Vple59ncXz+LZ8tdNUsXa6y7fi+XkcsgkxfloAAKgAAAAAtWtr2VapttpJLi23ySAqBa9LY7WperrardbVahprg012oqAAABDbZFbFSn06J1dm7pPXbVHCzmIrHCEubFASFQAAAEkAADr/Kxff7UJHX+Vi+/2oBIAAAAAAAAAf//Z"
    },
    {
        "id": "overlay-vhs",
        "kind": "overlay",
        "label": "Líneas VHS",
        "category": "Retro",
        "size_bytes": 126520,
        "sha256": "994fa9858cf5b4f88be65001c252f22b85b3d077f00d65d0b3d891f799714e51",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-vhs.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-falla",
        "kind": "overlay",
        "label": "Falla digital",
        "category": "Falla",
        "size_bytes": 24916,
        "sha256": "971447e6bf25b3aa961fb715b2f2a05a12c5305a95ff6e00d4371ae3c74b007d",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-falla.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgICAkICQsLCwsLCw0MDQ0NDQ0NDQ0NDQ0ODg4REREODg4NDQ4OEBARERITEhERERETExQUFBgYFxccHB0iIin/xACdAAEBAAMBAQEAAAAAAAAAAAAAAwUEAQYCBwEBAAMBAQEAAAAAAAAAAAAAAAECAwQFBhAAAQMCAQkECAUCBwEAAAAAAAERAgMEkiEV0QVi4VNRQTESYSKicYETwVKhsZEyQyPSY3LwwiSyFPFCMxEAAQMCAwYFAwUBAAAAAAAAAAECEQORE1FSEhQhBGHRMVNiQZIy4cFDQrGhcfH/wAARCADAAMADASIAAhEAAxEA/9oADAMBAAIRAxEAPwD37hyThzyIPqirhyThxAKuHJOHEAq4ck4cQCrhyThxAKuHJOHEAq4ck4cQCrhyThxAKuHJOHEAq4ck4cQCrhyThxAKuHJOHEAm4cm4cvBBRw5Nw4gFHDk3DiAUcOTcOIBRw5Nw4gFHDk3DiAUcOTcOIBRw5Nw4gFHDk3DiAUcOTcOIBRw5Nw4gFHDk3DiAScOTcOaQVKOHJuHEAo4cm5WhSncT7kWdlXLk7AsIkrwQKqJ4nHDm7my52MW4ZsudjFuM8WlrbcpiM1IaThzdzZc7GLcM2XOxi3DFpa23GIzUhpOHN3NlzsYtwzZc7GLcMWlrbcYjNSGk4c3c2XOxi3DNlzsYtwxaWttxiU9SGk4c3c2XOxi3DNlzsYtwxaWttxiU9SGk4c3c2XOxi3DNlzsYtwxaWttxiU9SGk4c3c2XOxi3DNlzsYtwxaWttxiM1IaThzdzZc7GLcM2XOxi3DFpa23GIzUhpOHJrkVuQc0guScOTcOaQQUcOTcOIBRzI6rX/VJ/bL7GKctQuJ28+/BnZUy5UylKjNpjkTxVFQq9Npqpmh7MHmc73P8ATw7xne5/p4d55251fTc5cB/S56Y6eYzvc7GHeM73Oxh3jc6vpuMB/S56cHmM73Oxh3jO1zsYd43Or6bjAf0uenB5nO1zsYd4ztc7GHeNzq+m/wBhu7+lz0wPNZ2udjDvOZ2udjDvG51fTf7Dd39LnpgeZztc7GHeM7XOxh3jc6vpv9hu7+lz0wPMZ2udjDvGd7nYw7xudX03IwH9LnpweYzvc7GHeM73Oxh3jc6vpuMB/S5pTXzS9any5NZOr8w56kHaScOTcOaQRJRw5Nw4gSUcOTcOIElHDk3DiBJRzrknOuIBRz6cmh9IQoKHTiFEiULHyCvdHdIkET5KqhJSyEHycc4p8uWIPtzjnw5xyYBRw5Nw4gSTcOScOaQVKuHJOHEAq4c5Sh72pCDt3pJF+TqZvMc+PHCuklGqvsY1eYpUVRHu2Z8PH8GFcOZrMcuNHAukZjlxo4F0k7DsjLfuV8xLL2MK51zM5jlxo4V0n1mOXGjhXSMN2Q37lvMSy9jDopWJlk1JLjRwrpLx1LLjRwrpKOY7IunO8sv6iWXsYqMTZjAy0NTS4qYV0m1DVC8RMO853NfkbN5qgv70svYwiUzi0z0WaV4iYV0nF1SvETCuky2amX8F94oa/wCl7HmJQNeSHqJ6nXiphXSas9TS4scK6TVjX5GbuaoJ+9LL2PMyJKp6GWpJcaOFdJFdSS40cK6ToRjsjFed5ZP1EsvYwTnHM3mOfGjhXScXUkkRV98mTZXSX2FyI37lvM/pexhHOuTc45WDqJOHPhw5rskH24c+HDjZBaFRacoyjkWKoqL4obudr3i+jH+JjHDkwqZmbqdN/wBTWu/1EUymdr3i+jH+Izre8X0Y/wATFuHHHNSuBR8un8U7GVzre8X0Y6D6TWt7xfRj/ExDn2ikcepOBR8tnxTsZmOtLzi+jHQbMNZ3a/q+jHQYOKm3TkYvVc1LpQo+Wz4oegp6wul/U+kdBvQvbn5/pHQYKlIyNORw1HOzU3bSpR9DLIZNLy4+f6JoOLeXHz/RNBqopxVMNt+a3IwmaG2QpUvrn5/pHQY+prC6T9T0Y6D6qyMbVkdFNzs1DqVLQz4ofU9Z3afq+jHQa0taXnF9GOg1qimrJTuaq5qYLQo+Wz4ob661vOL6MdB8rrW8X9X0Y6DGqp8ua8epXAo+Wz4p2KOcc+HDiDUk4cm4c0gqUcOTcOIBRw5Nw4gFHDk3DiBJVz6RSDmLur9UeFJfXP4R0kQUfUSmkr/0z6TRO1UT2m1CR4BVWSuquvNcpu21/XtlyL3o9Yyyp7ORRzJMW84k8Wwn+yfoNOob9OqeZtL6ncxeC5esV/Mm7xMnCqcdSkd7HoqSiyhnEqnFqmLSsfM7hIoqqqIidqrkRDDBNNo26lU0KkzCXOv6EFVKcZVfFPLH8Vyr+Bpx17Ga+elKKc0l3m9jIdLKKp7HM7maUxtp+LmZnI15KfHvo1IpKKpJF6oTWR0taTJ9qp8uTc45pBUo4cm4cmAScOTclVrRpJlXL0TqXgqrkRJXgbLhzB1LipU6snJDVlXp0l81WMF8ZIi/crJzLzSIvBv4PTOHMRRvJIiOqTjzTt/HsUyEKsaiPFX+5KQpsyq1/hYu4cm5pV7pnjBcvPl6iVhCXvRiSp28uWRacO3/ANLy8NJiz6OGZ573rUWVOA6AUPqE505JKCrFU6oZqjrlURqsH2o6F0mDBCoil2VH0/pWOnsejnruCJ5ITku00U+Jhrm9r3a+eXl6QTJFPZ1XxU1TpCNRPYs+tUqcFXhknA+QdBYyNi2uJW8smWK/mj8U8TORqJNElFXRTzZsULlKCtJfKvNezxQlDoo1tjgvh/BnHOOSSTo6LkOuaQd0lHDk3NStdpDJHKvPomkhUgq56MSVMXR13QuIokf259YzVE/Bexf8ZBUqxi8qk0TxkqHhgFRV9zyXV3v+riZu71qsnhQdE6z6r/anT19phVVVV1yqvaqnAIgxVZNy0vKlrLJlgv5ofFOSnrKdSNSKTgrouVFQ8OZLV97/AMWfdn/85Ll2V+ZPiQqFmOg9UspL2yVfacCKkkRUyouVFQ6UN/E4DH3OsqFuvdT9yXKPYnrX/s0oa6y+ejk2ZZfqghSu00zoI0LilcR71OT806p606FwScJVqsKFNZzVkT8V8E8SkljFFlJUREyqq9iIeTvrxbupkyQj+VP8y+KkoklXLCHLm+rXMu1YR6Riv35qTo3degrxmviiq8V9i/A1gXgxlT1NtrKjXyTX3c+Sr5V9S/BTflUhFHWcUTmqox4cFdkuj1M9d62TLGhl/qKn+1F+6mDnOVRe9NVkvNVc+QWRIKKqqZfV2tq1lJIyValHrFe2PjFfh2Hso3lKcUkjqio6M2k/NjLatvvcS91UX9uS5F+RdC9eQWU8DelzD2JE8PafY9bUuJTyJ5U+prnQZqqqXc5XLK8TwYANTkAAAAAANy3vq9sjQk8flkjp7OXsPutrK6rJ3VkkU6pBO6/rXtNAEQhMrmAASQUpValGSThJYqnVPjzQzNPXapH9yk684qz+xXMECIklHKngb93rCrd+VfJD5U6+tepoAE+AVZAABAAAAAAAAABkbbWVe3j3clSPRJO6epeXgUr62r1Y92KJS5rF1l+K9nsMUCIQnaXMAAkgAAAAAAAAAAAAAAAAAAAAAAFEpVFR0hNUXqkVEwCYK+5q8OeFdA9zV4c8K6CJTNLgkCvuavDnhXQPc1eHPCugbSZpcEgfUoyh+ZFj60b7nySD/9k="
    },
    {
        "id": "overlay-confeti",
        "kind": "overlay",
        "label": "Confeti",
        "category": "Partículas",
        "size_bytes": 233294,
        "sha256": "1e649ea62989986e04664a1064c4fbc5fd845344fe12ecf36e0e826ae2194323",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-confeti.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-burbujas",
        "kind": "overlay",
        "label": "Burbujas",
        "category": "Partículas",
        "size_bytes": 437674,
        "sha256": "03eac1de3fedd7db5b4dc866ddc9f836a6ad4d8feeb2452f44fad79172deb4eb",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-burbujas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-corazones",
        "kind": "overlay",
        "label": "Corazones",
        "category": "Partículas",
        "size_bytes": 221713,
        "sha256": "00b562544681da4f4ad41c8fc421ffdb3a9205fa8a6a6e41ae802b0a855326eb",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-corazones.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-brasas",
        "kind": "overlay",
        "label": "Fuego y brasas",
        "category": "Partículas",
        "size_bytes": 222038,
        "sha256": "1d731b204df234e8b8c10e02e20b0410bd9b5eed7ab6f00c585eacc6cf50dda0",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-brasas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-estrellas",
        "kind": "overlay",
        "label": "Estrellas fugaces",
        "category": "Partículas",
        "size_bytes": 43208,
        "sha256": "6a90902820fb63b3b193e82558e42745477ac2c514cd32ccfe15bd0ecfea2fee",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-estrellas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-chispas",
        "kind": "overlay",
        "label": "Lluvia de chispas",
        "category": "Partículas",
        "size_bytes": 335266,
        "sha256": "07bab6e65ac980b1634154f13ea08e57d9c2e257950c190a2a8f1ad972488140",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-2/overlay-chispas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    }
]
CATALOG = BUNDLED_CATALOG   # tests swap this list


class PackError(ValueError):
    """A problem with a message that is safe to show to the user."""


# ---------- catalog ----------
def _find(pid):
    return next((p for p in CATALOG if p.get("id") == pid), None)


def is_catalog_url(url):
    """Only https://github.com/DaniellRG/ClipForge/releases/download/<tag>/<file> (redirects are checked on download)."""
    if not isinstance(url, str) or not updates._https_host(url, {"github.com"}) or not updates.is_allowed_download_url(url):
        return False
    path = unquote(updates._https_host(url, {"github.com"}).path)
    return len(path[len(RELEASE_PREFIX):].split("/")) == 2


def valid_preview(value):
    """A catalog preview is an inline JPEG of at most 8 KB; anything else is never exposed to the page."""
    if not isinstance(value, str) or not value.startswith(PREVIEW_PREFIX) or len(value) > MAX_PREVIEW_BYTES * 4 // 3 + 64:
        return False
    try:
        raw = base64.b64decode(value[len(PREVIEW_PREFIX):], validate=True)
    except (ValueError, TypeError):
        return False
    return 0 < len(raw) <= MAX_PREVIEW_BYTES and raw[:3] == b"\xff\xd8\xff"


def is_available(pack):
    """Listed packs whose hash is still "pending" (not yet published) cannot be downloaded."""
    return bool(SHA_RE.fullmatch(str(pack.get("sha256") or ""))) and is_catalog_url(pack.get("url"))


def _pack_dir(pid):
    return PACKS / pid


def _read_manifest(pid):
    try:
        data = json.loads((_pack_dir(pid) / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("id") == pid and isinstance(data.get("files"), list) else None


def installed_files(pid):
    """Names listed in the manifest that still exist on disk (empty when the pack is not installed)."""
    manifest = _read_manifest(pid)
    if not manifest:
        return []
    names = []
    for f in manifest["files"]:
        name = f.get("name") if isinstance(f, dict) else None
        if (isinstance(name, str) and _safe_name(name) and Path(name).suffix.lower() not in DOC_EXTS
                and (_pack_dir(pid) / name).is_file()):
            names.append(name)
    return names


def listing():
    out = []
    for pack in CATALOG:
        files = installed_files(pack["id"])
        size = pack.get("size_bytes")
        entry = {"id": pack["id"], "kind": pack["kind"], "label": pack["label"],
                 "size_bytes": size if isinstance(size, int) and not isinstance(size, bool) else None,
                 "license": pack.get("license", ""), "attribution": pack.get("attribution", ""),
                 "items_preview": list(pack.get("items_preview") or []),
                 "available": is_available(pack), "installed": bool(files)}
        if isinstance(pack.get("category"), str) and pack["category"]:
            entry["category"] = pack["category"]
        if valid_preview(pack.get("preview")):
            entry["preview"] = pack["preview"]
        if files:
            entry["items"] = [{"name": n, "url": f"/api/packs/{pack['id']}/files/{n}"} for n in files]
        out.append(entry)
    return out


# ---------- network ----------
def _redirect_handler():
    return updates._redirect_handler(updates.is_allowed_download_url)


def _real_open(url, timeout=TIMEOUT):
    if not is_catalog_url(url):
        raise RuntimeError("La descarga no viene de un sitio permitido.")
    opener = urllib.request.build_opener(_redirect_handler())
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "ClipForgeStudio-Packs"}), timeout=timeout)


_open = _real_open   # tests replace this


def _stream(resp, dest, upd):
    digest, done = hashlib.sha256(), 0
    total = int(resp.headers.get("Content-Length") or 0) or None
    with open(dest, "wb") as f:
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            done += len(chunk)
            if done > MAX_ZIP_BYTES:
                raise PackError("El pack es demasiado grande.")
            f.write(chunk)
            digest.update(chunk)
            upd(2 + 70 * min(1.0, done / total) if total else None, f"Descargando… {done / 1048576:.1f} MB")
    return digest.hexdigest()


# ---------- extraction ----------
def _safe_name(name):
    """A plain file name: no separators, no drive/stream colon, no leading dot, no control chars, no reserved device names."""
    if not isinstance(name, str) or not 0 < len(name) <= 120 or name == MANIFEST:
        return False
    if any(c in name for c in '/\\:*?"<>|') or any(ord(c) < 32 for c in name):
        return False
    if name != name.strip() or name.startswith(".") or name.endswith("."):
        return False
    return name.split(".")[0].upper() not in WINDOWS_RESERVED


def _extract(zip_path, kind, dest):
    exts = KIND_EXTS[kind]
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise PackError("El archivo del pack está dañado.") from e
    with z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(z.infolist()) > MAX_ENTRIES:
            raise PackError("El pack tiene demasiados archivos.")
        seen, files, total = set(), [], 0
        for info in infos:
            name = info.filename
            if not _safe_name(name):
                raise PackError(f"El pack trae una ruta no permitida: {name[:60]!r}.")
            if stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 0x1:
                raise PackError("El pack trae un archivo no permitido (enlace o cifrado).")
            if Path(name).suffix.lower() not in exts | DOC_EXTS:
                raise PackError(f"El pack trae un tipo de archivo no permitido ({Path(name).suffix or 'sin extensión'}).")
            if name.lower() in seen:
                raise PackError("El pack trae nombres repetidos.")
            seen.add(name.lower())
            if info.file_size > MAX_ENTRY_BYTES:
                raise PackError("El pack trae un archivo demasiado grande.")
            written = 0
            with z.open(info) as src, open(dest / name, "wb") as out:
                while True:
                    chunk = src.read(256 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    total += len(chunk)
                    if written > MAX_ENTRY_BYTES or total > MAX_TOTAL_BYTES:   # the declared sizes may lie
                        raise PackError("El pack trae un archivo demasiado grande.")
                    out.write(chunk)
            files.append({"name": name, "size": written})
    if not files:
        raise PackError("El pack está vacío.")
    return files


def _swap_dir(tmp, final):
    """Move tmp into place; an existing final is moved aside first and removed afterwards."""
    old = None
    if final.exists():
        old = final.with_name(f"{final.name}.old-{uuid.uuid4().hex[:8]}")
        final.rename(old)
    try:
        tmp.rename(final)
    except BaseException:
        if old:
            old.rename(final)
        raise
    if old:
        shutil.rmtree(old, ignore_errors=True)


def fonts_dir():
    """Folder with every installed font file (merged copy of all fonts packs), for the renderer's fontsdir."""
    return PACKS / "_fonts"


def _rebuild_fonts():
    tmp = PACKS / f".tmp-fonts-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True)
    try:
        for pack in CATALOG:
            if pack.get("kind") == "fonts":
                for name in installed_files(pack["id"]):
                    shutil.copyfile(_pack_dir(pack["id"]) / name, tmp / name)
        _swap_dir(tmp, fonts_dir())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def download(pack, upd):
    pid, kind = pack["id"], pack["kind"]
    if not is_available(pack):
        raise PackError("Este pack todavía no está disponible para descargar.")
    PACKS.mkdir(parents=True, exist_ok=True)
    work = PACKS / f".tmp-{pid}-{uuid.uuid4().hex[:8]}"
    work.mkdir()
    try:
        upd(1, f"Descargando {pack['label']}…")
        with _open(pack["url"]) as resp:
            actual = _stream(resp, work / "download.zip", upd)
        if actual != pack["sha256"]:
            raise PackError("La suma SHA-256 de la descarga no coincide con la publicada. Se descartó el archivo.")
        upd(75, "Instalando…")
        out = work / "files"
        out.mkdir()
        files = _extract(work / "download.zip", kind, out)
        (out / MANIFEST).write_text(json.dumps({
            "id": pid, "kind": kind, "label": pack["label"], "license": pack.get("license", ""),
            "attribution": pack.get("attribution", ""), "sha256": actual, "installed_at": int(time.time()), "files": files,
        }, ensure_ascii=False), encoding="utf-8")
        with _LOCK:
            _swap_dir(out, _pack_dir(pid))
            if kind == "fonts":
                _rebuild_fonts()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"pack": pid, "files": len(files)}


def remove(pid):
    with _LOCK:
        shutil.rmtree(_pack_dir(pid), ignore_errors=True)
        pack = _find(pid)
        if pack and pack.get("kind") == "fonts":
            PACKS.mkdir(parents=True, exist_ok=True)
            _rebuild_fonts()


# ---------- routes ----------
def _err(message, code=400):
    return jsonify({"error": message}), code


@bp.get("/api/packs")
def packs_list():
    """Overlay effects belong to the Effects tab (?kind=overlay); the default list keeps the Stickers tab as it was."""
    kind = request.args.get("kind")
    return jsonify({"packs": [p for p in listing() if (p["kind"] == kind if kind else p["kind"] != "overlay")]})


@bp.post("/api/packs/<pid>/download")
def packs_download(pid):
    pack = _find(pid)
    if not pack:
        return _err("Ese pack no está en la lista.", 404)
    if not is_available(pack):
        return _err("Este pack todavía no está disponible para descargar.", 409)
    with _LOCK:
        running = _running.get(pid) and get_job(_running[pid])
        if running and running["status"] in ("queued", "running"):
            return jsonify({"job_id": running["id"]})
        jid = start_job("pack", lambda upd: download(pack, upd), lock=_DOWNLOAD_LOCK)
        _running[pid] = jid
    return jsonify({"job_id": jid})


@bp.delete("/api/packs/<pid>")
def packs_delete(pid):
    if not _find(pid):
        return _err("Ese pack no está en la lista.", 404)
    remove(pid)
    return jsonify({"ok": True})


def _installed_item(pid, name):
    return _find(pid) is not None and name in installed_files(pid)


@bp.get("/api/packs/<pid>/files/<name>")
def packs_file(pid, name):
    if not _installed_item(pid, name):
        return _err("Ese archivo no existe.", 404)
    resp = send_file(_pack_dir(pid) / name, mimetype=MIME.get(Path(name).suffix.lower(), "application/octet-stream"), max_age=3600)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.post("/api/packs/<pid>/items/<name>/import")
def packs_import(pid, name):
    if not _installed_item(pid, name):
        return _err("Ese archivo no existe.", 404)
    if _find(pid)["kind"] == "fonts":
        return _err("Las tipografías no se agregan a la biblioteca: se usan desde el editor de texto.")
    IMPORTS.mkdir(parents=True, exist_ok=True)
    mark = LOOP_MARK if _find(pid)["kind"] == "overlay" else "_"
    dest = IMPORTS / f"pack_{pid}{mark}{uuid.uuid4().hex[:8]}{Path(name).suffix.lower()}"
    shutil.copyfile(_pack_dir(pid) / name, dest)     # register_asset owns (and may convert) the copy; the pack keeps its file
    try:
        result = ingest.register_asset(Path(name).stem, dest, "upload", None, lambda *a, **k: None)
    except Exception:
        dest.unlink(missing_ok=True)
        return _err("No pude agregar ese archivo a la biblioteca.", 422)
    return jsonify({"asset_id": result["asset_id"]})


def register(app):
    if bp.name not in app.blueprints:
        app.register_blueprint(bp)

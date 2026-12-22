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
        "preview": "data:image/jpeg;base64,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"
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
        "preview": "data:image/jpeg;base64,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"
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
    },
    {
        "id": "overlay-grano-fino",
        "kind": "overlay",
        "label": "Grano de película fino",
        "category": "Retro",
        "size_bytes": 1875256,
        "sha256": "23e82a527c06d4b5f286076e6c6a2eb295729d2a6b1c8706410044ca9ebd5dd7",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-grano-fino.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-grano-grueso",
        "kind": "overlay",
        "label": "Grano de película grueso",
        "category": "Retro",
        "size_bytes": 1254130,
        "sha256": "93e51b418e1d2cbdbe65209f6ec8ab7779b70dad53eb7f6f60db12f5c2d4dda4",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-grano-grueso.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgMDA4MDhAQEBAQEBMSExQUFBMTExMUFBQVFRUZGRkVFRUUFBUVGBgZGRscGxoaGRocHB4eHiQkIiIqKiszMz7/xACJAAADAQEBAQEAAAAAAAAAAAADAgQBBQAGBwEBAQEBAQEBAAAAAAAAAAAAAAECAwQFBhAAAgEDAgQEAwgCAwEBAQEAAQIRAAMhEjFBUWEicRMyBEKBkbGhUtFiwSPw4QXxFHKCM9KSEQEAAwACAgICAwEAAAAAAAAAARECMSEDElFBYdHw8cGh/8AAEQgAwADAAwEiAAIRAAMRAP/aAAwDAQACEQMRAD8A/SXAjpwoJ5rMUIMRx2p9ULy59a+U/TdwJPdEA9KwTJA+lBnTmRmnU7RvO9FEHxSNhtWKev5UNsHx+nypw3GRzilIcsCOA+01pYdvLrU54ZrTLHmaAs77fnWyCFznrsKU9SJnjyoRyY+lKBFieGOfGizxIAzAHKpTk7inIYDPP60JEBghseFZrjI3503DgCRx4UoBkMD9f2pSXBAedEZipPPmd4rGIjERz4z1pAO2SN9jSlto+lE1kf8ArbwoQIBBEnoaY9pE+MUoF0lcjOM0sn1zmmjUSQYk4B5UDGRmPvFWmYkUZnjO/KmJ9R+oFA0mPUPDnWNP3Y61GhYEYz15UgI4ivTqmSZj60PUVyKlK8oDGCeGI41kGYjTNLOJMdoiONYCdUjxk8OtdKZNhTwxypipGMc9XSh+mDOdxypZgnjQUM0YInkevMUmkz3Qp60MP3Ez+Vawgc4OT/eFDgftYAAd0f00OCOQIx1rxdsPtiKVzG2B9561Ug8TAPKfDxrfVmYEwOnjQ1Y68nP3UUggaiBBxA4+NKJlkyWJGfsrVIDdw6Ry60LuOdWGwf8ANLBHCcfTrQFLljkTH2UXUoHhiDvUcaRmZNEGnZgRjPjQmv6FEsN5zJ6da8xk6hty5UDVAGI686OQpBPqM7Dl1ocBkbkA70rNMc+NP5kgA9oG3WvAlDA0mRwz/TUpbZqO04616QfEffQ2xtJBpy0cZB38aUp5yQAQTt+VaYMEnH30AcJMA7GsiGjB+yiD7iQDilJ1yxIHT8qRWMEDjwrVznC9DSjgLUo2Ejrzr2oDBBB2PUUGROmZ4TwpiNl3J5b+FdE6GzLDnwO9BAkxgdTWrcOFaCBtPD51Q0Plc4g8hSkugdMnGcxiiz5e4BzsdxUqvBzONqOYuE6J2nPPlQn88GAOrByBIpzjAAJcfTwqfVDBhwGRSmGI0mJzHLpRBTphok/YOtYlxhgcfupE0rBaD0408AtMyOu8c/ClL08xVdmJNEJIWAMH4jQGI0/CTwjhTqqxLyMY6miN1zknfBA3NeUSJJETtxnlQvMG0SJk/lXrclhRf+DFlyNOk7fKtVRGDDRgDjQFYZMEkf3NYhYsMxHHlQHZwYnOPvnjSkpkiRWCHVh8U4POkVtJGBg786A4MFeIGMbGg8SZFEIBIVQRwJPE0IHtgk8wOtKIGU4K9uR6j9gpIE8I/uaGT8G351pm3yPA/lRVGgmT2gR9KSQx3MAQOdDVhEPMEYisDaZyQ33UQNQW1GBkY/xShgQZwRx5mmtkMZePHmaCdPdkx8PWt0hlUtyHWnE6gAI8ONBnQCDx+6igjD6hqn09KUsyI6upAYgRgeFBJA2+vGne5MYCxtHEfOg9uTJHKeNKI/KjSeWoRuPtrD/HBU/3pTsbaqpAmV24+NAldjIgZ6matJEiCASWGrj4eNZqIJPGscj1DM89wa0NqaQSDO52jrUob2xnHLmeppmuFhEjA/sVOQZ0iJ6fFTqCvHJ2A+3woo0hvVGMauBPWk1sFjVsdv3oTMTMkEzXlcgkyZoCs3YoAI59TTa/SOG8Hb7q8hlJ1QV+sdKQgqBkAkRHH50RqwIbiDt051rHUwhpilCkY+PYD96HAB/FzoqjzI7uM9o4eNI0jOeRn7KQFnIGSByr1zscgDY7/tRPsZnCkGMjEcB49aRyBAmSPp8qF3kwBxmOtYVYkHiwkUFKsrPIxB2O0UN23MYPpnhQwSDqXhzoc6oAH+aKe2AyRpEk4Y/YOte0rq09MdPGhAl09Wx2pyUCqoEMd34V0ph4aGJ2XHGY+VCnu7flTXZkFnD+FOWH/wCYUnx3B6RSlt6AZJb5caoFzURIACDCj96nXSB64x3c/ClWVDMskEb8vGqgrMVhhA1D7ppmAAJj/wDn5VMIYgST+/hW3DChYPP/AIqAobB1N6hOOfKvRpBkdu3UVOV0keEkcq1m1kQIPHxopyoXc5/v309tswZIPAUPSfjmJg86ZSuZUxwPEVFPpAA0mSdxy6UaNiD9OfIUqgATkEfWfypoYwu54cx0rIYIUMjuHxEUp7+5hwmRx8aJoKrJG4++kVGlcTPPjWbVpBSSoaIyTSDu1xPdzjJ5Vs6YI5ffNDeA+rBE4H71pKJIEmByjiOtCLT2jafvoymHlpbjipSc4G331oVNFsEE6jw3waGLk+onJzG9EYvINwQtBYajIJI+8DrVpI/krbh1aNJkgQR8X5UHXASZXEY5fnSt5lvSDymOXjQydMLhhOoE8aqQR2VknSqwYxv/AMUNX2nMDH6c1kIBp1AzxOw8KZRCk3AYiFPWtoJdOt4hZ2xt415sMoWSR6SOI50NgTcmR1Pw0w/jchDw47//ADQ/RGhmEEZ48fnWi4UlQZXiOBpAiwSW2bhx8OtM7MZ1A6Z+hoomoEhu0D8InFY5IJEyx3PD5UHWcduwgfnWTAhl478R0oLCNJAK63YZnhSnR5kKRpHH86nN03H3gHHypyhRmGeA+tRFiM73FYtMbdOlaxAJGkyefPpFIEOlQCJODzHSijSdQPaRtOw8KxJAi6tWzE/FVAQRhTJMg/ppFd2ETvv1q2BBhjvt+VeeZdaThcn1aeNedZIgDwFWEfFwpYjcYNcvZukEAAkEchO/jQSgGCMnAPDxqzR/xxqa5AEMIYHfmK65lmYc9wSxzPXnRLYVTPaZGJ4HkaMrqBpJkHA5Dx41N6HkjRiQDtXphyn4Kz9ukjPNpkdBQ1YyQBlhB/xRncKNEs0GVPCgWmUYfbf/AI61pPpuoGQDA5nc1iucmYnE0pzKgrC58f8ANC9JgjbeqpWYiBJwIM/ZWnUx0jPGBtQS/bpG06s71qag+mN8EV0pFS6WSCyggwCZ26RU4O5+WKZyoWA06Tt/eFMrnvYCBzH2Z4UpBVBAZwy4OlfHpQ9Qb1E9u0cf80ouawqBZ08uPjWeklTqAYQNqUGNwtqJMYjx6UjwYIBE5jh8q84KAoG1AZaNpoivMKcnTAA8dmpSieVCFt8bcR1oquNJySX0hieG+1S3NYGlhJBjV8tqPCeVqBEysqeeayn7P39pOBsp4Cq9IiVbVA7vHpXPK6QpyeYPA1XaUEEbNyPLp1rlpuHQtbgDM8t/CulbiVEA1AoKrGw5nc9BV1sYBmD8PWvFp1u4EIIxvFEx8ufKkZp6c/GmJAUcenSuP2z8I2OST3VM8RliBHp4mq2Igxud/wDFc+6VJiZjj0/OvRhqUDmeSjeBQ7jo1zPpHLc0W6pUEldzALb1C6zqI04PDlz8K9kQ5dG83SSJJA9NIREnuEGF2361lwOD3ATH0HOlYkZx0jgOYrrTIp7CF1rvOoTg9aCSRIkNBnxpg4VFBWZOqTty4UdHHmRgg7BPT4GeFWktGy6GZZggQevhQ5a5qbiBJPMUO4FHpac7caIWZ1C6ACm54x1raMVZVmnbgPt8KdWVwF0wenHxmsuOpAC6RjIE70VbQ0K7aU5T8X0oWzUyavLnTPq4xWro1DJJ2GnieeaBNzUVWOUDY162BI1A/PaaUKUJTWCgI+LnFDTLdgiThjuKC2SD5gJO++PGsHe2lZ3kA8TQWozOZHcyiTr2+VEhdAKgOSwB5E5xU7rcdm31R3AcF5eNc27eDardo6fSNZ5939mpTnrUZi3cS4QZuFdJ7e7hWFswDIGx6V8GfNcm4dTQctXRt+9awSLYPlk51ZMftWZzbnnzxfcPvhekQYfGG5VXauQJkTtHHxr5723uVdWdZI9J8evSrbd0Ak8eHSvJrD3ZmJjruHeDlxOJH1NIbx+ojwqBLuc+kb9aH5oydjwPAVx9G7XOdPaw4SY+3xrmFmYMRtsTXGuf7a3beAGuz6uA+/P3VPa/2SMW7XXPbkGOp2r0Z8c/Dzz5c8e0f46pZnMRJI/pqRg4E8GxRkuaQZxO5G5H4RSKwVWk4UyrDi3KvRELZXcFBqUhufA+NKl0ANsvbHiZpVaV0sCZOOnh1oRg2xCmQct+1dKZU3DAMQAeXpYfbSJcwdZbSeUb0BTpMEDlDTjrTBdQAgAao15pQS0EN4YOkHM8utGudjETqOudO4iNzUbKx7jxPq5/LevC8qfF5Z5nj49a6UzM12Lp8y4wBSDx4CtK6WZW7wu5B4cxXDvXNbSGWJ9KSMVM3uLFh8MucfyHjWLeefNHw+jRUO76DOJ5fnRWIudzEhR2gneetce1ce6+nzFcAYfh8quN+3emB3Tgr+4rXLrnca4HMaJmYOkeFY6NMsc8Ty/vSiMrAw8KyCZOzD865dy6725UM2nE8APto1Ooz2qvtdCpaDldR0tP1xFRENctsqppWVZZ3juGOk1sjQukgs47UWZD/jM9MUtsdh8xuwlVkZgdxx86w+frU6mwVBtHTcZkV+C5+Z4VMRdGtswTpbr0qiUCaTgHh+r8f0xQluZUANoUzjieZ4UZGW4LdsmzdZe7Ns8RzrsJ75LgVmAX8enh1g1y0cHDoltLmNQGQOlLpSDb1IFmdZnuPJf81KtvO9Y4l2Lv+0XQmmX6bR41y7/um90WguqxOkRpB/f7aFom60LoUZMbqP3oKW3uIdMYbwJNSohdeTWuZUB3IVtAY+lX2aeR+VTCHASCsCZ5tz8KwuT6pI1Sw/V0qu2HdUfu7WKhBAhY4TWnI1j3DBX2Yep9W5O3Z1iuz5lt1LKrHV6MiBXz6snlHXaEekOPVq3zS2byWiJ4CSrnc/pFV6PHv16nh9OpVrRXDuxkDiKieFJADCDiafzWItYUQJVhkkdYpFLFfLgmTKxz69K3T2Qpa55q6iVV1OMHUw+yhi8xzxmcb+NeTv0AznjiSeQ6VBdbyWZd2GdQ2A/epwzOozy5dr/Zi6ouSVctHcRvHw8DTNecI4Yr2trZmIkHbevkT5aXCgU3kXKNxI5HpNTPbfXd1KE092jhnlTl8yfJOuXW9x764pNq2sMDJf4vAdKitpb8m657n0xpO4efUDyip7bBUvK3a2ntjcn8PhQ7dx7L4IYKZggwTRyu11v3T2ALZhQmSp3Y9ORr7D2ruVa7Yhu3Ij4eYr5Hy76X086yLrXDqzmZGM7Ub2furvsWaW0gtoKzlZ4iMRzqS1EvqV1+5DanCxlmJMnpVctaVtDQVXQzHbnCjnQbSdx0lNtUtnT9MVGzFy2peMkgZ/4rDrydLgChTgzi4fhHSq2i3bJSCZVdUHfu7h9lRX/e2TZcKUZrS+jiB+k7fLJrl2P9iLlu4l6URSuncwTq3qs3DsjyGbS+OGpNj1IOayGtl7KOxJMYgKR86n9v7hL47AHad+P/ANVWHtW7rEgXgRiefWo0DZVGxdcqo2jnXtKlfNYnQuGMiekCm9zpRsFFGnu0+kV8g19fcu6lmQR/HyJndvGrCTNOgf8AY+YtzzbpKiVtqmGHIzx+dQ+za/5iC04uCC7I57B/6/xU11yFhrNsMxkMN45CDXiFud6JDAfyJso6jp0rbjb6v2/vPb+4tMjHyn1zHwDG4PLpvVhvpdVVcgaRhgQJr4lLhW2vlHSVaWJjDbY/TQ/KZgU0HWh1NkRp5+PhUpr2d277+1p0WjBJhmbZf1IPzrk+4un3TtcZSYXtyOHFv8VHeKlgVQorCY/cdKote3R7VxtR1KmoAbbxp8eNVm7dr2P+w/6qFluOARpNqJg81J2WOFfVK6+UlzVhjiOGN6/Obl3+JVt6gkd4Oxaun7a9/wBZFVtQW7kGRAXr86du+PLrPV9Prb/uNaoytELELgqfGo0D3WUBQ0cPzp7hAt2xpIkajkQ3WqDptr5tpmGpogcBG1YamZnl8jaZrV6/Oh2CepuOd451C63nZnYaltcHII/843qdJulnc6oy07+Iq19V5WINu1aU/CCFZ/DfVXR5U1vyybjvqtkCUC7auWa1/cC6kODPBlxqPNudEu+41WVtNP4sb69pbpFKFeyGW4EykoG7v/8AMbHxoLf+5/B5A12wD2sfw/q4/SuOoZ7gAWTPpjFda27Na1KvmH0EXCukDfAxUZNyC6uGYjU5GCvCJO/yoD/9m97N3VDGdvhjpxqt/c++vBdTALfGmRGR9ZFRXDqS0bhNzsmV3GfSTxoNu1NproJlSABOR1PThiotipaXXC6nQZZdmWPHE14Brlu85MDWkGDBPdjFLekOwuPPPTsG5GujZuOPbXFe4yKrpNsblSG9JPWiJLCmwl1pdHWB2sII6jjXUs++Cg61tsFyGzD42jcVwH9uUYgHVA1NHwg86vs21H8lmXHmaNBIDFdM5+dFuYY3uxcb+UOFidNvDA/qLDaudbsh7dxydIX0/qb8Ndf3AvMbQJBdhouDacz3N6TipLntoJ8t5tC6EzzidWMUHPtqw75PbvG4+tXKGW2LaBGN5ZJHqA/CTtQrwDXWW0XuHVg8xHLnQ7dzy2GlS0iHVshunOqgyIukhe9mt54aG1dd6HcRgultOvXkbtEcxiKDdHcXVNCk+nl0quwr3H1W7YLA6twE07Rk0B7ehYFuLzae7X6AOQG8zXl81PNM21NvPl8icalqR7SWteonV+AH0nqdiPCutZtL7m6IVLChPMBBh2UcASYmag5im2jKCTeX1Mo2DdZp3CGy9w6I8yFVMQY4g/D+9Y4DR5fabnAenR+rrW4BS0gs3P1xE9DNUXWfdGyFuHy7gJgWsgIeRnMVXe91c1tqZbah9Liz+CJlZ2rgWzbYAXCol+4gHXEc9tPSr1U3bOlUXTaaDe2lfwkHjUpblOq+VpuXLeFGkaCPV+uve6u2iLQsgqAJZf1zuesVOCiBSWZ9R742j8PjVV60bts3iFEbMuzjqNwepqoy4oZ2fym9AYZBzzaOFU2Vu328+xbSUbbbhxnEVyFd7StodhODEwRVttb3kXDb0upA8yN0ztG/0oAA6GuAoMGe8EnwkUMsLxYKuksZVVMKPrRvOY2SrB9LGS3Nup5UO1oNq5KliMgruvUnlQdD2tp7TWvNwjsYBIjbfofGo7xtO0WlIVRLSfUZ3oYuDyiNBZiY1H0jqP1Votm0ou6QdLQVbIPXw/eg6DvaZLYeymomW8vD6OWeNDKpcS4ltjhk0Bjw7u2ede8+0vdpbzmXtfbSZ3zueGKzStlLrXFEnQyruvxbxUDD3BtjtIdGPerKSQPwsYgiubduIWPlrpBaQeI6Tyqz23ubdrQP5NJJ8xZGgiOVCZFa0CF7lPcQRGmeI3JqipbkeUl4teVFny0+E/qPGprbqS9vUURsTwHVvsqgMbH89hozoaB2nG4HLxqEphiktLRqGxHLTvQU2lK3EtqwRwxPmcsbeFDR7Iz/AC+bq9YYR41toFW1lJFtZOnH1njW2xqYKlsZclS/ER6TwoHIXzLuq4SHXtuMJnqaktjseS2cKAYGrm3Srk12rbQFfVb7h+FNX2zS3LVtmREHcV7V9JB/WTgmOVAws2SrANJ0y1xvQOg4zU2kkOj4NsSDO3TqONehrj+R5msfDwWfnWKFRIYDW+zHIC9I+KedASLepUV5A9dwglY6LvFT2ksi4fMYlF/CDLeHL510Dq9veRUZHKpBAEA9DO561IHCHQpGm56pXIHKgO1q1ca75RhZHlj4j06UwuNfHkKha4zRk4J/F/74TyrLqW1H8VyJbSP1JHqY854b161ZuG4vlPC69K3BgT+I8aD/2Q=="
    },
    {
        "id": "overlay-pelicula-vieja",
        "kind": "overlay",
        "label": "Película vieja parpadeante",
        "category": "Retro",
        "size_bytes": 271563,
        "sha256": "f67f8b60de99ab146f4fae78ec9d4dc75150ec4ef29cd77c50d64effd382375e",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-pelicula-vieja.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-destello-lente",
        "kind": "overlay",
        "label": "Destello de lente",
        "category": "Luz",
        "size_bytes": 227455,
        "sha256": "c5bfaa4cfe8720d17183291e45fc0cfe8392443c91620737f3fb38e0845d28aa",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-destello-lente.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgICAkICQsLCwsLCw0MDQ0NDQ0NDQ0NDQ0ODg4REREODg4NDQ4OEBARERITEhERERETExQUFBgYFxccHB0iIin/xACOAAACAwEBAQAAAAAAAAAAAAADAAEEBQIGBwEAAgMBAQAAAAAAAAAAAAAAAAECAwQFBhAAAgIBAwIEBAQFBQEAAAAAAAECEQMSBCExUUEFYSITccHRgTKRoVIjsRRiQvDhwmOyEQACAwACAQMDAgcBAAAAAAAAARECAyESBDFBEzJRkbEFIxWBoWEiM9H/wAARCADAAMADASIAAhEAAxEA/9oADAMBAAIRAxEAPwD6BZNnAnIg9TJ3Y2ck0ECk6sbOaJoIFJNnVkUTpHAuw2TY6TrSEC7EEkqJ1oCBOyIJR2oHSgxwQd0cI7R2sbCLEw6kHdA0ixCFncMLZoYdv3J1pJn02SXqBx4Gyz/bFyMFE7NVcVHJgtvZvgysm3oozx0eiaspZsF9CvTKC3LyH7mFJA2i/PCwDxMzupuromYepE6kVtROoZtgs60TrRV1E6gFBa1onWipqJ1AKC3rR0siKesnWAupd+IjpZEUdZKmMj1L6yI7WVGfrOtYEXQ0VlQRZUZamdqYEXRGqsqLWOafgZGN2zXwKkEmbVKqNLEl2LKM3+5UAuPdxZZneGYLUs+YL4nMZKS4OjYrJqZKYEFkyKILLnUTKzbi/Epvp7IuyxdixkzxKzzoozygHkZmbOhXFIxLGwVjY4OiFsbBWTqCBBbGwVk2EAFsmwNk2EAGsmwNk2ECDWTYGybCBB7OkyvZ2pBAmam35aNWU9MTH2suTRy8xIswa/WinkzO+oxzNeJUyWmcqRI0Kqg9Dtd014mrLN7bPLbduzXc6gEwYNs12UFfcZuXyZ8slkZ8nJUcwNmdISCuRw5AnI5cgguSMuxsHY2WQXhLJsFqHUEAFsmwVjqCAC2TYKybCBBLOrA2TYQINZNgbOkwgA1nSYCzuxQIvYclNG1jmpxPNRlRdw7jSRaM22fblGjlwX0ALbuw8NzF9Qvx4C5M/fSvEHWHFpHPmSVWV8m6S6Gblz6gSHTO17SycmS2C1AnI51E4NiUBdRy2D1HOoIJGfqJ1ArJstgnISxsHY2EBISydQKybCAC2NgrJsIALZNgbOkwgA1k2CTO0RYBUdo4QVIiAnSZOknSKQgVkaOvjME0cMaIOqCPI2cagdnNkoCAuojUCsjUOAC6iNQPURYQBR1DqBWTZbBIJqJsDZNhABbHUCsbCAC6idQKxsIANZ1YDUdpigA6YaJWiyzAhYaLEUWIxB40XoRM1rQTSBqAuBbUSHEq7jgoSiAki/OJSmXUtJForMG2dyK7ZoRWzqyLBtkaicCC6iNQLURYQBUsbB2NlsBISxsHY2EBISxsHZ0HUZ3ZNkJHVEuhNUbGzpMjSTRF1Do0Hiy1jZRjwWscii6EjUxGhAzMUjRxyMOhaiyiGKZDZQRgDkM/IXckjOyyNGY2VZsrSYScitJm6qKmLZzZw5HNlkEQtkagWobHAirZNgrGy6AC2Ng7G2EAGQaKBQQe6JqpqzovU74ROpFaWQF8QbhEnoql5SR11KCyFTL5hzoxv5y+i+4hfNX3Nl0urX6hYyo8w/fy+SMe7zbZ8PVHxjLp+HYqvnJVpZV5jg9rjmX4ZTzW13uPcRuL5XWL/Mv99zShlMOmQVumuHJuLKQ8plrMcyzqKbbSS6t9EUfET7FzJlKGSZi7nz7BBtY1LL6r2x/V8v8AQpx88jN+/G4rupaq/CkaaYtexmt5GUx2RszkV5SOFmjkipRaafigbkaK1HJ25HOoHqIssgQXURqBah1BAgB2o2Ex42yzojjXPXwXiaVm2ZtPIrmpbSKyxtho4rOJKc+rpdkMFjg1c4xfzplqxZz/AOa17Qlx9/QuQw8A8kWjTw/lV1JdyMuJS6EnlCOtXzqunBgSB2aOTCY26y6bjDr37fL1M9qQVPyaRLf/AKyvu9zX8uD5/wBT7en3KEJUcuIx6lJm+V3tP4NPFK0RlRxhDZehL2Oqn2x5M7XPFPVFuMl4o1sPnLSrLC3/ABR+z+5kTBlbSZy/kvnZ9XH6Ho5+dwS9kJyf+VRX1Mfc73Pu375e3wguIr8PH5sqCJVSFfbTThvj7LgREkZUWNvuJYJcflf5l9V6m3HIppSTtM84Hwbn4DqTWl93+6GjRjt04fp+huWNgVK1d8DqLINoayLBaipm3ahxDl9/BCagja6opbNTbeYYcsVXsl2l9H4hMmbHjTlOaXq2eQy5VBGPn3fqdO9a5+54qu+/k/Xz/Zfg9Tu/OVzHC6XjPx/Dt8zKjvvdd3Z5me4bfU4Wd31Kvn6+hop4s2TsfSth5q8fjcfFfb1PRfGhlipRdp9Gj5Ntt214npth5l8J1J3CXX/H1X1H83Y9DTxFrjC9Uj1c1r6tmbm25dhNSp9Uw+jWg4uji6464X92eXy4aAKHJrb2ePDaS1y7LovmzFW8al7sVL0fP7oy6Y2XsdLw09WkaWKNDlfBOLNiywuDvuvFfNFfLMqfB29Ws84KsuoDNlhgg5zdJfq/ReoWcoxTlJpJctvokeS328e7yccQj+Vf9n6sglJxdLEbnf5txLq4R8Ixf9e7B4d5nwO4zfqnzF/g/oVhJlEs9TtvMsOfib+HPs37X8n9GX3khFW5xS7tqjw4kepJXN/d+a9Y4Of/AEa/+U/6sxJzlkeqUnJ927BiSItybHl3m2XZNRk3PF4xfWPrF/ToexjvMU4qStpq1Vfc+bGt5bvvgy+Fkf8ALk+H/A/s/wBgll+XkXoonj/PsetybiU+F7V+5WJErmSVrOzluTA3OfqY88jYbPOymbNLts5eGSpUmyBEpNIaE9Jp4dwYwSM2hpmzx/JeTPa7PzLJhVRlx2fKN/Fv8mdU5JLtHj/k+b4tw0bmz3lNcmrG67cl/kb46VlpSeynii4nn95GMLNHHutUepjb+d2bNkrVk5uH7hnjaKox8m6nhnqhJxfp9e4ReeOv5mLU+8XX7OzJzy5Khybrk06+VbbmS/u/MMu74fsh/CvH5vxKAiQgzNyIiICJEgQAkSBACRIEANLbeZ5tutPGSPgpXa+T7egTN5tnyrTFLF3cbcv1fT8DJEUEuz+4XK+QIbL1AFtvUrp6CSQJEkSIiAEpmhtpO0Zxf2y5RPP1KtX/AKs9RtpPSB3i4C7Ze0BvHwzp2/5nBq/439TzWfqVizm6lY5d/U7+f0oRESBYIiIAIiIAIiIAIiIAIiIAf//Z"
    },
    {
        "id": "overlay-luz-calida",
        "kind": "overlay",
        "label": "Fuga de luz cálida",
        "category": "Luz",
        "size_bytes": 317332,
        "sha256": "4020292b243eb7776449df38c8b3cde1a7244b98dfef26439445b0cfd3c06f05",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-luz-calida.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-luz-fria",
        "kind": "overlay",
        "label": "Fuga de luz fría",
        "category": "Luz",
        "size_bytes": 317650,
        "sha256": "ea93e9b69ce2e992b1309e3a9acb2c8c2ad85775753c5ff032d9ba76fbb3ad78",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-luz-fria.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-llamas",
        "kind": "overlay",
        "label": "Llamas",
        "category": "Partículas",
        "size_bytes": 285106,
        "sha256": "f45972b44c5c3dc47d362a7824f9f8c33292c2fdaee52a1466ed01aed20142cd",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-llamas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-relampago",
        "kind": "overlay",
        "label": "Relámpagos",
        "category": "Clima",
        "size_bytes": 76269,
        "sha256": "1eca9c6d7fb592f2495db0cd6c7248415070bff3319ce9952ae8d2294f395f22",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-relampago.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-hiperespacio",
        "kind": "overlay",
        "label": "Hiperespacio",
        "category": "Luz",
        "size_bytes": 515289,
        "sha256": "758ade01c7ffca085e3f1281146a12c01d3e3343d6d47fcb56d7c2b7b65e7e09",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-hiperespacio.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-luciernagas",
        "kind": "overlay",
        "label": "Luciérnagas",
        "category": "Partículas",
        "size_bytes": 41755,
        "sha256": "353a4f0e269860b27f079059fd4739d655c391c276cb20eb18b02474eaa7348e",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-luciernagas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-hojas",
        "kind": "overlay",
        "label": "Hojas de otoño",
        "category": "Partículas",
        "size_bytes": 118870,
        "sha256": "0204a74645829ce4807834410488200b5baae7eb79c643389370f5e061536fa6",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-hojas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-petalos",
        "kind": "overlay",
        "label": "Pétalos al viento",
        "category": "Partículas",
        "size_bytes": 99030,
        "sha256": "0888e6c9ebf2cd32e6c9d48aaba91b2dcbe4bca082da23b197ca3b7b07332ef9",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-petalos.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-monedas",
        "kind": "overlay",
        "label": "Lluvia de monedas",
        "category": "Partículas",
        "size_bytes": 169890,
        "sha256": "e9317d8080db7b6b40381e29362338af44fb102bd172b11d414b2032e6909979",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-monedas.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-rejilla-neon",
        "kind": "overlay",
        "label": "Rejilla neón retro",
        "category": "Retro",
        "size_bytes": 231309,
        "sha256": "b2e9cb105974d1315b063105093766961f90233440c61f3d7c9ab0e0dcf29f58",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-rejilla-neon.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-escaner-crt",
        "kind": "overlay",
        "label": "Pantalla CRT",
        "category": "Retro",
        "size_bytes": 157422,
        "sha256": "6c6014a77f92d1a21c92c2d0446f1a196745d7065cf0386d63c1a79f94a8ecb8",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-escaner-crt.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-prisma",
        "kind": "overlay",
        "label": "Destello prisma",
        "category": "Luz",
        "size_bytes": 221299,
        "sha256": "6e77c1ae7dd0a6ffb215e3d7c2661340e1a3f8668b247e59622db0e0d6a21d56",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-prisma.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-agua-caustica",
        "kind": "overlay",
        "label": "Reflejos de agua",
        "category": "Clima",
        "size_bytes": 1630966,
        "sha256": "7e774af9ca852d7ee82e214d4abba8746d292deceea8fc7d79a8e412a46a1849",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-agua-caustica.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgQEBMQExYWFhYWFhoYGhsbGxoaGhobGxsdHR0iIiIdHR0bGx0dICAiIiUmJSMjIiMmJigoKDAwLi44ODpFRVP/xACUAAACAwEBAQAAAAAAAAAAAAAEAwUCBgEABwEAAwEBAQEAAAAAAAAAAAAAAQIAAwQFBhAAAgECBQIEBAQFBAIDAQAAAQIAEQMhEjEEQVEiYXETMoGRBaGxI0LB0WIU4fBSM4LxckMVkmNTEQACAgIBAwIGAgMBAAAAAAABABEhAjFBURJxYYGhkSKx8EITMuED0cH/wAARCADAAMADASIAAhEAAxEA/9oADAMBAAIRAxEAPwD6E1VMMS5X3CsFzZl8R+EQCTPL0/SxItlHcRRYONNIPi3EVihjFQAe7fQy4xFOmInWXNiPlGWlaumEELHKpRq4R9aoPDCLK1YxjtlGUfGUNMworJT3L5SOQAmsebuOGkIVys1wpZSJXNSkPZwFrTAwPBvb8pEdEjKRYenqNDO0iQ9MDpH5ThQ1ghOmrnQjmWU9pbnSUuUoAOJwY2z5yi0cDy+DY1nTga8QQVhYqwofMQLmmquVhB6iAk0whtk5qiEdFcqtYLxURObOcdZV1gwrWEygAbCe5oKeEGQ9wlmOYBh5QapgO0jS22ak4YUi0HeBKs+FAKTiGjiOjr4WvcINBgBGBs4odeDAySCZ5MWEkwIWZqect6rHmUuN3GMyqlC3PEmrotV+8RFz3GO7TUrhzOZlYd2B6wwpNzDRcCPERIrGElaEivQyrVOI0/CLC8rcWWh4ic1NJZWxHiIkiSQltR1zc6H+MRXpGjC2a86RNsFj4CGEA79C2HWXR6HwnjdOlBSdYgiq4U1lCJ6jbxwR5R1uox4gouNLG4XFJMZ0+HeacwotkBA+MFtDuHE6WOYyCDZhLR6qfCLLBvcKeMGViajqIoHAwtFp1fSw6xdK6Yj7iKzZkFeDSVXMuMCfv90gZLYoxqfDiUuZRRl5kaDU4wkOWRgeMaTRSIMz5WerX3D5RysikkSM0pDAAnc3Ogkkgf4bKuZusXdPdJFXAXOMKcRFx0bEjHqI0U5jIzr0RbZIYUidTLHMtCDUdY5qOQwNCcSIkOs3L0PVWHAxERWmIwhSWiSfEQdrbrhQwwgEL37lDjyPnPLcIxYA+cWwKoBzqYlVLYnADmSKhkWueoNMBFY+mZ71lWigYSruQxpGUHSI5RScITb783/jFZlYYr8pJ2ragVrgYAFssoDFhT844FUwAzHkyUZVCnKa+MzzE1kRDYnvT2NRmGEr6gIAOvURCGquPjEVrhAvHwTPaRz0M7lDVy/LmUoQlTwcIKK8QN7pyITUHDzjFB9tDEXq9p6iLW44Gp6Qq2RNPsq5iFPwMqoZGxGuEBNayUGZ7da4iOg1ztswtLzWnEBLscY+3bLVPSLNtxoa+UMIBA5ny+Q5gw+MUXNZ4NkcH7Ql7Jbut9wPzHhBC8gG+Xg7kanGPlBjXCH5fRtsG1biB20dzQShAOzwyVst6ZJNKHCKztXWsFuXB7V0H3jlApmOgjOcc9VGYscTCr5wUeEuptXMAMpnbhFArDTnmUNNitcMbrCXwAbqKfKL9I6g1H3+UegB7W0Ohiw6Ej5IQrxJBnKKqnXUzzILZqTWmggBYtUmWm/t4ZZruS2vjjAs6XMGFD1H7ylc9sdVP2MH9uJkgYi+slNym34/uJzKj85PPSUWr2z/ACn8YCa8ySL5t0Por6dFbNjBGtZfcaD8ZfbVpBr1c2OkenET3ES0L5z4UjRltDuxJ08IKFpX7Rt5TUE4AgRHWtcIjFxrCEbLbJ/1GcvGlw/ecv8AaUA0pWaQrMx6pFu7XOBzAMdV/wCpQVU1WPeiYj9X28JJ0fKXmDnKwx4MvkuW+aSOJakmLRzr3Y+MLllXjoxRJLd0taud/nhDL1qpqpxHEiKVOGB6QQ6AjIN2+/MKU50YDzpK3hUKw+PnBkqpBktsNwcnnDGzOob4GAumRqfLyjlNWKnQ4eUVO4LQMVNeZLgC6oIwPIkVTWuokjtwWIpqIAjLU9GxtswgTIVGM0VwlMa18oJ6ouDvw8YTDljlluKYi2KHHAHAxVy2UNNfGSH9Oa1qCOstdK6eUDp3XXujUyWsedIiwudsp0jr59o4phB0/LNa1/hGR+p6lPG5C9oFB1hjvbyhmoQemszzplY1wjV7lK1ryPOMocBRTSouVZDgOOkTXMMrHyMBDFACOse1CM6/8hAvEf8AiLi5qDCWPqrQap9xOeibetTXpKlvTxXXmaKzOvZFyn/DC7IzhlPHd8ot7RPemIP2hDfkKT+pgPlBCTlPlDSruJLPuMlMowGB8ZFWiM4NadZS7gxUY0PzhYgE30Za8c1LiHA/Yxasj6+/7H+8CtD9BI7vx4gZBU00IMkDHida8M+GpUEUzcfvIl0KHH5wgt6wP+pfuJ63dqpDioEDCRfzCz32h1T8Ipe7wMnLKWiKq3FKGeWylvvY1pwIpCozFi/RHvLlI6kAmEIuS3XQtKkhjm6xwFUI6Gs5iXcCgPmqUldcQZW6lKU04jqYQlKMCp8x4THumnUiL+bDiukGOOElsmNBjWUfbj/WAek2xkqEgIGDpQmpXSnIiVdaYilJVla01Z64mZM6cnEdJ0Byr2LS53DNrTD4cQVCRUjiNsnuynRsDKlcjMh8o6dV+Q9c0NeGxjrTrbNdQeJQKDbNTXKeIkFSNKUkjYhqt981amEKy3jjg/B6yPudlw+EdZUNcWhpjXymipiJ1SUrFMRhjQiKvZnbNqDKuwuXMq6V+cNustvsAUka16wqTBFWWKGUan5STuLhnGtKfH/qBqEumlMjcdDKeobbMDjwQfCSxs+o4Raw+/7geoBhFv8Ap7uoZSPlJG9tzfIK0CgUr0lCpzAImmJsUa4uNOsVcorMq446wotasVCks3LdPKJtIGuipw1rFWnZuISbCEnWaV7TZKTMPfKkqvaB8zJO3fY2GxxBiKkZGDW3hUqQDJKycaHmAJfJwbGSXblzL8ZwZbey4g/NcUphOgBASedJ5blBjB3YnGY1tWCaLdSAwMhb3uJhpagHnA7uDeDYzfFfRVI2cMjdMPORaubZkqturALrUSLvAK7VNcTpO0PPIkhkrT2rh0o/B4l39JsblQeo5gVhB/ue0L158oJcJumomzhH1UT/AM9Ex3thCtvTmuspZQZXdsQKRdvb3Mww/wCpIhCLbJz0PMmJAEAsYzC4fzF/5DCez2VUi2TU8mA3O/Q1PT+Eeq27dPUqSeBx5x08c+A+2+F3HUaecFu1DtXWphl8KvfbOFaeRnlupewuLj/qGsoTP7enuig4oef7wi/la4xJoeZIW0ss9VzYaAx39OjMXc4ayhTvE86Yy0vPtXljz5Sezoy+mhxmXuOS4GgBwHEtaYqz9aGScsZtIfbMDSqk9Kwi2uR6NhVafEyHqStScQcJW/uvVsriQVOUvr8P7wIyJxFn0ZCmVsr4dD/msmEQlWRelflPntvdG3h7x/Pj8ukmm3J22WjEhwGHgDF7XH+YzBEOiUqNcfKTFs9jHjCZu1ubd0VKg+IwM0OYNbCqKCtZyHB7++h+BcO4+HWN9ZRUBRSD+y11qcZGM4Aww85j2Q6DIZMgzKykjCmokf6+TCmbzkau7tg3FFXIQ6YD5yFG7D/oOtOtJ0DAuH8mEkEuyTcKBXJQnDCI9FaG62I6eMGzJZVT7m6cDz8Yel9XQs2gwoJ0gPMavGYPx8Ofe6z1PGlOBGWHNtXYa6D4zv5LkhSVrwf4zqslvMjA48ng9YzsTUR7PKkjMK1MfeaiWyxNSDh5Qer2wScRwRpPU9e32+5TXL1HhCryDxK5rQ2y5zi36fDxkO7Vox1Os2+5Fm4KOSp+xmMvWXGIxXqOkdywzBvKj6pKZbiOK0/VTy1pAluBTgPnArLg3VFT00wnW2hTci3mpVsMYFD/ALsQSONuttFMS3aB9z0hi3luK2bADiYbcbghyg9qYfHkyU2twOrCuooIUVkJ+HRJurauEZGymmjfxiLbelcHqA9PgYG2U4kkHmdO4VrZUCrJjU9ORJ3J7Rdj4qt2CKLbFUP6v4+MBtKjJct4k0zCmlRr9o1Nx6LYYqwxXjGVuILeW9a9p+xivAcjlv2Ydly+IMk74JtWz0qK/hDK2Lyrn/LY1xGhhrmyLItDvFa15+Eoczlqi57bhmai18KdZubf1K1YAtMMxGrDrII0sWCUFC5p4zPkKmBqx58IFgSesdHfbr6mLDUtqWqK92mMhm3yX1BuplNf0YDzIkPcHqWVcY5O09QDpWAOO1PL71g0t/YX8Hb7ba2ql7b51b5jzlLtldpad1FWOA8Kwb6SSrFj7RrNNfvbc2jnFVJ1E1GnhyJGUWdPzG1ea21dQfcOs1q3Q1hwo5B+Eh3tWmxsHN/K2vwE9t9wLVfUGBOU8a+HhEfTxzSsF1xPSGXaXFRhgaUI8oi9bIxGIpr1HURlgZ7dz+QZv2jPdNAvLVzKtNRXuHhFNW3c7SfAiBBiNIXur5CW2AAJWlfKTZHtPl7b+pWt7aoBlddQTjTqOsiRuDazjPQnknA04nz/AG7tavKdKHEeHSN3Vuj519lzFfDqPhJ8bu4OuHXj6ugNPSWo/VSlfhFXPqH56s2tBWZzbIL3vGnP7GH7vZG2fUY0U+GMcPORjNr9xc9G76hBZLmIIOvn4iHpcz5SmmopITb7q1T0bqVttyT3KeoheQ/T71Cc1ptGGmI1/jEIdscoo+zpNx6dQRmIfGtdDyKQK3+VcU8H8DgZJJaL7dwf0nMp4oennI4ISEHJJiO40+3Nv0rrL008pLfT/wAwvZbFXB+DcUkZ9R3Vuy4VhnYKAaceZg30/ctduVyBEXEkH8YYtzOQ7GRu20GBJGXCBC4F0WvnNC1yxeuZV7sceojruzsJhnofw8DKGGQqZUI6XrYQ4E4r5j+My+4/KzM2A+/lJPc2m24Qn20JDca9ZFreX6kwQ9rjAE+1x/N4+MO0T2iRpjdtuDcLo2CXOynj18xIhbt3buU1xoVOIM+jJ9I9Mq7sqW7fcaGswF/cKbzMig91an/MJpEOGOfcTDsr29VETbils0DN4k+P7Q6zeX0jbehLiq1OA/7mL3+W+E3CimYAGmlRh85CmpCuuq0r1BHPlEi3QGcfzbOXdzr6ODLr4eKxoP8AX2Gr/uqQSf8AWAPxke61puAO1gc3g+hH7yKs3nsOHQ0IMOmP1eR+Q6TYfUbm3ItODct19vK+Kn9p9q239KalGHcMRPim9GdVv2lVFuDuy8NzF7HdnbDE6mgrx1PlC0kijD9Ou7QFyLft5JkVurquBa1yDAyU225/qQbZorMMOhMyjIQ1wHURCuJJ+o2HAXSQV6hRNHYe3f214XEqUowINBU4S+92DC4btD6b4r8eJW6ybWwLJSjXO5scVHAmjhIyAht9N/MuEmlEUtl8oTd+rl2KlQUrTEYSE2VwbbdLmPae0+TClZF7i01i66Hg/McHyMpR2g5X0pnbu1S8M9nXUp+69RHLu2ssbbqGXDtbykPbvNYFthgcxP8Axmq3qo4S7k96gihpCg8A2EhPqhy+lbtjJ0hu1dr14l+xVUmgFNBPn7+qNBQfyyUTemzdUEZgKBpIOJj6WLvXw1xjkBqT7sTJi04Xa3CngT5VkXvrHpXSy4o/cp8DLWDlZUOlxSP/ALafIwOlECET1HtXPUQnWoP7GbPcb2tsXitRdAGB/UNZh1zoxUCuNCKVEnLYfcq9gilO9BoBT3faKsTEHp9ltv6o1DauoHsn9J1HiD1g+4ttao9r/bbEFfwPjIc3AuCqKdTiTNZ9OIvK6H2kHDoeohCuVX80Q726lgJXNmxNenSZtlDDMvxHT+0+kLs7VxDcJ7VFGpqDINdnYdmazeGAPa+FfCukYhzxzxEsTt/zLRsto7dp6MBh85DhXR6AHMDSkk1t7jbtihpWulR51mt3G1fdqt22AhIo4UcjmCF+6D6FDsWbu42962QAAA//ACBpMo35bZEFW5Pj4TX3rv8A8ftDZVq3LjVZugHEgNmRe3NutMxYYcN/eFXH9jw7MBF2fp3aep7h1+Mil+mHc2h6dKrWnjX95nr7u9y+zVwNPLGSG33Fx9rcRa5kIYU1ppCp2kCQdn7tra7rZuAynKMangDoZI7jc3N4hu2e1194GpHUfvI1d9uQoS/W5bOoOvznL1fp5R7J/wBwZlbw6efWJAdJy53x0L9cu3bJUIQKDFD0nxHfrc/qGzg1J/yk1FjencboKwyiunScv/U+2jWrbAN2gjGk0NvNgDgdS4W7XOQeKD5TQXC9yxavZQ9BkJIrQrp9oYDst23sa1cb+aqE/jJOxuf6PNZuAFa4rxFeg5aqxw5Xa7dt5dq5yoozO3CqP8wkjuPqS3HCrbX0l7Vr7qDxhW+3yAtasoEtN7gNT8Zi2QjHUHQwaWA7rIjoHf7vdjaiyLaKVZAxzCvwMiXFreMaKLdw4rT2v4DoYJvh+VtT/wDlQ/8AkCf2pImzduWmBXgg6VGEpRjjUjdugs3k9B7W4By6I3Kt/DrAbitaVSyi4v6HBw/zwid0C+5YVrmIp8cZIbXcULWKA22BFCK9wGBkmIv3IeXi+5X1rVNPzEXUEfqp0M9t7zrfsGlSPdXkHgyGqU70JXGhpwZvtluRublv1Lat2gZwKGo60hRl9I1IcdutsyXnCKfccOR/aShr9P2tP/beOP8AKnTzM3Dbm3bc3Agqte48/CfPLt/1ixdM2NZKDI5RIofFJ+nbi4We0Kkupp5zO3GuMaNXDiOt7hkuKR2gMMFwkjvUZDXguSp/lIqIrtrLyl7f6hd2jC2pDLhmzCvyrPprurWqoAjZc1BpSfK9tZF785+1U1H/APQjhfHrJWxu7ty9mbAOQgHgT+0cF5s8Z1xti95auEaE0JPwMhbAYXFfTKQa9KTT7n6huPXZExVWIC0qMIFcpug1VNu6orl/Sw5oODFdxMW33lwjcOyCqXAGGGoP94Dt7zerloFDgpQYa6V+MIt7lVsrauA41Ice5B4eHURbWWqrZg617bg69Gk3oUBWKrdUnT8aw+2/r7Z7TnG332z+K+XMMbbDd5msEFmxNvQ1GoHWEfT/AKffZ7ge2yj03HcKCtJIOQidEP8A/9k="
    },
    {
        "id": "overlay-polvo-sol",
        "kind": "overlay",
        "label": "Polvo en rayo de sol",
        "category": "Luz",
        "size_bytes": 152225,
        "sha256": "53cb3d3757e9ce7a2c9eeabac5d9f442a0a832ef2ec87ff78b288ee9ab747ec4",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-polvo-sol.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-brillo-explosion",
        "kind": "overlay",
        "label": "Explosión de brillos",
        "category": "Partículas",
        "size_bytes": 86241,
        "sha256": "f4bc2e5905f6642065316144bdad66e84cda2b28d50e92ed139466774913bfa2",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-brillo-explosion.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-anillos-humo",
        "kind": "overlay",
        "label": "Anillos de humo",
        "category": "Clima",
        "size_bytes": 199206,
        "sha256": "2f0d104c20463ef6a8665e9e4a7162b02d8cfee95ca5a19280fd4e7d4fd85efe",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-anillos-humo.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-lluvia-digital",
        "kind": "overlay",
        "label": "Lluvia digital",
        "category": "Falla",
        "size_bytes": 208090,
        "sha256": "4079c2e038d71417aec57d074648fdf1d44f3ba08b1f6c800b13fe0bec8f6802",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-lluvia-digital.zip",
        "license": "CC0 1.0",
        "attribution": "ClipForge",
        "items_preview": [],
        "preview": "data:image/jpeg;base64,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"
    },
    {
        "id": "overlay-latido",
        "kind": "overlay",
        "label": "Latido de luz",
        "category": "Luz",
        "size_bytes": 227200,
        "sha256": "f0e1b3624d6bbd79a072e69389a519dfa80dc14a1a89b4f3635c301c585590d7",
        "url": "https://github.com/DaniellRG/ClipForge/releases/download/packs-3/overlay-latido.zip",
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

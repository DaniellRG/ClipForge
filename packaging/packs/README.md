# Content packs

Optional content (sticker sets, fonts, GIFs) that the app downloads on demand so the installer stays small.
`catalog.json` here is the canonical catalog. The app embeds an identical copy in `backend/app/packs.py`
(`BUNDLED_CATALOG`); a test fails if the two drift apart, so edit both together.

## Catalog entry

| Field | Meaning |
| --- | --- |
| `id` | Lowercase letters, digits and `-`. Becomes the install folder `<storage>/packs/<id>/`. |
| `kind` | `stickers` (.png .webp .gif), `fonts` (.ttf .otf) or `gifs` (.gif .webp). |
| `label` | Spanish name shown in the app. |
| `size_bytes` | Exact size of the zip. |
| `sha256` | Lowercase SHA-256 of the zip. While it is `"pending"` the pack is listed but cannot be downloaded. |
| `url` | `https://github.com/DaniellRG/ClipForge/releases/download/<tag>/<file>.zip`. Any other URL is refused. |
| `license`, `attribution` | Shown on the pack card. Keep the licence text inside the zip when it requires it. |
| `items_preview` | Short list of names shown before the download. |

## Building a pack zip

1. Put the files flat in one folder (no sub-folders; the installer rejects nested paths, `..`, absolute paths,
   symlinks, `pack.json` and any extension not allowed for the kind). Limits: at most 500 files, 25 MB per file.
2. Zip the folder contents (not the folder itself), for example with `Compress-Archive -Path .\folder\* -DestinationPath pack.zip`.
3. Compute `size_bytes` (file length) and `sha256` (`Get-FileHash pack.zip -Algorithm SHA256`).

## Publishing

1. Upload the zip as an asset of a GitHub Release of `DaniellRG/ClipForge` (for example tag `packs-1`).
2. Update `url`, `size_bytes` and `sha256` in `packaging/packs/catalog.json` and in `BUNDLED_CATALOG`.
3. Ship the catalog change in the next app release; the zip itself can be replaced without a new app build
   only if the hash stays valid, so publish a new tag when the content changes.

Nothing here downloads or builds packs automatically.

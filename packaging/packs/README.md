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

Licence texts (`*.txt`) may travel in any pack and are never listed as items; CC BY-SA, OFL and Apache content
must carry theirs.

### packs-1 recipe

The `packs-1` zips were built with `build_packs.py` from:

- `openmoji-618x618-color.zip` and `data/openmoji.json` of the OpenMoji 17.0.0 release (CC BY-SA 4.0);
- Anton, Bebas Neue, Bangers, Pacifico, Poppins Black (google/fonts `ofl/`, each with its `OFL.txt` saved as
  `<family>-OFL.txt`), Permanent Marker and Luckiest Guy (`apache/`, `LICENSE.txt` saved as `<family>-LICENSE.txt`),
  and Montserrat ExtraBold from JulietaUla/Montserrat `fonts/ttf/` with its `OFL.txt`.

```
python packaging/packs/build_packs.py openmoji-618x618-color.zip openmoji.json fonts_dir out_dir
```

## Publishing

1. Upload the zip as an asset of a GitHub Release of `DaniellRG/ClipForge` (for example tag `packs-1`). Mark it as a
   pre-release that is not "latest": the in-app updater reads `releases/latest`, which must stay an app version.
2. Update `url`, `size_bytes` and `sha256` in `packaging/packs/catalog.json` and in `BUNDLED_CATALOG`.
3. Ship the catalog change in the next app release; the zip itself can be replaced without a new app build
   only if the hash stays valid, so publish a new tag when the content changes.

Nothing here downloads packs automatically.

## Overlay effects (`packs-2`)

`build_overlays.py` generates the 16 overlay effects with FFmpeg only (no downloads, CC0 content of our own): seamless loops
on a black background, meant for the "screen" blend. Each effect is one pack, `overlay-<id>.zip`, with `<id>.mp4`, a preview
`<id>.jpg` and `LICENSE.txt`.

```
python packaging/packs/build_overlays.py <out_dir> [effect-id ...]               # packs-2 batch: zips + catalog_entries.json (size, sha256, preview)
python packaging/packs/build_overlays.py --tag packs-3 <out_dir> [effect-id ...]  # packs-3 batch (default ids = that batch only)
python packaging/packs/build_overlays.py --sample <fx-sample.jpg>    # the Effects-tab sample image (backend/app/static/img)
```

Copy the printed entries into `catalog.json` and `BUNDLED_CATALOG` (`backend/app/packs.py`), then publish the zips as assets
of the `packs-2` release. Catalog entries of kind `overlay` carry a `category` and a `preview` (an inline JPEG of at most
8 KB), so the Effects tab can show the tile before the pack is installed. Rebuilding gives the same bytes.

### `packs-3` (22 more effects)

A second batch, published as its own release so the `packs-2` assets and hashes never change. `--tag packs-3` builds only
that batch and writes URLs under `.../releases/download/packs-3/`. Each effect is still a seamless 5-6 s loop on black for
the "screen" blend, with a fixed seed, so rebuilding gives the same bytes. Same CC0 licence, same `LICENSE.txt` per pack.

| Category | Effects |
| --- | --- |
| Retro | `grano-fino`, `grano-grueso`, `pelicula-vieja`, `rejilla-neon`, `escaner-crt` |
| Luz | `destello-lente`, `luz-calida`, `luz-fria`, `hiperespacio`, `prisma`, `polvo-sol`, `latido` |
| Partículas | `llamas`, `luciernagas`, `hojas`, `petalos`, `monedas`, `brillo-explosion` |
| Clima | `relampago`, `agua-caustica`, `anillos-humo` |
| Falla | `lluvia-digital` |

Publish the zips as assets of the `packs-3` release (pre-release, not "latest"), then paste the entries into
`catalog.json` and `BUNDLED_CATALOG` (ids and URLs must match in both). Helpers worth knowing when adding an effect:
`mono_base` (grey intensity per pixel plus a colour ramp), `pulse` (a sprite that fades in and out once) and the
`seconds`, `focus` (preview crop position) and `crf` keys of an `EFFECTS_3` entry.

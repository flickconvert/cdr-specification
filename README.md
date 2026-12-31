# cdr-specification

The CorelDRAW CDR file format, explained from real files: four container
generations across versions 1–27, how to identify a file, the undocumented
traps that break naive parsers, and small educational code for reading the
structure.

This is documentation, not a converter. If you just need to convert a CDR file,
use [FlickConvert](https://flickconvert.com) — free, in your browser, no upload,
no signup.

> Status: early draft. Every technical claim here comes from files we created
> and inspected ourselves. Anything not yet verified is marked `TODO(erfan)`.

## One-paragraph answer

CDR is not one format but four generations. Versions 1–2 use a WL container
that works similarly to RIFF. Versions 3–13 use a RIFF container. Versions
14–15 combine RIFF with ZIP. From version 16 on, the container is RIFF + ZIP
with the content data extracted into the archive. In every generation the
file carries a `CDR` signature and 2–4 bytes dedicated to the file version —
but in the ZIP generations you must open the archive and read the `content/`
folder to determine the exact version; the outer bytes alone are not enough.

## Version and container map

| Generation | Versions | Container | Notes |
|---|---|---|---|
| GEN_1 | 1–2 | WL (RIFF-like) | Old format. Sample `sample-v2.cdr` starts with the bytes `57 4C` (`WL`). |
| GEN_2 | 3–13 | RIFF | Sample v3 form type is `CDR ` (with trailing space); v12 is `CDRC`; v13 is `CDRD` — still RIFF, not ZIP. |
| GEN_3 | 14–15 | RIFF + ZIP | Transition generation. |
| GEN_4 | 16–27 | RIFF + ZIP, content data extracted | Document content inside the archive; see the v27 tree below. |

Testing/support coverage behind this document: versions 1–27.

## Identification and magic bytes

Observed in our own samples (first bytes, hex):

| Sample | Size | First bytes | Reading |
|---|---|---|---|
| v2 | 3,280 B | `57 4C 6D 00` (`WLm\0`) | WL container |
| v3 | 10,116 B | `52 49 46 46` (`RIFF`) … `43 44 52 20` (`CDR `) | RIFF, form `CDR ` |
| v12 | 23,814 B | `RIFF` … `43 44 52 43` (`CDRC`) | RIFF, form `CDRC` |
| v13 | 23,824 B | `RIFF` … `43 44 52 44` (`CDRD`) | RIFF, form `CDRD` |
| v27 | 979,550 B | `50 4B 03 04` (`PK\x03\x04`) | ZIP; first entry `mimetype` |

In the RIFF samples the first chunk after the form type is `vrsn` with a 2-byte
payload. In the ZIP sample the `mimetype` entry contains exactly:

```
application/x-vnd.corel.zcf.draw.document+zip
```

Practical identification rule:

1. Starts with `WL` → WL era.
2. Starts with `RIFF` and the form type starts with `CDR` → RIFF era; read the
   `vrsn` chunk for version data.
3. Starts with `PK` → open as ZIP, check `mimetype`, then read `content/` for
   the exact version. In the ZIP generations the version is also carried as
   document metadata (`META-INF/metadata.xml`, a `CoreVersion`-style field,
   stored ×100: version 16 is `1600`), and generation is decided from that
   number: ≤200 GEN_1, 300–1300 GEN_2, 1400–1500 GEN_3, ≥1600 GEN_4.

## The RIFF trap (undocumented)

The container structure changed over time, and RIFF itself is used in different
ways. Inside the same RIFF container, a chunk sometimes holds the actual data,
and sometimes holds only addresses/offsets that reference data stored elsewhere
(other files/regions). Reading chunk headers alone is therefore not enough:
a parser must know, per version, whether a chunk is payload or pointer.

Observed top-level chunk layout in our samples:

- v3: `vrsn`, `LIST/INFO`, `LIST/doc `, `LIST/page`
- v12 and v13: `vrsn`, `LIST/iccp`, `DISP`, `LIST/INFO`, `LIST/cmpr`,
  `LIST/cmpr`, `sumi`

First-hand answer, from parsing real files across all four generations:
**the reference form is a GEN_4 phenomenon.** In GEN_2 and GEN_3 a chunk's
payload is the data itself, inline in the RIFF stream. In GEN_4 the RIFF
tree in `content/root.dat` is only a skeleton: many chunk payloads shrink to
a 12-byte reference stub — three little-endian u32 values
`file_id, size, offset` — and the real payload lives in one of the extracted
content files listed in `content/dataFileList.dat` (one filename per line,
under `content/data/`; `file_id` is the index into that list). A parser must
load those files first, then resolve every stub before reading the chunk.

Chunks confirmed to use the GEN_4 reference stub: `mcfg`, `loda`, `bbox`,
`obbx`, `spid`, `fild`, `fill`, `outl`, `txsm`, `txtj`, `ftil`, `trfd`,
`iccd`, and `bmp `. Small state chunks stay inline even in GEN_4 — `flgs`
(visibility/lock bytes) is read directly from the chunk payload.
`TODO(erfan)`: confirm the remaining tokens (`fver`, `pref`, `ptrt`, `font`,
`spnd`, `usdn`, `vpat`, `bmpf`, `ppid`, `ppdt`, `bmrk`, `osfp`, color chunks)
are always inline, and whether any GEN_3 chunk already uses references.

## How parsing actually flows

Observed behavior of a working parser, generation by generation:

1. **Detect version and generation first.** Version is handled ×100
   (v16 = 1600). Generation boundaries: ≤200 GEN_1, 300–1300 GEN_2,
   1400–1500 GEN_3, ≥1600 GEN_4. Everything after this branches on
   generation — and, inside chunk payloads, on exact version, because field
   offsets move between versions (page size in `mcfg`, text layout in
   `txsm`, bitmap header in `bmp ` all shift).
2. **Get a RIFF stream.** GEN_1/GEN_2: the file itself. GEN_3: the ZIP
   entry `content/riffData.cdr`. GEN_4: `content/root.dat`, after loading
   every file named in `content/dataFileList.dat` from `content/data/`
   (the GEN_4 reference stubs index into that list). ZIP generations also
   read `META-INF/metadata.xml` first.
3. **Walk the tree recursively.** Top level dispatches on token: `iccp` and
   `bmpt` go to their collectors, `cmpr` is decompressed (below) and its
   resulting tree is walked in place, `doc ` opens the document, `page`
   opens a page. Inside `doc `: `mcfg` (page size), `filt`/`filc`/`fild` +
   `fill` (fill table), `otlt`/`outl` (outline table), `iccp`, `bmpt`, then
   pages. Inside `page`: `layr` layers (a `gobj` wrapper may intervene),
   inside layers `grp` groups (nestable) and `obj ` objects. An object is a
   bundle of leaf chunks: `spid` (identity/GUID), `bbox`/`obbx` (bounds),
   `loda` (the shape itself), `ftil`/`trfd` (transform), `txsm`/`txtj`
   (text). Unknown tokens are skipped, not fatal; children of unhandled
   nodes are still walked, except `obj ` subtrees are only entered through
   the object handler.
4. **`loda` is a table container, not flat geometry.** From v6 on its
   payload starts with a small header (size, table count, table offset,
   table size, shape type), an offset table, and a reversed type table;
   each sub-table is then interpreted by shape type (rectangle, ellipse,
   curve, text, bitmap, polygon, common shape, table…). Fill and outline
   are not stored in the shape: sub-tables carry `fill_id` / `outline_id`
   references into the document-level `filt` and `otlt` tables, resolved by
   id match. One shape-type value also flips how text chunks are read.
5. **`cmpr` decompression.** A `LIST/cmpr` payload is not chunks: after a
   16-byte header of four u32 sizes (compressed/uncompressed ×2) and an
   8-byte gap come two deflate streams. Part 2 decompresses to a table of
   u32 sizes; part 1 decompresses to a RIFF stream that must be decoded
   *with that size table* — chunk sizes there cannot be trusted from the
   stream alone. If the result has no RIFF root, it is wrapped in a
   synthetic `CDR` root before walking. This is the second trap: a naive
   RIFF walker sees garbage inside `cmpr`, and a naive inflater still
   cannot split part 1 into chunks without part 2.
6. **Side resources after content.** Color: from v15, the CMYK ICC profile
   is the plain ZIP entry `color/profiles/cmyk/uswebcoatedswop.icc` (older
   files carry profiles via `iccp`/`iccd` in the tree). Bitmaps: GEN_4
   keeps them in a `Bitmaps.dat` content file — a sequence of records
   (id, two params, size) whose payload holds dimensions, pixel count,
   pixels, and an optional alpha block marked `RI`. Fonts: `fontTable.dat`
   (id + size header) and `embed/embedding*` entries (next section).
7. **GEN_1 (WL) is a different world.** No RIFF tree: the file starts with
   a fixed header struct beginning `WL` + version. Documented here only at
   header level only; the WL internal structure is intentionally not
   documented further here.

## Token reference

CDR's RIFF generations use two families of tokens. **Chunk tokens** are the
leaves of the tree: they hold data (or, per the trap above, sometimes only
references to data stored elsewhere). **LIST tokens** are structural nodes:
a `LIST` chunk whose type names the node, containing chunks and/or other
LISTs. The document tree runs roughly `doc` > `page` / `layr` / `obj` /
`grp`, with geometry and style chunks as the leaves.

FourCC spellings below are exact, including case and trailing spaces
(`vrsn` is not `VRSN`; `doc ` and `obj ` really end with a space).

### Chunk tokens (leaves)

| Token | FourCC | Category | Notes |
|---|---|---|---|
| `LIST` | `LIST` | core | Structural container; its type is a LIST token (below) |
| `FVER` | `fver` | global | |
| `VRSN` | `vrsn` | global | First chunk after the form type in our RIFF samples; 2-byte payload |
| `DISP` | `DISP` | global | Observed in v12/v13 samples |
| `SUMI` | `sumi` | global | Observed in v12/v13 samples |
| `CCMM` | `ccmm` | global | |
| `CLOA` | `cloa` | global (color) | |
| `CLOF` | `clof` | global (color) | |
| `CLOO` | `cloo` | global (color) | |
| `MCFG` | `mcfg` | config | Page/document size; field offsets move by version; GEN_4 reference stub |
| `PREF` | `pref` | config | |
| `PTRT` | `ptrt` | config | |
| `FONT` | `font` | config | |
| `FILD` | `fild` | style | Fill definition (uniform/gradient/pattern tables, palette color by id or GUID); GEN_4 reference stub |
| `FILL` | `fill` | style | Fill definition, table form; GEN_4 reference stub |
| `OUTL` | `outl` | style | Outline definition inside `otlt`; GEN_4 reference stub |
| `BMRK` | `bmrk` | style | |
| `BMP` | `bmp ` | style (bitmap) | Bitmap record (dimensions, pixels, optional `RI` alpha block); GEN_4 reference stub into `Bitmaps.dat` |
| `OSFP` | `osfp` | style | |
| `LODA` | `loda` | geometry/object | The shape: sub-table container keyed by shape type; fill/outline by id reference; GEN_4 reference stub |
| `SPID` | `spid` | geometry/object | Object identity (GUID); GEN_4 reference stub |
| `SPND` | `spnd` | geometry/object | Observed in v3 sample, inside `LIST/obj ` |
| `FLGS` | `flgs` | geometry/object | Visibility/lock bytes; inline even in GEN_4 |
| `BBOX` | `bbox` | geometry/object | Bounding box; GEN_4 reference stub |
| `OBBX` | `obbx` | geometry/object | Oriented bounding box; GEN_4 reference stub |
| `USDN` | `usdn` | geometry/object | |
| `TXSM` | `txsm` | geometry/object | Text + styles; layout shifts by version, JSON styles from v16 (UTF-16) / v17+ (UTF-8); GEN_4 reference stub |
| `TXTJ` | `txtj` | geometry/object | Text companion chunk; GEN_4 reference stub |
| `VPAT` | `vpat` | geometry/object | |
| `BMPF` | `bmpf` | geometry/object (bitmap) | |
| `PPID` | `ppid` | geometry/object | |
| `PPDT` | `ppdt` | geometry/object | |
| `FTIL` | `ftil` | transform | Transform-related; GEN_4 reference stub |
| `TRFD` | `trfd` | transform | Object transform; GEN_4 reference stub |
| `ICCD` | `iccd` | color profile | ICC profile data inside `iccp`; GEN_4 reference stub |

### LIST tokens (structural nodes)

The LIST type is the four bytes after the `LIST` chunk header.

| Token | FourCC | Category | Notes |
|---|---|---|---|
| `CDR` | `CDR ` / `CDRC` / `CDRD` | form | RIFF form type in v3 / v12 / v13 samples; matched on the `CDR` prefix |
| `DOC` | `doc ` | structure | Observed in v3 sample (trailing space) |
| `PAGE` | `page` | structure | Observed in v3 sample |
| `GOBJ` | `gobj` | structure | Observed in v3 sample, inside `LIST/page` |
| `LAYR` | `layr` | structure | Observed in v3 sample, inside `LIST/gobj` |
| `LGOB` | `lgob` | structure | |
| `OBJ` | `obj ` | structure | Observed in v3 sample (trailing space), inside `LIST/layr` |
| `GRP` | `grp ` | structure | |
| `UIL` | `uil ` | structure | |
| `CLO` | `clo ` | structure (color) | |
| `BPFT` | `bpft` | structure (bitmap) | |
| `BMKT` | `bmkt` | structure | |
| `BMPT` | `bmpt` | structure (bitmap) | Bitmap collection; holds `bmp ` records |
| `NPPS` | `npps` | structure | |
| `CMPR` | `cmpr` | config | Compressed subtree: two deflate parts, part 2 is the chunk-size table for part 1 (see parsing flow) |
| `STLT` | `stlt` | config | |
| `INFO` | `INFO` | config | Observed in v3/v12/v13 samples |
| `FILT` | `filt` | filter/style | Document fill table; shapes reference entries by `fill_id` |
| `FILC` | `filc` | filter/style | |
| `OTLT` | `otlt` | filter/style | Document outline table; shapes reference entries by `outline_id` |
| `TRFL` | `trfl` | filter/style | |
| `ICCP` | `iccp` | filter/style (color profile) | Observed in v12/v13 samples; holds the `iccd` chunk |

### Container constants

- Magics: `RIFF` (RIFF generations), `PK` (ZIP generations), `WL`
  (GEN_1). A deflated stream is recognised by the marker byte `0x78`.
- RIFF header: 12 bytes. Chunk header: 8 bytes (FourCC + size).
- RIFF padding rule: chunk payloads are padded to an even byte count.
- Compressed blocks inside `LIST/cmpr` carry the block marker `CPng`
  followed by the header bytes `01 00 04 00`.
- `DISP` palette: 1024 bytes = 256 colors × 4-byte stride.

## ZIP-era structure (v27)

Tree of a v27 document:

```
.
├── META-INF
│   ├── container.xml
│   ├── links.xml
│   ├── metadata.xml
│   └── textinfo.xml
├── color
│   ├── color.xml
│   ├── docPalette.xml
│   └── profiles
│       └── cmyk
│           └── uswebcoatedswop.icc
├── content
│   ├── data
│   │   ├── data1.dat
│   │   ├── masterPage.dat
│   │   └── page1.dat
│   ├── dataFileList.dat
│   └── root.dat
├── mimetype
├── previews
│   ├── page1.png
│   └── thumbnail.png
└── styles
    └── document.cdss
```

Note: our `sample-v27.cdr` additionally contains `font/fontTable.dat` and
`embed/embedding0`, which were not in the tree above. GEN_3 archives instead
carry the whole RIFF stream as one entry, `content/riffData.cdr`; GEN_4
splits it into `content/root.dat` (the skeleton tree) plus the extracted
payload files named in `content/dataFileList.dat`. The `font/` and `embed/` entries appear from around version 13 onward
(author's recollection; `TODO(erfan)`: verify the exact first version with
a sample).

## Previews

- WL and RIFF eras: no visible embedded preview.
- ZIP era: `previews/thumbnail.png` and `previews/page1.png` are plain PNG
  entries in the archive.

This matters for viewer builders: for older files there is no shortcut image to
extract; the document must actually be parsed and rendered.

## Fonts

In the ZIP generations, embedded fonts live in `embed/embedding*` entries
(no file extension), indexed by `font/fontTable.dat` (a small id + size
header). Each embedding is a segmented container: a 4-byte file header, then
size-prefixed sections — two headers, a pre-font header that carries the
font binary size, and finally the font segment itself. The stored font bytes
are XOR-obfuscated, apparently to protect the font content to a degree; after
de-obfuscation the payload is an ordinary font binary (TrueType, OpenType/CFF,
legacy `true`, or TrueType Collection, by its magic). This document states
only that structure; it does not publish keys or de-obfuscation details.
`TODO(erfan)`: in which versions/eras does embedded-font storage appear, and
does GEN_2/GEN_3 carry embeddings inside the RIFF tree instead?

## Sample files

Five boundary-version samples, created by us, same design intent, so container
differences can be compared on (nearly) constant content:

| File | Era | Why this version |
|---|---|---|
| `sample-v2.cdr` | WL | Last WL version |
| `sample-v3.cdr` | RIFF | First RIFF version |
| `sample-v12.cdr` | RIFF | RIFF, GEN_2 |
| `sample-v13.cdr` | RIFF | Last GEN_2 version; proves 13 is not ZIP yet |
| `sample-v27.cdr` | ZIP | Newest tested version, GEN_4 |

All five samples were created by the author and are published for study
and testing.

## Educational parser snippet

Reads the header and lists RIFF chunks or ZIP entries. Educational only — it
does not convert or render anything.

```python
import struct, sys, zipfile

def inspect(path):
    data = open(path, "rb").read()
    if data[:2] == b"PK":
        z = zipfile.ZipFile(path)
        print("ZIP container")
        print("mimetype:", z.read("mimetype").decode())
        for name in z.namelist():
            print(" ", name)
    elif data[:4] == b"RIFF":
        print("RIFF container, form type:", data[8:12])
        off = 12
        while off + 8 <= len(data):
            cid = data[off:off+4]
            size = struct.unpack("<I", data[off+4:off+8])[0]
            label = cid.decode("latin1")
            if cid == b"LIST":
                label += "/" + data[off+8:off+12].decode("latin1")
            print(f"  chunk {label!r} at {off}, {size} bytes")
            off += 8 + size + (size & 1)
    elif data[:2] == b"WL":
        print("WL container (versions 0-2 era)")
    else:
        print("Unknown signature:", data[:8])

inspect(sys.argv[1])
```

## Limitations and open questions

- Data-vs-reference is settled for the main chunks (GEN_4 stub list above);
  the remaining tokens still need confirmation — `TODO(erfan)`.
- WL-era internal structure beyond the fixed header is intentionally not
  documented here.
- Exact field layouts inside `loda` sub-tables, `fild`/`fill` tables and
  `txsm` per version are only sketched here, not tabulated.
- This document describes structure, not rendering. Correct conversion needs
  far more than this file contains.

## Disclaimer

Independent documentation project. Not affiliated with, endorsed by, or
connected to Corel. "CorelDRAW" and "CDR" are used nominatively, only to
identify the file format being documented. All samples were created by the
authors; no Corel code, assets, or internal documentation are included.

## Links

- Convert CDR online, free, no upload: https://flickconvert.com
- More format references: `awesome-file-formats` and `magic-bytes`
  (sibling repositories, same series: `x-specification`)

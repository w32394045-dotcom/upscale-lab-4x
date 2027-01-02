# upscale-lab-4x

4x super-resolution of page scans on **GitHub Actions runners** (CPU only) with
an ONNX model. One `workflow_dispatch` fans the pages out over up to 12 parallel
jobs, preserves the page order from `order.txt`, and publishes all outputs to a
durable **GitHub Release**.

Public repositories get **4 vCPU / 16 GB** runners and free minutes, which is why
this repo is public. Page images are never committed to git; inputs come from a
zip URL and temporary input zips are stored as release assets.

## Pipeline

```
plan      fetch input zip (or synthetic samples) -> list.txt (honors order.txt) -> N shards + matrix
upscale   one matrix job per shard: tile each page, run the ONNX model 4x, write PNG
merge     collect shard outputs in list.txt order ->
            <tag>-pages-4x-png.zip        raw 4x PNG pages (zip -0; includes order.txt)
            <tag>-pages-4x-raw-part*.zip  optional uncompressed-PNG pages, split < 2 GiB per part
            <tag>-a4-flate.pdf           lossless A4 PDF (PNG/Flate embedded)
            <tag>-a4-jpeg<q>.pdf         lossy A4 PDF for every q in jpeg_qualities
          upload all of them to one release (plus 14-day backup artifacts)
```

Model: [`4x-UltraSharpV2_fp32_op17.onnx`](https://huggingface.co/Kim2091/UltraSharpV2)
(downloaded by the job and cached with `actions/cache`).

## Page order

Put `order.txt` at the **root** of the input zip, one file name per line
(e.g. `cover.jpg`, `moe-011044.jpg`, ...). It is used verbatim for the upscale
list, the raw page zip and every PDF. The workflow logs
`using order.txt from the input zip` when this path is taken.

If `order.txt` is absent, the workflow falls back to sorting the image file
names. Hash names such as `moe-XXXXXX.jpg` **must not** rely on that fallback —
they would come out scrambled. Always supply `order.txt` when reading order
matters (manga EPUBs: take the OPF spine order).

## Usage

1. Zip the pages (with `order.txt`) and publish the zip somewhere the runner
   can download — e.g. a temporary release asset of this repo
   (`Releases -> Draft a new release -> attach the zip`).
2. `Actions -> upscale4x -> Run workflow`:

| input | meaning |
| --- | --- |
| `input_url` | URL of the input **zip** (empty = generate synthetic samples) |
| `shards` | number of shards, 1–20 (matrix runs at most 12 at once; default 10) |
| `tile` | tile size in pixels, 256 is the CPU/memory sweet spot, `0` = whole page |
| `overlap` | tile overlap, 16 keeps seams invisible |
| `make_pdf` | build the lossless PDF and the lossy JPEG PDFs |
| `runner` | `ubuntu-latest` (x86) or `ubuntu-24.04-arm` |
| `jpeg_quality` | legacy single JPEG quality when `jpeg_qualities` is empty (default 90) |
| `jpeg_qualities` | comma-separated JPEG qualities; default `20,40,50,70,85,90,92,95,98` (q20 is the extreme-compression tier) |
| `publish_release` | publish everything to a GitHub Release |
| `make_raw` | also publish uncompressed-PNG raw pages (split into `< 2 GiB` parts); default true |
| `release_tag` | release tag to publish into (empty = `run-<run_id>`) |

Outputs of a run:

* `out-<n>` — the 4x pages of that shard, PNG (artifacts, 2-day retention)
* Release assets (durable), named after the release tag:
  * `<tag>-pages-4x-png.zip` — `zip -0` container with losslessly compressed PNGs and `order.txt`
  * `<tag>-pages-4x-raw-part1.zip`, `part2`, ... — uncompressed PNGs (see below)
  * `<tag>-a4-flate.pdf` — lossless A4 PDF
  * `<tag>-a4-jpeg20.pdf`, `jpeg40`, `jpeg50`, `jpeg70`, `jpeg85`, `jpeg90`, `jpeg92`, `jpeg95`, `jpeg98` (or whatever `jpeg_qualities` lists)
* Backup artifacts: `pages-raw-png`, `pdf-flate`, `pdf-lossy-jpeg` (14 days).
  Artifacts expire — the Release is the durable copy.

### File formats: PNG, Flate, JPEG, RAW

* `pages-4x-png.zip` uses `zip -0` (no ZIP-level compression) but each page is a
  normal **lossless** PNG (zlib/DEFLATE). It is lossless, not raw pixels.
* `raw-part*.zip` is for truly uncompressed pixels: each PNG is re-saved with
  zlib level 0 (`tools/make_raw_png.py`), verified pixel-identical, and packed
  with `zip -0` (`tools/make_raw_zips.py`). The uncompressed set for vol06 is
  ~4.6 GB, so it is split into valid zip parts under 1.8 GB each (GitHub
  release assets must be < 2 GiB). Every part contains `order.txt`.
* `a4-flate.pdf` embeds the PNG streams losslessly (img2pdf).
* `a4-jpeg<q>.pdf` re-encodes pages as JPEG at quality `q` (lossy).

### How the compression tiers are produced

Every output starts from the **same ordered 4x PNG pages**; no tier re-runs the
upscaler. `tools/make_pdf.py` handles the lossy branch one page at a time:

1. Open the 4x PNG in Pillow and convert it to RGB.
2. Encode a temporary JPEG with `quality=q`, `subsampling=0` (4:4:4, no chroma
   subsampling) and `optimize=True` (optimized Huffman tables, still standard
   lossy JPEG compression).
3. Embed those per-page JPEGs with img2pdf using the same A4 contain layout and
   `order.txt`/`list.txt` order as the lossless version. There is no crop or
   stretch; the temporary JPEGs exist only inside the job and are deleted.

`q` is Pillow's JPEG quality setting (1–100). Lower values use coarser
quantization tables, so files get smaller while ringing, blocking and mosquito
noise around line art and text become stronger. **q20 is an extreme-size tier**
for testing the smallest end of the range; the higher-quality JPEGs and the
lossless Flate A4 PDF remain available for normal reading. `repack4x` runs
the same `make_pdf.py --jpeg-quality q` path against already-published PNG
pages and uploads the resulting PDF(s) to the same release.

### Adding formats to an existing release (no re-upscale)

* `Actions -> repack4x -> Run workflow` — build extra/replacement JPEG quality
  PDFs from the already-published `<tag>-pages-4x-png.zip` and upload them to
  the same release. Inputs: `release_tag`, `qualities` (e.g. `40,50,70,85`),
  `pages_url` (optional), `order_url` (optional; needed only if the pages zip
  has no `order.txt`), `runner`.
* `Actions -> rawpack4x -> Run workflow` — add uncompressed-PNG raw parts to an
  existing release. Inputs: `release_tag`, `pages_url` (optional), `order_url`
  (optional), `runner`.

Both re-download the published PNG pages and `gh release upload --clobber` into
the same release; nothing is uploaded from a local machine.

## Measured cost (public repo, 4 vCPU)

A 1086×1680 manga page becomes 4344×6720 and takes roughly **11–14 minutes** of
one runner (`tile=256`, `overlap=16`, 4 threads). Vol06 (52 pages, 12 shards;
11 shards created) took **~98 minutes** wall clock:

| output | size |
| --- | --- |
| `v06-4x-pages-4x-png.zip` | 669 MB |
| `v06-4x-a4-flate.pdf` | 668 MB |
| `v06-4x-a4-jpeg40.pdf` … `jpeg98.pdf` | 70 MB / 76 MB / 93 MB / 123 MB / 147 MB / 160 MB / 203 MB / 292 MB |
| `v06-4x-pages-4x-raw-part1/2/3.zip` | 1.78 GB / 1.78 GB / 1.06 GB |

The raw parts exist only because the vol06 upscaled pages came out as RGB PNGs
(~4.4 GB uncompressed) even though `upscale.py` can write grey pages as
1-channel PNGs. The merge job drops the uncompressed working folder after
packing so it fits on the 14 GB runner disk.

Vol07 (54 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2026-12-26 in **90.4 minutes** wall clock (run
`51917964616`, all 13 jobs green). Its release `v07-4x` has **14 assets**:

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v07-4x-a4-flate.pdf` | 521,944,611 | 521.94 | lossless |
| `v07-4x-a4-jpeg20.pdf` | 53,048,621 | 53.05 | extreme tier; 10.16% of Flate, 89.84% smaller |
| `v07-4x-a4-jpeg40.pdf` | 67,940,762 | 67.94 | 13.02% of Flate |
| `v07-4x-a4-jpeg50.pdf` | 74,009,214 | 74.01 | 14.18% |
| `v07-4x-a4-jpeg70.pdf` | 88,987,517 | 88.99 | 17.05% |
| `v07-4x-a4-jpeg85.pdf` | 115,683,054 | 115.68 | 22.16% |
| `v07-4x-a4-jpeg90.pdf` | 136,997,435 | 137.00 | 26.25% |
| `v07-4x-a4-jpeg92.pdf` | 147,972,442 | 147.97 | 28.35% |
| `v07-4x-a4-jpeg95.pdf` | 184,128,183 | 184.13 | 35.28% |
| `v07-4x-a4-jpeg98.pdf` | 259,958,349 | 259.96 | 49.81% |
| `v07-4x-pages-4x-png.zip` | 522,688,489 | 522.69 | lossless PNG pages + order.txt |
| `v07-4x-pages-4x-raw-part1.zip` | 1,791,310,427 | 1,791.31 | 21 pages, uncompressed-PNG |
| `v07-4x-pages-4x-raw-part2.zip` | 1,796,226,381 | 1,796.23 | 20 pages |
| `v07-4x-pages-4x-raw-part3.zip` | 1,109,297,641 | 1,109.30 | 13 pages |

All nine JPEG PDFs were built from the same 54 upscaled PNG pages and each has
54 A4 pages; q20 is the smallest PDF and is meant as an extreme-compression
option, not a replacement for the lossless release assets. Release metadata and
digests are archived in `work/vol07/release-v07-4x.json`.

Vol08 (54 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2026-12-26 in **97.2 minutes** wall clock (run
`51940358753`, 2026-12-26 19:20:37 → 20:57:51 CST; all 13 jobs green, head
`9e1206e2`). Individual shards took 57.6–83.8 minutes and the merge job
12.98 minutes. Its release `v08-4x` has **14 assets**, 6,982,520,698 bytes total:

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v08-4x-a4-flate.pdf` | 574,787,282 | 574.79 | lossless; 54 A4 pages |
| `v08-4x-a4-jpeg20.pdf` | 54,385,234 | 54.39 | extreme tier; 9.46% of Flate, 90.54% smaller (about 1/10.57), 22.16% smaller than q40 |
| `v08-4x-a4-jpeg40.pdf` | 69,870,844 | 69.87 | 12.16% of Flate |
| `v08-4x-a4-jpeg50.pdf` | 76,240,933 | 76.24 | 13.26% |
| `v08-4x-a4-jpeg70.pdf` | 92,042,718 | 92.04 | 16.01% |
| `v08-4x-a4-jpeg85.pdf` | 120,402,112 | 120.40 | 20.95% |
| `v08-4x-a4-jpeg90.pdf` | 143,137,645 | 143.14 | 24.90% |
| `v08-4x-a4-jpeg92.pdf` | 154,817,418 | 154.82 | 26.93% |
| `v08-4x-a4-jpeg95.pdf` | 193,225,766 | 193.23 | 33.62% |
| `v08-4x-a4-jpeg98.pdf` | 273,872,117 | 273.87 | 47.65% |
| `v08-4x-pages-4x-png.zip` | 575,608,481 | 575.61 | lossless PNG pages + order.txt |
| `v08-4x-pages-4x-raw-part1.zip` | 1,737,576,338 | 1,737.58 | 20 pages, uncompressed-PNG |
| `v08-4x-pages-4x-raw-part2.zip` | 1,725,809,895 | 1,725.81 | 20 pages |
| `v08-4x-pages-4x-raw-part3.zip` | 1,190,743,915 | 1,190.74 | 14 pages |

Vol08 plan logs again confirmed `using order.txt from the input zip`, `54 list.txt`,
and `shards=11 images=54`. The merge job cleanly re-encoded all nine JPEG tiers
(54 pages each) from the same 54 4x PNG pages; raw PNGs compressed with zlib
level 0 totalled 4,654,130,148 bytes (4.65 GB) across the three parts. The q20
asset was downloaded and its SHA256 matched the Release digest; PyMuPDF found
54 pages, every page A4 595.28×841.89 pt with one DeviceRGB `DCTDecode` image
(4x dimensions 3560×6720 up to 5056×7228). Release metadata/digests:
`work/vol08/release-v08-4x.json`; logs: `work/vol08/ci/`.

Vol09 source: `[Kmoe][別當歐尼醬了！]卷09.epub` (11,520,190 B), 54 spine pages;
the site metadata page `moe-008621.png` was dropped leaving **53 pages**. The
approved review PDF `test/out/vol09-clean.pdf` is 15,609,248 B and the
53 clean images are packed into `vol09-pages.zip` (15,636,396 B, 54 stored
entries = `order.txt` + 53 pages, per-entry SHA256 verified). Sixteen pages
carried site marks. Eleven pages overlapping artwork were repaired
generatively with **only `flux-3-image-klein`** (no other model); five
pure-blank-area cases were whitened locally without API per the user's
instruction (p2/p51 whole blank sheets, p49/p52 white-margin stamp boxes,
p11 below-border white area), and end page 53 kept only the original
`THE END / 結束` whitelist. Final clean OCR found 0 hits; all 53 embedded PDF
images match their clean files pixel-for-pixel. Evidence: `work/vol09/`.

Vol09 (53 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2026-12-29 in **89.7 minutes** wall clock (run
`52540407118`, 2026-12-29 22:22:40 → 23:52:24 CST; all 13 jobs green, head
`2c8cb3d6`). Individual shards took 34.9–78.28 minutes and the merge job
10.77 minutes. Its release `v09-4x` has **14 assets**, 6,809,571,944 bytes total:

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v09-4x-a4-flate.pdf` | 535,823,461 | 535.82 | lossless; 53 A4 pages |
| `v09-4x-a4-jpeg20.pdf` | 52,911,984 | 52.91 | extreme tier; 9.87% of Flate, 90.13% smaller (about 1/10.13), 21.95% smaller than q40 |
| `v09-4x-a4-jpeg40.pdf` | 67,788,549 | 67.79 | 12.65% of Flate |
| `v09-4x-a4-jpeg50.pdf` | 73,848,562 | 73.85 | 13.78% |
| `v09-4x-a4-jpeg70.pdf` | 88,869,444 | 88.87 | 16.59% |
| `v09-4x-a4-jpeg85.pdf` | 115,763,782 | 115.76 | 21.60% |
| `v09-4x-a4-jpeg90.pdf` | 137,317,411 | 137.32 | 25.63% |
| `v09-4x-a4-jpeg92.pdf` | 148,356,234 | 148.36 | 27.69% |
| `v09-4x-a4-jpeg95.pdf` | 184,927,913 | 184.93 | 34.51% |
| `v09-4x-a4-jpeg98.pdf` | 261,703,130 | 261.70 | 48.84% |
| `v09-4x-pages-4x-png.zip` | 536,588,027 | 536.59 | lossless PNG pages + order.txt |
| `v09-4x-pages-4x-raw-part1.zip` | 1,729,106,537 | 1,729.11 | 20 pages, uncompressed-PNG |
| `v09-4x-pages-4x-raw-part2.zip` | 1,778,158,746 | 1,778.16 | 20 pages |
| `v09-4x-pages-4x-raw-part3.zip` | 1,098,408,164 | 1,098.41 | 13 pages |

Vol09 plan logs confirmed `using order.txt from the input zip`, `53 list.txt`,
and `shards=11 images=53`. Merge re-encoded 53 pages for the lossless Flate PDF
and all nine JPEG tiers from the same 4x PNG set; raw PNGs (zlib level 0)
totalled 4,605,673,447 bytes (4.61 GB) across 20/20/13-page parts. The q20
asset was downloaded to `work/vol09/check/v09-4x-a4-jpeg20.pdf`; its SHA256
`be665bbabd8cdd62f1a577013b50089632fe6073d0a014f6a8c2971cb71ffbd3`
matched the Release digest. PyMuPDF found 53 pages, every page A4
595.28×841.89 pt with one DeviceRGB `DCTDecode` image (4x dimensions
3916×6568 up to 5056×7228, 20 distinct sizes). Release metadata/digests:
`work/vol09/release-v09-4x.json`; logs: `work/vol09/ci/`.

Vol10 source: `[Kmoe][別當歐尼醬了！]卷10.epub` (24,516,169 B), high-resolution
113-entry / 54-image EPUB.  The spine-28 site metadata sheet `moe-012015.png`
was dropped by `page_filter.py` → **53 printed pages** (numbers after old 28
shift down by one).  The filter now ignores ink components touching the image
frame, which had previously stretched a metadata page's bbox to the whole sheet.
The approved review PDF `test/out/vol10-clean.pdf` is 35,502,248 B; all 53
embedded images match clean pixel-for-pixel.  Nineteen pages carried marks
(printed pages 1, 2, 10, 11, 12, 13, 18, 20, 27, 28, 29, 31, 32, 34, 38, 45, 48,
51, 52).  Fourteen overlapping artwork/colour pages were repaired generatively
with **only `flux-3-image-klein`**; five pure blank-paper cases (2, 20, 34, 38,
45) were whitened locally without API under the user's blank-area instruction.
End page 53 (1800×2400) kept only the original `THE END / 結束` whitelist.
Bottom-band OCR found 0 hits on final clean; all 53 pages were also checked by
fixed-position grey-stamp template and enlarged visual review (OCR initially
missed 4 of the 19 marked pages, including heavily occluded p29 and p31).
Evidence: `work/vol10/`.

Vol10 (53 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2026-12-30 in **212.0 minutes** wall clock (run
`52558055127`, 2026-12-29 23:57:33 → 2026-12-30 03:29:35 CST; all 13 jobs green,
head `8a323e35`).  These higher-resolution pages took much longer than vol09:
individual shards took 79.42–163.82 minutes and the merge job 47.70 minutes
(packaging, ten PDFs and uploading 17 assets).  Its release `v10-4x` has
**17 assets**, 14,338,081,913 bytes total:

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v10-4x-a4-flate.pdf` | 1,024,807,813 | 1,024.81 | lossless; 53 A4 pages |
| `v10-4x-a4-jpeg20.pdf` | 101,537,327 | 101.54 | extreme tier; 9.91% of Flate, 90.09% smaller (about 1/10.09), 21.54% smaller than q40 |
| `v10-4x-a4-jpeg40.pdf` | 129,418,852 | 129.42 | 12.63% of Flate |
| `v10-4x-a4-jpeg50.pdf` | 140,950,588 | 140.95 | 13.75% |
| `v10-4x-a4-jpeg70.pdf` | 169,670,112 | 169.67 | 16.56% |
| `v10-4x-a4-jpeg85.pdf` | 221,428,296 | 221.43 | 21.61% |
| `v10-4x-a4-jpeg90.pdf` | 263,452,391 | 263.45 | 25.71% |
| `v10-4x-a4-jpeg92.pdf` | 285,112,319 | 285.11 | 27.82% |
| `v10-4x-a4-jpeg95.pdf` | 357,849,074 | 357.85 | 34.92% |
| `v10-4x-a4-jpeg98.pdf` | 510,595,937 | 510.60 | 49.82% |
| `v10-4x-pages-4x-png.zip` | 1,026,288,622 | 1,026.29 | lossless PNG pages + order.txt |
| `v10-4x-pages-4x-raw-part1.zip` | 1,746,145,322 | 1,746.15 | 9 pages, uncompressed-PNG |
| `v10-4x-pages-4x-raw-part2.zip` | 1,696,826,646 | 1,696.83 | 9 pages |
| `v10-4x-pages-4x-raw-part3.zip` | 1,755,225,776 | 1,755.23 | 9 pages |
| `v10-4x-pages-4x-raw-part4.zip` | 1,723,496,502 | 1,723.50 | 9 pages |
| `v10-4x-pages-4x-raw-part5.zip` | 1,711,114,074 | 1,711.11 | 9 pages |
| `v10-4x-pages-4x-raw-part6.zip` | 1,474,162,262 | 1,474.16 | 8 pages |

Vol10 plan logs confirmed `using order.txt from the input zip`, `53 list.txt`,
and `shards=11 images=53`. Merge re-encoded the same 53 high-resolution 4x PNG
pages into the Flate PDF and nine JPEG tiers; raw PNGs (zlib level 0) totalled
10,106,970,582 bytes (10.11 GB) and needed **six** parts of 9/9/9/9/9/8 pages
(larger pages need more <1.8 GB parts than earlier volumes). The q20 asset was
downloaded to `work/vol10/check/v10-4x-a4-jpeg20.pdf`; its SHA256
`933e2d421664aa74c2c81677c9b91fb7bf5bc227b1e75ebf0a00aef95d5ccec9`
matched the Release digest. PyMuPDF found 53 pages, every page A4
595.28×841.89 pt with one DeviceRGB `DCTDecode` image (4x dimensions
5780×9020 up to 7440×9920, 22 distinct sizes). Release metadata/digests:
`work/vol10/release-v10-4x.json`; logs: `work/vol10/ci/`.

Vol11 source: `[Kmoe][別當歐尼醬了！]卷11.epub` (19,708,240 B), 115-entry /
55-image EPUB.  Spine page 34 was the site metadata sheet `moe-000180.png`;
`page_filter.py` dropped it → **54 printed pages** (old spine numbers after 34
shift down by one).  The approved review PDF `test/out/vol11-clean.pdf` is
26,390,950 B; all 54 embedded images match clean pixel-for-pixel.  Sixteen
pages carried site marks (printed pages 1, 2, 9, 10, 11, 15, 20, 21, 25, 32,
35, 42, 43, 45, 48, 50).  Bottom-band OCR found only nine pages including the
end page and missed eight marked pages; two almost entirely occluded marks were
identified only by enlarged corner review (p9 on the white hem piping of a
black dress, p35 on the white edge of a black coat).  Fourteen pages were
repaired generatively with **only `flux-3-image-klein`**: 1, 9, 10, 11, 15,
20, 21, 25, 35, 42, 43, 45, 48, 50.  Blank-paper marks were whitened locally
without API: p2 was an otherwise entirely white sheet carrying two marks (one
teal/green and one grey), and p32 was an isolated grey stamp on white; p51 was
already pure white in the source.  End page 54 (1620×2160 `theendinfo.png`)
kept only the original `THE END / 結束` whitelist.  After Flux removal, the
flat fills on p20 and p25 were tone-calibrated to their exact surrounding
original grey levels, and p43/p48 were retried until enlarged plain and
contrast-enhanced review showed no remaining glyphs, rectangular tone patches
or shading bands.  Final clean has 17 changed pages; the other 37 are
byte-identical to orig.  Bottom-band OCR on all 54 clean pages found 0 site
marks.  Evidence: `work/vol11/`.

Vol11 (54 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2027-01-02 in **141.7 minutes** wall clock (run
`53265235808`, 2027-01-02 15:18:09 → 17:39:51 CST; all 13 jobs green, head
`0c1c3cae`).  Individual shards took 92.05–126.47 minutes and the merge job
14.92 minutes.  Its release `v11-4x` has **16 assets**, 10,944,915,864 bytes
total (about 10.94 GB decimal):

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v11-4x-a4-flate.pdf` | 751,526,677 | 751.53 | lossless; 54 A4 pages |
| `v11-4x-a4-jpeg20.pdf` | 80,130,613 | 80.13 | extreme tier; 10.66% of Flate, 89.34% smaller (about 1/9.38), 21.43% smaller than q40 |
| `v11-4x-a4-jpeg40.pdf` | 101,979,307 | 101.98 | 13.57% of Flate |
| `v11-4x-a4-jpeg50.pdf` | 110,879,919 | 110.88 | 14.75% |
| `v11-4x-a4-jpeg70.pdf` | 132,771,400 | 132.77 | 17.67% |
| `v11-4x-a4-jpeg85.pdf` | 171,450,460 | 171.45 | 22.81% |
| `v11-4x-a4-jpeg90.pdf` | 202,392,866 | 202.39 | 26.93% |
| `v11-4x-a4-jpeg92.pdf` | 218,201,619 | 218.20 | 29.03% |
| `v11-4x-a4-jpeg95.pdf` | 271,854,184 | 271.85 | 36.17% |
| `v11-4x-a4-jpeg98.pdf` | 386,443,307 | 386.44 | 51.42% |
| `v11-4x-pages-4x-png.zip` | 752,606,864 | 752.61 | lossless PNG pages + order.txt |
| `v11-4x-pages-4x-raw-part1.zip` | 1,783,881,690 | 1,783.88 | 13 pages, uncompressed-PNG |
| `v11-4x-pages-4x-raw-part2.zip` | 1,761,162,930 | 1,761.16 | 12 pages |
| `v11-4x-pages-4x-raw-part3.zip` | 1,790,722,406 | 1,790.72 | 12 pages |
| `v11-4x-pages-4x-raw-part4.zip` | 1,765,830,663 | 1,765.83 | 12 pages |
| `v11-4x-pages-4x-raw-part5.zip` | 663,080,959 | 663.08 | 5 pages |

Vol11 plan logs confirmed `using order.txt from the input zip`, `54 list.txt`,
and `shards=11 images=54`. Merge produced `done 54 uncompressed PNGs`; its
uncompressed-PNG raw parts contain 13/12/12/12/5 = 54 pages totalling
7,764,678,648 bytes (7.76 GB), each below 1.8 GB. The same 54 upscaled PNGs
became the Flate PDF and nine JPEG tiers. The q20 asset was downloaded to
`work/vol11/check/v11-4x-a4-jpeg20.pdf` (an initial HTTP transfer stopped at
43,785,408 bytes and was resumed with curl; the final file is complete); its
SHA256 `a7c84e96f010ee5d81369ff44dfc19d42227ca0f3ba511c1d240025f5b0e3a0e`
matched the Release digest. PyMuPDF found 54 pages, every page A4
595.28×841.89 pt with one DeviceRGB `DCTDecode` image (4x dimensions
5040×7600 up to 6480×8640, 22 distinct sizes; p1 6048×8640, p54 6480×8640).
Release metadata/digests: `work/vol11/release-v11-4x.json`; logs:
`work/vol11/ci/`.

Vol12 source: `[Kmoe]別當歐尼醬了！卷12.epub` (21,213,620 B), 117-entry /
56-image EPUB.  Spine page 28 was the site metadata sheet `moe-010922.png`;
`page_filter.py` dropped it → **55 printed pages** (numbers after old 28 shift
down by one).  The approved review PDF `test/out/vol12-clean.pdf` is
29,524,075 B; all 55 embedded images match clean pixel-for-pixel with no
page-order tie.  Twenty pages carried site marks (printed pages 1, 2, 3, 4,
11, 12, 14, 18, 19, 20, 22, 26, 30, 33, 39, 44, 46, 49, 50, 53).  Bottom-band
OCR hit only 13 of the 20 marked pages (plus the end page) and missed seven:
12, 19, 20, 22, 26, 33, 49.  Enlarged review of every page found all of them;
the stamps on p39 and p46 are partly hidden by solid black clothing, and p49
lies over black printed contact text.  Nineteen pages were repaired
generatively with **only `flux-3-image-klein`**:
1, 2, 3, 4, 11, 12, 14, 18, 19, 20, 22, 26, 30, 33, 39, 44, 46, 49, 53.
Blank-paper marks were handled locally without API: p50 is pure white paper
with only one grey stamp and was whitened to RGB255 (q100, 52,467 B); end page
55 (`theendinfo.png`, 1620×2160) kept only the original `THE END / 結束`
whitelist.  p1/p2 are coloured marks over cover art / panel borders and were
repaired generatively.  The first p12 Flux result passed numeric gates but
showed a pale rectangular tone patch on the grey garment; it was discarded and
a second prompt fixing the continuous mid-grey fill was used.  AI-fill tone
calibration (not local painting of content) aligned p2/p11/p18 to surrounding
flat grey tones.  Final clean has 21 changed pages; the other 34 are
byte-identical to orig.  All 55 clean pages were OCR-checked with 0 site-mark
hits, and enlarged plain plus contrast-enhanced crops were reviewed.
Evidence: `work/vol12/`.

Vol12 (55 pages, 12 shards requested → 11 created, `tile=256`, `overlap=16`,
`ubuntu-latest`) completed on 2027-01-02 in **141.5 minutes** wall clock (run
`53297337889`, 2027-01-02 20:27:49 → 22:49:17 CST; all 13 jobs green, head
`7c4787fe`).  Individual shards took 63.65–123.63 minutes and the merge job
17.18 minutes.  Its release `v12-4x` has **16 assets**, 11,488,720,070 bytes
total (about 11.49 GB decimal):

| output | bytes | decimal MB | note |
| --- | ---: | ---: | --- |
| `v12-4x-a4-flate.pdf` | 858,381,297 | 858.38 | lossless; 55 A4 pages |
| `v12-4x-a4-jpeg20.pdf` | 84,283,976 | 84.28 | extreme tier; 9.82% of Flate, 90.18% smaller (about 1/10.18), 21.86% smaller than q40 |
| `v12-4x-a4-jpeg40.pdf` | 107,857,399 | 107.86 | 12.57% of Flate |
| `v12-4x-a4-jpeg50.pdf` | 117,584,033 | 117.58 | 13.70% |
| `v12-4x-a4-jpeg70.pdf` | 141,461,343 | 141.46 | 16.48% |
| `v12-4x-a4-jpeg85.pdf` | 183,750,969 | 183.75 | 21.41% |
| `v12-4x-a4-jpeg90.pdf` | 217,847,336 | 217.85 | 25.38% |
| `v12-4x-a4-jpeg92.pdf` | 235,598,587 | 235.60 | 27.45% |
| `v12-4x-a4-jpeg95.pdf` | 296,123,924 | 296.12 | 34.50% |
| `v12-4x-a4-jpeg98.pdf` | 426,928,226 | 426.93 | 49.74% |
| `v12-4x-pages-4x-png.zip` | 859,617,591 | 859.62 | lossless PNG pages + order.txt |
| `v12-4x-pages-4x-raw-part1.zip` | 1,698,513,543 | 1,698.51 | 12 pages, uncompressed-PNG |
| `v12-4x-pages-4x-raw-part2.zip` | 1,767,883,216 | 1,767.88 | 12 pages |
| `v12-4x-pages-4x-raw-part3.zip` | 1,796,911,920 | 1,796.91 | 12 pages |
| `v12-4x-pages-4x-raw-part4.zip` | 1,699,338,886 | 1,699.34 | 12 pages |
| `v12-4x-pages-4x-raw-part5.zip` | 996,637,824 | 996.64 | 7 pages |

Vol12 plan logs confirmed `using order.txt from the input zip`, `55 list.txt`,
and `shards=11 images=55`. Merge produced `done 55 uncompressed PNGs`; its
uncompressed-PNG raw parts contain 12/12/12/12/7 = 55 pages totalling
7,959,285,389 bytes (7.96 GB), each below 1.8 GB. The same 55 upscaled PNGs
became the Flate PDF and nine JPEG tiers. The q20 asset was downloaded to
`work/vol12/check/v12-4x-a4-jpeg20.pdf`; its SHA256
`db6d567bcb2c848a46567e1145dad50ed1f92303bd41c8c95ffd759d26aa18be`
matched the Release digest. PyMuPDF found 55 pages, every page A4
595.28×841.89 pt with one DeviceRGB `DCTDecode` image (4x dimensions
5040–6480 wide by 7828–8640 high, 21 distinct sizes; p1 6048×8640, p55
6480×8640). Release metadata/digests: `work/vol12/release-v12-4x.json`;
logs: `work/vol12/ci/`.

Tuning notes:

* `tile` bigger → fewer boundary pastes but quadratic CPU cost; 256 was ~24 s per
  tile on these runners, 192 and 128 are not faster per pixel.
* `tile=0` (whole page) is the fastest per pixel but needs ~1.5 GB per page and
  makes one long step; only use it for small pages.
* Artifacts count toward the repo storage quota — delete old runs when done:
  `Actions -> the run -> artifacts` or `DELETE /repos/{owner}/{repo}/actions/artifacts/{id}`.

## Local use

```bash
pip install onnxruntime numpy opencv-python-headless pillow img2pdf
curl -L -o models/4x-UltraSharpV2_fp32_op17.onnx \
  https://huggingface.co/Kim2091/UltraSharpV2/resolve/main/4x-UltraSharpV2_fp32_op17.onnx

python3 tools/upscale.py --indir input --outdir out --list list.txt \
  --model models/4x-UltraSharpV2_fp32_op17.onnx --tile 256 --overlap 16 --threads 4
python3 tools/make_pdf.py --dir out --list list.txt --out book-4x-a4.pdf --paper A4
python3 tools/make_pdf.py --dir out --list list.txt --out book-4x-jpeg90.pdf --paper A4 --jpeg-quality 90
python3 tools/make_raw_png.py --src pages --dst pages-raw
python3 tools/make_raw_zips.py --dir pages-raw --order order.txt --out-dir . --prefix raw-pages --max-bytes 1800000000
```

`tools/make_samples.py` writes three synthetic pages, so the whole pipeline can
be tried without any external input.

## Files

```
.github/workflows/upscale.yml   plan -> matrix -> merge -> release (all formats)
.github/workflows/repack.yml    add/replace JPEG quality PDFs in an existing release
.github/workflows/rawpack.yml   add uncompressed-PNG raw parts to an existing release
tools/upscale.py                tiled 4x inference (ONNX Runtime, CPU)
tools/split_shards.py           split list.txt into shard files + emit the matrix JSON
tools/make_pdf.py               A4 PDF from upscaled pages (img2pdf; optional JPEG quality)
tools/make_raw_png.py           re-save PNG pages at zlib level 0, pixel-identical
tools/make_raw_zips.py          split uncompressed PNG pages into < 2 GiB stored zips
tools/make_samples.py           dependency-free synthetic test pages
```

## Notes

* Tiles are cut with overlap and only the inner part of each tile is written back,
  so the output has no visible seams.
* 4x of a 1080×1680 page is 4320×6720, i.e. about A4 at 600 dpi — which is what
  the PDF layout targets (contain fit, no crop).
* The workflow never commits images to git: inputs come from `input_url`, outputs
  are run artifacts plus release assets.
* The workflow files are pushed through the GitHub git-data API in this
  environment (`push_wf.ps1` / `push_multi.ps1`); plain `git push` stalls.
* Default dispatch now builds all nine JPEG qualities (including the q20 extreme-compression tier) and the raw parts in one
  run, so future volumes publish everything to a single release in one pass.

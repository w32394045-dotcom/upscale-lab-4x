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
| `jpeg_qualities` | comma-separated JPEG qualities; default `40,50,70,85,90,92,95,98` |
| `publish_release` | publish everything to a GitHub Release |
| `make_raw` | also publish uncompressed-PNG raw pages (split into `< 2 GiB` parts); default true |
| `release_tag` | release tag to publish into (empty = `run-<run_id>`) |

Outputs of a run:

* `out-<n>` — the 4x pages of that shard, PNG (artifacts, 2-day retention)
* Release assets (durable), named after the release tag:
  * `<tag>-pages-4x-png.zip` — `zip -0` container with losslessly compressed PNGs and `order.txt`
  * `<tag>-pages-4x-raw-part1.zip`, `part2`, ... — uncompressed PNGs (see below)
  * `<tag>-a4-flate.pdf` — lossless A4 PDF
  * `<tag>-a4-jpeg40.pdf`, `jpeg50`, `jpeg70`, `jpeg85`, `jpeg90`, `jpeg92`, `jpeg95`, `jpeg98` (or whatever `jpeg_qualities` lists)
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
* Default dispatch now builds all eight JPEG qualities and the raw parts in one
  run, so future volumes publish everything to a single release in one pass.

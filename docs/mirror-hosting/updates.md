# Following a provider that keeps publishing: Spain's 2 m and 0.5 m models

2026-12-05. Spain is served at 5 m (`sources/catalogue/spain.py`, IGN's WCS). CNIG's download centre has the
finer models, as files only: the 2 m terrain and surface models (MDT02, MDS02, second coverage, 2015-2021, frozen)
and the 0.5 m ones (MDT50cm, MDS50cm, third coverage, 2022-2025), whose terrain model CNIG re-issues region by
region through 2027. The user downloaded all four, asked for "plan and architecture to implement updating mirror
with newer files", and for "a trial run of it by obtaining fresh java files for whole dataset" (2026-12-04).
[watch.md](watch.md) notices a provider's change; this page is how the files are followed from one CNIG list to the
next. Cutting them into mirror datasets is a later stage with its own plan: nothing here is cut or published yet.

## The provider

- **V1 and V2** (CNIG's MDT news of 2026-11-16, IDEE's blog on the third coverage, read 2026-12-04): V1 is
  provisional, from an automatic point classification (NPC01); V2 is "definitivo", from NPC02 and NPC03 with review
  and editing. V2 of the 0.5 m terrain was published on 2026-11-16 for five regions (Illes Balears, Comunitat
  Valenciana, Aragón, Región de Murcia, Islas Canarias; Aragón had no V1); the rest follow "progresivamente entre
  2026 y 2027". No V2 of the surface model was announced.
- **What the lists show** (the four lists of 2026-12-04 against those of 2026-11-05): V2 replaces V1 at the centre.
  6 696 V1 files are no longer listed, only 42 sheets list both, zone 31 is V2 only, and the Canaries' V2 is
  spelled `MDT50CM-REGCAN-H27-...` and `-H28-...` (V1: `REGCAN95`, zone 28 only; 38 western sheets moved to zone 27).
  The 2 m models and MDS50cm were unchanged (the same CNIG ids and size texts).
- **What V2 changes** (2026-12-05, the Canaries' sheets held in both versions, offline): of 328, 310 share V1's
  grid and 18 reach 10 m further north. Over the 310, read at 4 m, the per-sheet median of V2 minus V1 is 0.008 m
  and the per-sheet 95th percentile of the difference 0.11 m (the largest 6.6 m). The sheet with the most cliffs (on
  La Palma, half of its 1 m pixels at 45° or more), at full resolution: under 45° the versions agree within a few
  centimetres; on 60° and more V2 lies 0.56 m higher at the median and differs by over 2 m on 19 % of the pixels.
  The count of 1 m pixels at 45° or more hardly changes (V2 has 1 % more), but about 8 % of them change in each
  direction. At a wall of about 150 m, V1 has a clean step where V2 has a band about 10 m wide whose neighbouring
  0.5 m pixels lie anywhere between the wall's top and its foot: V2 keeps points of the face as ground (my reading).
  A search would likely take the band for anchors and obstacles: a prediction, not measured (the cut stage runs
  both versions through `--elevation-file`). One sheet chosen for its cliffs, not a rate for Spain.
- **The route.** The centre's page gives, after its human check, a JNLP basket (getting one is the user's manual
  step; one basket per product: a session holds at most 40 000 files for a registered user). The JNLP holds a
  download id; one GET of `generarFichero.do?codLicencia=<id>` (https) answers lines `URL|size in MiB|CNIG id`; each
  file is a plain GET from `ftpcdd.cnig.es`. The id is the user's (a registered account): it never reaches a file
  name, a row, a log or the repository, nor does anything of CNIG's Java client (`.claude/rules/bulk-fetch.md`).
- **The licence**: CC BY 4.0 (CNIG's licence text); a derived copy credits "Obra derivada de <product> <years>
  CC-BY 4.0 scne.es", the same words in its metadata. The products' ids on scne.es carry no V1 or V2.

## The user's decisions (2026-12-04 to 2026-12-08)

| Question | Answer |
| --- | --- |
| The fetch tool | "F1: extend tools/cdd_fetch.py (Recommended)" |
| The User-Agent sent to CNIG | "Java's, as the original client" |
| HEAD requests to `ftpcdd.cnig.es` | "No HEADs at all": only the list's GET and the files' GETs, as the original client |
| A mail to CNIG | "No mail" |
| The products | "All four; sizes after sample cut (Recommended)" |
| 0.5 m stored as it is or averaged | "Native 0.5 m" |
| How a round of newer files reaches the mirror | "M1: new edition (Recommended)": a changed zone is cut again under a new folder name (U24) |
| The held files whose bytes fit no list's size text (9 321 when asked; below) | "keep them, if possible veriffy againts other sources" |
| (2026-12-05) A file fitting the size texts of two lists that give different CNIG ids | "Decide when a case appears" |
| (2026-12-05) Sheets keyed by their zone (a zone-moved V1 counts as gone) | "In the cut stage's plan (Recommended)" |
| (2026-12-05) Files CNIG replaces with no list change, no HEAD sent | "run small test with head": one test from a script (below); the tool still sends no HEAD |
| (2026-12-05) With the HEAD test's numbers | "GET 6 files, compare (Recommended)", then "Check 20 more, then keep (Recommended)": all identical (below), so the held copies are kept and nothing is fetched again; the cut reads their old CRS codes as the current ones |
| (2026-12-05) The fetch's stop on five failures from the download's zero-start files | "Change tool now, restart if it stops (Recommended)"; narrowed to a zero start of an id already known to start so |
| (2026-12-08) Held files the fetch moved aside for a changed list entry whose new copy came damaged | "Restore them as current (Recommended)": `spain-restore` puts each held copy back under the listed version, a kept row ("older heights" where the grid or nodata changed); not asked again |
| (2026-12-08) Later rounds: a new copy checked before it displaces a held one | "Check first, then replace (Recommended)": a new version of a held whole file waits in `new/` until `spain-check` decodes it (built 2026-12-08; the running fetch is an older copy without it) |
| (2026-12-08) A fetched file found damaged | "Mark them damaged as served (Recommended)": `spain-check` records it so at once; a second fetch does not ask it, `--retry-served` does |

## The fetch area

`<inputs>/spain/`, beside the data, never in the repository; the format `tools/mirror_tiles.py` reads
(`Fetched`), set out in `tools/cdd_fetch.py`'s docstring: `lists/` (every list answer as it came, named by the time
it was taken: the provider's history), `manifest.jsonl` (the files wanted now), `done.jsonl` (the files held,
appended; the last row of an id holds), `<collection>/<folder>/<id>.tif`, `old/` (a held file moved aside
before a newer version or a damaged row: never overwritten or deleted by the tool; only `spain-restore` moves a held
copy back out), `restore.jsonl` (the restore's journal, written before each move), `new/` and `incoming.jsonl` (a
new version of a held whole file, waiting there for its check: the held file and its row stay as they are; while it
waits `mirror_tiles` reports the id as "a newer version in the manifest", so a round is cut only after `spain-check`
has settled every waiting copy). A collection is one product in
one UTM zone (`mdt50-h30`, ...): one CRS per mirror dataset. A file's version is CNIG's id and the list's size
text: a file issued again under its name is a newer version until it is fetched.

## A round, step by step

| Step | Command | What it does | On real data |
| --- | --- | --- | --- |
| 1 | `tools/raster_inventory.py scan <download> --out <file>` | every file of a download: size, magic, sha256, header, every block decoded and each DEFLATE block's checksum checked; never writes under the folder | 2026-12-04: 51 684 files |
| 2 | `cdd_fetch.py spain-lists --jnlp <file> ...` (`--import` for a list kept before) | one GET per JNLP; the answers kept in `lists/` | 2026-12-04: 4 requests |
| 3 | `cdd_fetch.py spain-adopt --from <download> --inventory <file> --list <kept list> ...`, then again with `--link` | takes the user's good files by hard links (same volume, nothing copied or moved); the lists oldest first by when each was answered; a file is recorded under the newest list whose size text its bytes fit, else the oldest; damage beyond doubt gets a damaged row, so the fetch never accepts those bytes again | 2026-12-04: 49 460 taken, 2 190 damaged rows |
| 4 | `cdd_fetch.py spain-diff` | reports new, changed, superseded, gone, damaged and same per collection, and the bytes to fetch; changes nothing | 2026-12-04: 1.56 TiB to fetch, 698 gone |
| 5 | `cdd_fetch.py spain-plan [--allow-gone N]` | writes the manifest; refuses to drop held files no longer listed unless their count is given | 2026-12-04: 57 950 rows |
| 6 | `cdd_fetch.py spain-fetch` | one file at a time with a pause, `.part` then rename; Content-Length and the TIFF magic checked, ETag, Last-Modified and sha256 recorded; resumes after a stop; a file served without the TIFF magic fails, and five failed files in a row stop the run (exit 4), except a file whose first 8 bytes are zero when its earlier copy started so too: a "damaged as served" row at once; a new version of a held whole file goes to `new/` and waits for step 7, and an id with a copy waiting is not asked again until step 7 has settled it | 2026-12-04 to 2026-12-17, about 2 MB/s, 57 252 of 57 252 (the tool of d80026e0, without that exception, until a stop on 2026-12-09; from 2026-12-10 that of 9eed6d48); two stops, each restarted on the user's word: HTTP 403 for five files in a row (one file fetched a day later came whole) and a reboot of the PC; the end-of-run retries took every failed id at full length |
| 7 | step 1 on the **whole area** (the fetched files, `new/` and the held files), then `cdd_fetch.py spain-check --inventory <file>`, before any new `spain-plan` | marks each fetched file decoded or damaged; a damaged one (a failed decode, zeros, or a header unreadable for its own sake) is moved to `old/` and recorded "damaged as served" at once (the user's decision of 2026-12-08), so the fetch does not ask it again; a copy waiting in `new/` takes the held file's place when it decodes, else the held copy is kept (a kept row; only on the held copy's own decoding line in the same inventory); CNIG may repair a damaged file with no new list (below): `spain-fetch --retry-served` asks again | 2026-12-17: the inventory of the 15 124 fetched files only (nothing waited in `new/`, so no held file needed a new read): 13 509 decoded, 1 615 damaged as served and moved to `old/`; 2026-12-18, after `--retry-served`: 335 decoded, 765 damaged as served again |
| 7b | `cdd_fetch.py spain-restore --inventory <the fetched files'> --inventory <the download's> [--json <file>]`, then again with `--apply` | puts back the held copies the fetch moved aside when the new copy came damaged (a "damaged as served" row) or failed with a zero start after the newest plan; each a kept row under the listed version; the report names every id and why; before any new `spain-plan` | 2026-12-17: 518 restored as kept rows (507 whose served copy is damaged, 11 with older heights), each re-hashed at its path; the 4 that had failed with a zero start came whole at the end of the run, so nothing else was put back; 1 101 damaged as served with no held copy |
| 8 | `spain-diff` again, then `spain-fetch` again | "same" or "kept" for every file but the damaged as served; a fetch that asks only the files that failed with no row: the trial's pass | 2026-12-17: new, changed, missing and waiting 0; same 55 633, kept 518, damaged as served 1 101; 0 MiB to fetch, so a second fetch would ask nothing (not run). Passed, but for the 1 101 sheets CNIG serves damaged; 2026-12-18, after the retry: same 55 968, kept 518, damaged as served 766 |
| 9 | the cut as a new edition (M1), `mirror_publish.py verify`, publish, the catalogue | | a later stage |

## What the trial found

- **The user's download**: 792 files start with zeros, 1 398 fail to decode, 9 are sparse, 1 has an unreadable
  header; 47 119 were verified block by block; 2 365 are uncompressed (no checksum to verify: decoded, not verified).
- **CNIG replaces files under their name, and the list follows late or not at all.** Between the lists of
  2026-11-05 and 2026-12-04, 2 018 size texts changed while the held bytes fit the old text (1 406 of those files
  damaged on disk: re-issued, the fetch takes them again), and 1 889 changed to fit the bytes held (the user had
  the newer file before the list gave its size). Hence spain-adopt's rule of the newest fitting list. The list does
  not always follow: the 8 MDS50CM files fetched again so far (5 that fail to decode in the user's copy, 3 with no
  block of full resolution written) came at sizes the list does not give (the 5 from 17 to 86 % larger;
  Last-Modified 12 and 13 Nov 2026), while each user's copy fits the size text and both lists give the same CNIG id
  and size text. One of those copies was written 13 days after the served file's Last-Modified, so that header
  does not tell when a file reached the server.
- **How many held files CNIG now serves at another size** (one HEAD test on the user's word, 2026-12-05: 108
  requests from a script, the tool sends none; for the 8 files above the HEAD's size and ETag were the fetched
  file's). Of 20 held files per stratum, chosen at random: MDT02 and MDS02 20 and 20 the same size; the zone-30
  MDT50cm files whose bytes fit no size text 20 the same (their texts are stale, the copies current); MDS50cm files
  that fit their text 20 of 20 at another size (6 by exactly 6 bytes less, 14 by -15 % to +79 %, Last-Modified 12
  and 13 Nov 2026); MDT50cm V1 files that fit their text 11 of 20 (7 by 6 bytes less, 4 by +21 % to +57 %, all in
  zone 29). A size compare is a lower bound of the files replaced, and it cannot tell new heights from a new
  encoding.
- **What a replacement changes** (six of those files fetched on the user's word and compared with the held copies,
  2026-12-05: three MDS50cm and one MDT50cm with large size changes, two of the 6-byte ones): the heights are
  equal on every cell of all six (same grid, same nodata cells). The encoding changed: the CRS tag (EPSG:3041 and
  3042, the axis-swapped "N-E" codes of UTM 29 and 30, a WKT of the same, EPSG:32628 for a Canary sheet, now
  EPSG:25829, 25830 and 4083), the predictor dropped, an uncompressed striped file now a tiled DEFLATE file with
  overviews; the 6-byte ones only the CRS code. One Canary file's origin moved by 0.09 mm. Twenty more, on the
  user's word (twelve MDS50cm in zones 28, 30 and 31, two zone-29 MDT50cm, six of the 6-byte ones): the heights equal
  wherever both files decode, all twenty, but two of the served files do not decode in part (3 072 and 4 096 rows)
  where the held copies decode whole. So 0 of 26 replaced files with other heights (under about 11 % could differ,
  95 %, by the rule of three), and a replacement can be worse than the copy it replaces. Hence the user's decision
  below: the held copies are kept.
- **9 368 held zone-30 MDT50cm files fit no list's size text** (kept, the user's decision): they share one encoding
  (EPSG:25830, no predictor, one block of CNIG ids) with the 1 888 files whose size texts CNIG corrected; a sample
  of 20 agrees with the MDT02 at a median of 0.13 m (fitting files 0.18 m). My reading: CNIG re-encodes and corrects
  the size texts in batches, so these texts are stale; 20 of 20 such files are served at the held size (below). In a median of 1.7 % of their pixels the terrain lies over
  the same sheet's MDS50cm by more than 0.5 m (fitting files 0 %).
- **CNIG serves damaged files** (2026-12-05, the first 532 fetched): 70 of the Canaries' 524 V2 files fail to decode
  (13 %), each sha256 equal to the one taken of the stream as it came. The four looked at each hold one run of zeros,
  exactly 4, 8, 24 and 36 MiB long, starting at a 4 KiB boundary; four of the user's damaged files of a month
  earlier, fetched by another program, look the same. My reading: the holes are in the files on CNIG's server, not
  in the transfer. The 5 damaged ones fetched again so far came whole, as files of another size (above): CNIG
  repaired them without a word in the list.
- **The fetched files checked early** (2026-12-08, every one of the 5 195 fetched by then, read-only, each sha256 the
  stream's): 1 066 damaged (98.5 GB). Two looked at hold one run of zeros of 136.000 MiB in a 146 MB file and 92.000
  MiB in a 103 MB one: CNIG serves files of which little more than the header and the tail is written. Zone-29
  MDT50cm 116 of 120; files with a Last-Modified of November 2026 a third, of June 2026 under 1 %. The download's 787
  zero-start files the fetch reached came whole but one: CNIG had issued them again.
- **A changed list entry does not mean a better file.** The fetch moved 602 held whole files aside because their
  size text had changed, and 518 of the new copies came damaged (4 more failed with a zero start): the user's good
  copies were displaced, intact in `old/` (each sha256 checked). Hence the restore (step 7b) and, for later rounds,
  the check before a held file is displaced. All 602 show the re-encoding seen above in their headers. Of the 84 new
  copies that decode, 77 hold heights equal to the held copy's; 7, whose nodata changed from -32767 to -9999 (18 of
  the 602 in all, some 20 rows taller), hold other heights (over 1 m on 4 to 21 % of the cells; one compared cell
  by cell: same transform, no whole-pixel offset makes them equal): CNIG re-processed them under the V1 name.
- **The trial's end** (2026-12-17). Of the 15 124 files fetched, 1 615 are damaged as served (11 %), every one
  MDT50cm terrain: zone 29 116 of 120, zone 28 121 of 1 109, zone 31 540 of 2 355, zone 30 830 of 11 480, the
  Canaries' zone 27 8 of 52; the 8 MDS50cm fetched decode. By Last-Modified: November 2026 929 of 2 821, August 500 of
  1 886, October 129 of 2 537, July 40 of 2 247, June 17 of 5 631. CNIG repairs files between two fetches: 9 ids
  served damaged or with a zero start between 2026-12-04 and 2026-12-09 came whole on 2026-12-17 (among them the 4
  zero starts whose held copies had been displaced, so their served copies stand). Both writing steps were first
  run with every write intercepted, since `spain-check` has no report of its own: the real check's 1 615 moves and
  the restore's report were the same. The area after the gate: 55 633 listed files held and decoded, 518 kept, and
  1 101 sheets with no usable copy (zone 31 540, zone 30 432, zone 28 121, zone 27 8), which only
  `spain-fetch --retry-served` asks again.
- **The retry** (2026-12-18, on the user's word). `spain-fetch --retry-served` asked the 1 101 again (100 GB in about 15
  hours); one came with its first 8 bytes zero three times and stays failed. Of the 1 100 fetched, 335 decode (zone 30
  334, zone 28 1) and 765 came damaged again. Only one had a new ETag (issued again on 2026-12-15): the other 334 whole
  copies have the ETag, Last-Modified and size of their damaged first copy, and so have 213 damaged ones whose bytes
  differ from the first time. The file on the server did not change there, so the damage arose between it and the disk,
  and another retry may bring such a file whole. 548 (all 540 of zone 31 among them) came byte for byte as the first
  time: damaged, by all signs, in CNIG's own file; 4 had no earlier fetched copy. A copy served again with the same
  damaged bytes goes to `old/` beside the first as `.2.tif` (548 copies, 54 GB): nothing in `old/` is overwritten. The
  check ran first with every write intercepted again, and the real one moved the same 765. The area after it: 55 968
  listed files held and decoded, 518 kept, and 766 sheets with no usable copy (zone 31 540, zone 28 120, zone 30 98,
  zone 27 8).

## What it cannot see

- A file CNIG replaces under its name with the same CNIG id and the same size text: no HEAD is sent (the user's
  decision), so only a fetch of it shows (its ETag and Last-Modified are kept from the first fetch on). It happens,
  and often (the HEAD test above: most held MDS50cm files), so a held file may be an older encoding than CNIG
  serves, and a file "damaged as served" may be repaired with no new list. The 26 replacements compared changed
  only the encoding, so rounds keep the held files (the user's decision); a re-processing that changes heights
  under an unchanged list would go unseen until a file is fetched again.
- A file issued again under a new CNIG id whose size text still fits the held bytes (within 0.005 MiB): recorded
  under the newest list for now, so not fetched again; spain-adopt counts such files apart. Which list such a file
  belongs to is the user's open decision. In the lists of 2026-11 and 2026-12 no held file's CNIG id changed: every
  change was a size text.
- Damage the inventory cannot see: an uncompressed file decodes whatever its values (2 365 of the download).
- This round's fetch began with an older copy of the tool that moved a held copy aside before the new one was
  checked: damaged new copies displaced 518 good ones until `spain-restore` put them back (2026-12-17). From the next
  round the new copy waits in `new/` for its check.
- A file kept by the restore is not asked again (the user's decision): a repair CNIG makes under the same list
  entry reaches the area only with another list entry for it.

## Left for the cut stage

- `tools/mirror_tiles.py` does not know manifest rows marked gone: a withdrawn V1 would be cut beside its V2.
- A sheet is keyed by its zone, so a V1 whose V2 is listed in another zone (38 Canary sheets from zone 28 to 27, 279
  zone-31 sheets whose V2 is in zone 30) counts as gone, not superseded: spain-plan needs `--allow-gone` for them,
  and their V1 rows stay in the old zone's manifest, marked gone.
- Zones: five CRSs (UTM 27 to 31, the Canaries in 27 and 28); within `mdt50-h28` V1 is tagged EPSG:3040 with
  nodata -32767, V2 EPSG:4083 with -9999, and some V2 sheets reach 10 m beyond their V1. The held copies carry
  older CRS tags than CNIG now serves for the same grid and heights (EPSG:3040-3043 "N-E", EPSG:32628, a WKT): the
  cut reads them as EPSG:258xx or 4083, never with swapped axes.
- V2's walls: whether the band of face points above changes the search's results (both versions of the La Palma
  sheet through `--elevation-file`), and if it does, whether the cut or the search deals with it; which version a
  sheet is cut from (V1 is no longer listed, but held for most sheets) is open.
- The re-processed V1 files (nodata -9999, above): the ones fetched whole hold CNIG's current heights; the kept rows
  marked "older heights" hold the earlier ones, so the cut must know which a sheet carries; whether the new
  processing also moved the grid by a fraction of a pixel is to be measured.
- The 766 sheets CNIG serves damaged (the retry, above) have no 0.5 m input: the cut leaves them out, so
  there the chain below takes the 2 m model, until `spain-fetch --retry-served` (on the user's word) brings whole
  copies.
- The 2 m models onto the 0.5 m chain (0.5 m where it exists, then 2 m, then today's 5 m, then `europe`), their
  resampling (docs/resampling.md), the sizes for the new disk from a sample cut, and the unverified files with
  suspect values (one MDS50cm file with -2.6e38, MDS02 zone-31 coastal files near -400 m).

# Licence texts kept by hand

`viewer/licences.mjs` (called by `build.mjs`) writes `dist/THIRD-PARTY-LICENSES.txt` from the licence files inside
the installed packages. The texts here are the ones no package folder holds. Each is its source's file, unchanged.

- `martini.txt`: https://github.com/mapbox/martini (its `LICENSE`, ISC). A whole block of the file, under the
  block's two heading lines, for code copied into `src/view3d`, which is no package.
- `pmtiles@4.5.0.txt`: https://github.com/protomaps/PMTiles/blob/main/LICENSE as read on 2026-12-02 (unchanged
  since the repository's commit 7d87883 of 2021-02-16). The npm package `pmtiles` ships no licence file (its
  `package.json` says BSD-3-Clause). The first lines are the repository's own, about its specification and samples.

A package's text is named `<name>@<version>.txt`, a scope's `/` written `__`. The version is part of the name on
purpose: after an upgrade the build stops until the text is read again at its source and the file renamed.

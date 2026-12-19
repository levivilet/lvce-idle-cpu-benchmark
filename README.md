# LVCE idle CPU benchmark

Reproducible idle CPU measurements for LVCE Editor and a small comparison set of
desktop editors. The benchmark downloads exact, checksum-pinned releases and
runs one editor per GitHub Actions runner.

This is an observation tool, not a ranking. Hosted runners are shared machines,
so results from different runs and editors are only comparable when the runner
image, protocol, and capture date are considered together.

The latest complete benchmark run is published at
[GitHub Pages](https://levivilet.github.io/lvce-idle-cpu-benchmark/). The report
includes every trial, its measurement source, run provenance, and downloadable
raw JSON for each editor. An incomplete or invalid matrix is not published.

## Measurement protocol

- Linux x86-64, Ubuntu 26.04, X11/Xvfb, one editor per runner.
- Downloads are described by `config/editors.lock.json`; every archive is
  verified before extraction. Profiles and XDG directories are temporary.
- LVCE Editor appears twice at the same pinned version: the regular release
  package and `lvce-memory-optimized`, the experimental
  [`--memory-optimized`](https://github.com/lvce-editor/lvce-editor/blob/main/packages/build/Build-Memory-Optimized.md)
  build published as `lvce-memory-optimized-<version>_amd64.deb`. It runs the
  shared process inside the main process and several workers inside the
  renderer worker. Both use the same launch arguments; update them together.
- Cursor is pinned to 3.35.11. Each trial initializes a fresh profile, seeds the
  pinned version's welcome-state keys in its SQLite storage, then opens the
  benchmark fixture. The trial starts settling only after a visible Cursor
  window title contains the fixture name.
- VS Code is pinned to 1.151.1. Each trial sets `editor.cursorBlinking` to
  `solid` in its isolated user profile before launch and waits for a visible
  window title containing the benchmark fixture before settling.
- [RSCode](https://github.com/rokartur/rscode), a native Rust/GPUI port of VS Code,
  is pinned to 1.151.0.4. The benchmark launches the release's native `rscode`
  binary directly with VS Code's isolated profile, extension-directory and
  `--disable-extensions` arguments. Like VS Code, each trial sets
  `editor.cursorBlinking` to `solid` and waits for a visible window title
  containing the benchmark fixture. Its extension host runs on the bundled Bun
  runtime as a child process and is included in the descendant CPU time. RSCode
  links WebKitGTK 4.1 and aborts at startup without one of its fallback UI fonts,
  so CI installs `libwebkit2gtk-4.1-0` and `fonts-dejavu-core`.
- Startup and settling happen before the idle interval. No keyboard, mouse, or
  file workload is sent during the interval.
- CPU time includes the editor's descendants. When a delegated cgroup is
  supplied through `CPU_CGROUP_PATH`, the benchmark reads its `cpu.stat` usage
  counter. GitHub-hosted runners normally do not provide a writable delegated
  cgroup, so CI uses a descendant-aware `/proc` CPU-tick sampler instead.
- 100% means one fully busy logical CPU for the whole interval. For example,
  250 ms of CPU time over a one-second interval is 25%. Values above 100% are
  valid when an application uses more than one logical CPU.
- An invalid counter, a backwards counter, an impossible interval, or an editor
  that exits during capture is recorded as an invalid trial; it is never
  presented as zero CPU usage. Raw counters, elapsed time, process source, and
  host metadata are retained in the JSON artifact.

The `/proc` fallback samples the complete process tree repeatedly and carries
forward the last observed CPU total when a short-lived child exits between
samples. This is less authoritative than cgroup accounting and is documented
as such in every result.

## Run locally

```sh
sudo apt-get update
sudo apt-get install -y python3 curl xz-utils xvfb xauth openbox \
  libgtk-3-0 libnss3 libgbm1 libxss1 libxtst6 libxkbcommon-x11-0 \
  mesa-utils mesa-vulkan-drivers libvulkan1 libasound2t64 openjdk-21-jre \
  fonts-dejavu-core libwebkit2gtk-4.1-0
python3 scripts/install.py
bash scripts/run.sh --editor lvce --repeats 3
python3 -m unittest discover -s tests
```

Local trials use a 180-second sample by default. Pass `--sample-seconds` to
override the capture duration for a run.

Use `python3 scripts/benchmark.py --help` for interval and editor options.
`CPU_CGROUP_PATH` can point at a readable cgroup directory containing
`cpu.stat`; otherwise the process-tree sampler is selected automatically.

## CI

Every CI trial measures idle CPU for 180 seconds. Pull requests run one trial per
locked editor after 5 seconds of settling, then run the accounting tests. Pushes,
scheduled runs, and manual runs use three fresh trials per editor, each after
10 seconds of settling, and upload raw JSON artifacts. The workflow intentionally does not claim
that a benchmark is complete when a trial is invalid.

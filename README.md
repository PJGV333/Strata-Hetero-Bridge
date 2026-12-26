# Strata-Hetero-Bridge

*[Español](README.es.md)*

Runs one large model on **two different AMD cards** with the engines of [Strata](https://github.com/Niko1221/Strata), Niko1221's project.
Bridge is a small layer on top: it compiles the official source for both GPU families in one program, applies a few small patches,
tests the result and only then makes it current. It is **not** an official Strata distribution, and it contains no engine and no model weights.

> **Experimental.** Developed and measured on a single PC: RX 9070 XT (gfx1201) + RX 6750 XT (gfx1031), Ryzen 9 7950X, 62 GB of RAM, Linux.
> Other combinations are untested. There is no stable release yet.

## How it works

```
Strata source (official tag) ──> patches/ ──> one program for gfx1201 + gfx1031 ──> tests ──> engines/current
                                                                                          └─ any failure: the current one stays
RX 9070 XT   attention, dense layers, KV, drafter, the most used experts
RX 6750 XT   more experts, computed where they are stored: only activations cross the PCIe bus
CPU + RAM    the remaining experts, and the conversations left aside
```

## Requirements
Linux, ROCm with `hipcc` for your cards (`/opt/rocm`), CMake, Ninja, Python 3.11+, systemd (for the memory limit), an official Strata
engine package for the first card (its ROCm libraries are reused) and the model's files.

## Install
```bash
git clone https://github.com/PJGV333/Strata-Hetero-Bridge && cd Strata-Hetero-Bridge
cp examples/local.json local.json      # where your models and the official engines are; Git ignores this file
python3 shb.py update                  # clones Strata, compiles, tests (about an hour) and activates
python3 shb.py run                     # OpenAI-compatible API at http://127.0.0.1:8095/v1
```
`dual.json` holds the shared settings and `local.json` overrides them. `examples/nemochonk-mxfp4.json` is the launch profile.

| Command | |
|---|---|
| `shb.py status`, `check` | what is compiled, what is current, whether there is a newer official version |
| `shb.py update [vX.Y.Z]` | compile, test, activate. It resumes if interrupted, and does nothing if the release does not touch this engine |
| `shb.py rollback` | back to the previous build |
| `shb.py build TAG --no-patches` | the official source as published |

## Compatibility

| Strata | Patches apply | Compiled and tested here |
|---|---|---|
| v0.2.42 | yes | yes, current |
| v0.2.43, v0.2.44 | yes (checked by CI) | no: this engine's source did not change |

## Measured results
NemoChonk-Nano-95B-A7B-Preview, BF16 + MXFP4 GGUF, 262,144-token context, `q8_0` KV, 2026-12-25. One PC, one engine at a time.

| | Unpatched | Patched |
|---|---:|---:|
| Requests completed in 10 min of mixed use | 34 | 85 |
| Decode in that session, first / last quarter | 53.9 / 56.3 tok/s | 56.8 / 60.6 tok/s |
| Back to a 27K-token chat: first token | 33 s | 0.25 s |
| Synthetic 7-turn coding task | 38.2 s | 35.2 s |
| Prompt of 37K tokens | 700–745 tok/s | 809 tok/s |
| RAM growth per request | ~4 MiB | 0.02 MiB |
| Quality checks (`probes/quality_suite.py` + pictures) | 34/43 | 34/43 |
| Questions over 184K tokens | not run | 8/8 |

The first row depends mostly on not rereading conversations. Details, causes and what did not work: [docs/INFORME-2026-12-25.md](docs/INFORME-2026-12-25.md) (Spanish).

## Patches
Three, in `patches/`, listed in `patches/manifest.json` with their purpose, versions, acceptance test and the condition for removing each.
They touch the server, a memory leak and a conversation cache; none changes the model's arithmetic. If one does not fit a new version, the build stops and the current one stays.

## Limitations
- The engine rejects `response_format` (strict JSON).
- Greedy output is not bit-identical between runs: experts round differently on CPU and GPU.
- Loading takes about 190 s from a SATA SSD.
- ROCm 7.10 sometimes fails at start (about 0.6 %); Bridge retries once.

## With a launcher
Bridge is a command-line tool. A desktop launcher only needs `shb.py run`, `check --json`, `update` and `rollback`; the server answers `GET /status` while it works.

## License and credits
Bridge is **GPL-3.0-or-later** (`LICENSE`). The files in `patches/nemochonk/` modify Strata's source and stay under its **MIT** license (`patches/LICENSE`), so they can go back upstream.
The engine is the work of Niko1221 and the Strata contributors. Model weights have their own licenses and are not distributed here.

# Helper card for NCX on AMD (experimental)

Strata's `strata-nemochonk` engine (NCX, GSQ-RCO files) can put part of the experts on a second card, but only on NVIDIA; on AMD the
interface is a stub. This folder implements it for two AMD cards, also of different families. It works and gives the same answers.
**It is not the recommended way to run NemoChonk**: on the tested PC one card is better overall.

RX 9070 XT + RX 6750 XT (PCIe 4 x4), IQ3_S, 262,144-token context, v0.2.44, 2026-12-25; one run per cell:

| | 9070 XT alone, 33.2 GiB of RAM pinned | 9070 XT alone, 26 GiB pinned | with the helper, 22.3 GiB pinned |
|---|---:|---:|---:|
| Decode, temperature 0 / 1 (tok/s) | 105.5 / 87.9 | 97.6 / 83.7 | **114.9** / 87.2 |
| Prompt of 15K tokens (tok/s) | **2069** | 2070 | 910 |
| 7-turn coding task (s) | **13.8** | 13.8 | 17.6 |
| 43 quality checks | 36 | not run | 36, the same 7 misses |

Why reading is slower: during a prompt the main card alone streams every expert over PCIe 5 x16 and computes it. With the helper, its
share is computed on the slower card, behind a x4 link, and those experts are no longer in RAM for the main card to take.
It can make sense with a PC short of RAM, a faster second link, or long answers to short prompts.

## Build
```bash
git apply extensions/ncx-peer/strata-v0.2.44.patch         # inside a clone of Strata at v0.2.44: 14 lines
cmake -G Ninja -S engine/src/nemochonk/hip -B b -DCMAKE_BUILD_TYPE=Release "-DNC_HIP_ARCH=gfx1201;gfx1031" \
  -DCMAKE_HIP_COMPILER=/opt/rocm/lib/llvm/bin/clang++ -DCMAKE_PREFIX_PATH=/opt/rocm -DNCX_PEER_HIP_DIR=<this folder>
cmake --build b --target ncx
```
Run it with `--peer-device 1 --peer-pool`. Only that mode exists here. `NCX_PEER_SKIP=<GiB>` leaves the most used experts to the main card.
Cards exchange activations through pinned RAM; there is no P2P. `ncx_peer_hip.cu` follows the structure of Strata's `ncx_peer.cu` (MIT).

Remove this folder when Strata supports two AMD cards in NCX.

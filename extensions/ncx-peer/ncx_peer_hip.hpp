// SPDX-License-Identifier: GPL-3.0-or-later
// What ncx_peer_hip.cu asks of the helper card's copy of the kernels (ncx_peer_kernels_hip.cu). Call with the helper card current.
#pragma once
#include <cuda_bf16.h>
#include <cuda_runtime.h>
#include <cstdint>
namespace bridge_peer {
void begin(bool gguf);
void experts(const void* tab, const int* ids, const __nv_bfloat16* z, int T, float clamp, const uint8_t* e8p, void* scratch, int c1, int c2, cudaStream_t st);
}

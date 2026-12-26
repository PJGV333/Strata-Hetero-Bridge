// SPDX-License-Identifier: GPL-3.0-or-later
// ncx_peer_kernels_hip.cu - Strata-Hetero-Bridge. A second copy of Strata's NCX kernels (MIT, unmodified) for the helper card.
// ncx_kernels.cu keeps scratch buffers and architecture choices in globals of namespace ncx, one set per process. Two different cards
// need two sets, so the same file is compiled again under another namespace. No kernel is written or changed here.
#define ncx ncx_helper
#include "ncx_kernels.cu"
#undef ncx
#include "ncx_peer_hip.hpp"

namespace bridge_peer {
void begin(bool gguf) {
    ncx_helper::set_gguf_iq_experts(gguf);
    ncx_helper::hip_iq_init_act_buf();
}
void experts(const void* tab, const int* ids, const __nv_bfloat16* z, int T, float clamp, const uint8_t* e8p, void* scratch, int c1, int c2, cudaStream_t st) {
    auto& sc = *static_cast<ncx_helper::ExpertScratch*>(scratch);       // same header, same layout as ncx::ExpertScratch
    if (c1 | c2) ncx_helper::set_gguf_iq_layer_codes(c1, c2);
    ncx_helper::launch_expert_prep(z, T, sc, st);
    ncx_helper::set_expert_rows(T);
    ncx_helper::launch_expert_pairs(static_cast<const ncx_helper::ExpDesc*>(tab), ids, nullptr, T * 10, 10, clamp, e8p, sc, st);
}
}  // namespace bridge_peer

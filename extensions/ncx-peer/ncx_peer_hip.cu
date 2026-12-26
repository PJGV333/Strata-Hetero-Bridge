// SPDX-License-Identifier: GPL-3.0-or-later
// ncx_peer_hip.cu - Strata-Hetero-Bridge. The helper card for Strata's NCX runtime on AMD, behind the interface of ncx_peer.hpp (Strata, MIT);
// it takes the place of ncx_peer_hip_stub.cpp in the build. Only --peer-pool: the helper holds a fixed share of the experts and computes
// them where they are; the main card keeps its own pool and the CPU the rest. The cards may be of different families.
// Activations go through pinned host memory (no P2P). The order of the sums is that of one card. Placement and staging follow ncx_peer.cu.
#include "ncx_peer.hpp"
#include "ncx_peer_hip.hpp"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <numeric>
#include <thread>

namespace ncx {
namespace {
#define PCK(x) do { cudaError_t e_ = (x); if (e_ != cudaSuccess) { char b_[400]; std::snprintf(b_, sizeof b_, "HIP %s at line %d: %s", #x, __LINE__, cudaGetErrorString(e_)); err = b_; return false; } } while (0)
#define PDIE(x) do { cudaError_t e_ = (x); if (e_ != cudaSuccess) { std::fprintf(stderr, "[ncx-peer] HIP error %s at line %d: %s\n", #x, __LINE__, cudaGetErrorString(e_)); std::exit(2); } } while (0)

struct Codes { int c1 = 0, c2 = 0; };
std::vector<Codes> g_codes;      // per MoE layer (GGUF packs: one pair of codecs per layer)

// k_expert_combine's arithmetic and order; the rows of the helper's experts come from its landing buffer
__global__ void k_combine_helper(const float* __restrict__ y0, const float* __restrict__ yp, const int32_t* __restrict__ ids, const float* __restrict__ wts,
                                 const uint8_t* __restrict__ own1, int K10, __nv_bfloat16* __restrict__ out) {
    const int t = blockIdx.x;
    for (int j = threadIdx.x; j < 768; j += blockDim.x) {
        float acc = 0.f;
        for (int k = 0; k < K10; ++k) {
            const size_t p = (size_t)t * K10 + k;
            acc = fmaf((own1[ids[p]] ? yp : y0)[p * 768 + j], wts[p], acc);
        }
        out[(size_t)t * 768 + j] = __float2bfloat16_rn(acc);
    }
}
}  // namespace

bool peer_plan_pool(const Pack& pack, uint64_t cap1, PeerPlan& out, std::string& err) {
    out = PeerPlan{};
    out.n_moe = (int)pack.moe_ids.size();
    out.n_exp = pack.n_experts;
    out.owner.assign(pack.experts.size(), 0);
    std::vector<int> order(pack.experts.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(), [&](int a, int b) { return pack.experts[(size_t)a].p_hit > pack.experts[(size_t)b].p_hit; });
    // NCX_PEER_SKIP=N (GiB, default 0): the hottest N GiB stay with the main card, which computes them faster; the helper takes the next ones
    const char* v = std::getenv("NCX_PEER_SKIP");
    double skip = v ? std::atof(v) * 1073741824.0 : 0.0;
    for (int g : order) {
        const uint64_t bytes = (pack.experts[(size_t)g].bytes + 255ull) & ~255ull;
        if (skip > 0) { skip -= (double)bytes; continue; }
        if (bytes > cap1 - out.bytes[1]) continue;
        out.owner[(size_t)g] = 1;
        out.bytes[1] += bytes;
    }
    if (!out.bytes[1]) { err = "no expert fits in the helper card"; out.out_of_room = true; return false; }
    return true;
}

bool peer_plan_owner(const Pack&, const uint64_t[2], double, PeerPlan&, std::string& err) { err = "on AMD the helper card needs --peer-pool"; return false; }

PeerExperts::~PeerExperts() {
    if (!inited_) return;
    cudaSetDevice(dev1_);
    cudaStreamSynchronize(s1_);
    for (void* p : {(void*)d_sec1_, (void*)d_tab1_, (void*)d_e8p1_, (void*)d_ids1_, (void*)d_lat1_, (void*)xs1_.zp, (void*)xs1_.zh, (void*)xs1_.h, (void*)xs1_.a, (void*)xs1_.y, (void*)xs1_.aq, (void*)xs1_.as}) if (p) cudaFree(p);
    cudaEventDestroy(ev_out_);
    cudaStreamDestroy(s1_);
    cudaSetDevice(dev0_);
    if (d_own1_) cudaFree(d_own1_);
    if (d_yp0_) cudaFree(d_yp0_);
    if (h_disp_) cudaFreeHost(h_disp_);
    if (h_ret_) cudaFreeHost(h_ret_);
    cudaEventDestroy(ev_in_); cudaEventDestroy(ev_yp_); cudaEventDestroy(ev_merge_);
    cudaStreamDestroy(s0c_);
}

bool PeerExperts::init(const Pack& pack, int dev0, int dev1, int tmax, bool, std::string& err, bool pool) {
    if (!pool) { err = "on AMD the helper card needs --peer-pool"; return false; }
    dev0_ = dev0; dev1_ = dev1; tmax_ = tmax; n_exp_ = pack.n_experts; n_moe_ = (int)pack.moe_ids.size(); p2p_ = false; direct_ = false;
    int ndev = 0;
    PCK(cudaGetDeviceCount(&ndev));
    if (dev1 < 0 || dev1 >= ndev || dev1 == dev0) { err = "helper card " + std::to_string(dev1) + " is not a second visible card"; return false; }
    sz_ids_ = (size_t)tmax * 10 * 4;
    sz_lat_ = (size_t)tmax * 768 * 2;
    sz_y_ = (size_t)tmax * 10 * 768 * 4;
    g_codes.assign((size_t)n_moe_, Codes{});
    if (pack.is_gguf) for (int m = 0; m < n_moe_; ++m) { const Expert& x = pack.experts[(size_t)m * n_exp_]; g_codes[(size_t)m] = {x.c1, x.c2}; }
    PCK(cudaSetDevice(dev1));
    PCK(cudaStreamCreateWithFlags(&s1_, cudaStreamNonBlocking));
    PCK(cudaEventCreateWithFlags(&ev_out_, cudaEventDisableTiming));
    PCK(cudaMalloc(&d_e8p1_, 2048));
    PCK(cudaMemcpy(d_e8p1_, pack.e8p, 2048, cudaMemcpyHostToDevice));
    PCK(cudaMalloc(&d_ids1_, sz_ids_));
    PCK(cudaMalloc(&d_lat1_, sz_lat_));
    PCK(cudaMalloc(&xs1_.zp, (size_t)tmax * 768 * 4));
    PCK(cudaMalloc(&xs1_.zh, (size_t)tmax * 768 * 4));
    PCK(cudaMalloc(&xs1_.h, (size_t)tmax * 10 * 4096 * 4));
    PCK(cudaMalloc(&xs1_.a, (size_t)tmax * 10 * 4096 * 4));
    PCK(cudaMalloc(&xs1_.y, sz_y_));
    PCK(cudaMalloc(&xs1_.aq, (size_t)tmax * 10 * 8192));
    PCK(cudaMalloc(&xs1_.as, (size_t)tmax * 10 * 32 * 4));
    bridge_peer::begin(pack.is_gguf);
    PCK(cudaSetDevice(dev0));
    PCK(cudaStreamCreateWithFlags(&s0c_, cudaStreamNonBlocking));
    PCK(cudaEventCreateWithFlags(&ev_in_, cudaEventDisableTiming));
    PCK(cudaEventCreateWithFlags(&ev_yp_, cudaEventDisableTiming));
    PCK(cudaEventCreateWithFlags(&ev_merge_, cudaEventDisableTiming));
    PCK(cudaMalloc(&d_yp0_, sz_y_));
    PCK(cudaHostAlloc((void**)&h_disp_, sz_ids_ + sz_lat_, cudaHostAllocPortable));
    PCK(cudaHostAlloc((void**)&h_ret_, sz_y_, cudaHostAllocPortable));
    inited_ = true;
    return true;
}

size_t PeerExperts::peer_free_bytes() const {
    size_t fb = 0, tb = 0;
    int cur = 0;
    cudaGetDevice(&cur);
    cudaSetDevice(dev1_);
    cudaMemGetInfo(&fb, &tb);
    cudaSetDevice(cur);
    return fb;
}

bool PeerExperts::load_shards(const Pack&, const PeerPlan&, ExpDesc*&, std::string& err) { err = "on AMD the helper card needs --peer-pool"; return false; }

bool PeerExperts::load_peer_only(const Pack& pack, const PeerPlan& plan, std::string& err) {
    const size_t total = pack.experts.size();
    std::vector<int64_t> off(total, -1);
    std::vector<size_t> mine;
    uint64_t bytes = 0;
    for (size_t g = 0; g < total; ++g) if (plan.owner[g] == 1) { off[g] = (int64_t)bytes; bytes += (pack.experts[g].bytes + 255u) & ~255u; mine.push_back(g); }
    shard_bytes_[1] = bytes;
    PCK(cudaSetDevice(dev1_));
    PCK(cudaMalloc(&d_sec1_, std::max<uint64_t>(bytes, 256)));
    std::atomic<size_t> next{0};
    std::atomic<bool> failed{false};
    std::vector<std::thread> th;
    constexpr size_t CHUNK = 16;      // experts per read: two pinned buffers of under 64 MiB, so that loading asks little of the RAM
    size_t big = 0;
    for (size_t g : mine) big = std::max<size_t>(big, (pack.experts[g].bytes + 255u) & ~255u);
    for (int t = 0; t < 2; ++t) th.emplace_back([&]() {
        uint8_t* hb = nullptr;
        cudaStream_t s = nullptr;
        cudaSetDevice(dev1_);
        if (cudaMallocHost(&hb, big * CHUNK) != cudaSuccess || cudaStreamCreateWithFlags(&s, cudaStreamNonBlocking) != cudaSuccess) { failed = true; return; }
        while (!failed) {
            const size_t i = next.fetch_add(CHUNK);
            if (i >= mine.size()) break;
            const size_t j = std::min(mine.size(), i + CHUNK);
            const int64_t lo = off[mine[i]], hi = off[mine[j - 1]] + (int64_t)pack.experts[mine[j - 1]].bytes;
            for (size_t k = i; k < j && !failed; ++k) if (!pack.pread_expert(pack.experts[mine[k]], hb + (off[mine[k]] - lo))) failed = true;
            if (!failed && (cudaMemcpyAsync(d_sec1_ + lo, hb, (size_t)(hi - lo), cudaMemcpyHostToDevice, s) != cudaSuccess || cudaStreamSynchronize(s) != cudaSuccess)) failed = true;
        }
        cudaStreamDestroy(s);
        cudaFreeHost(hb);
    });
    for (auto& x : th) x.join();
    if (failed) { err = "loading the helper card's experts failed"; return false; }
    std::vector<ExpDesc> tab(total, ExpDesc{nullptr, 0, 0, 0, 0});      // a null base: not on this card, the kernels skip the pair
    for (size_t g : mine) {
        const Expert& x = pack.experts[g];
        uint16_t fl = x.flags;
        if (x.c1 == C_MXFP4) fl &= (uint16_t)~1u;                       // as Engine::setup_experts: native MXFP4 sides are not rotated
        if (x.c2 == C_MXFP4) fl &= (uint16_t)~2u;
        tab[g] = ExpDesc{d_sec1_ + off[g], x.w2off, x.c1, x.c2, fl};
    }
    PCK(cudaMalloc(&d_tab1_, total * sizeof(ExpDesc)));
    PCK(cudaMemcpy(d_tab1_, tab.data(), total * sizeof(ExpDesc), cudaMemcpyHostToDevice));
    PCK(cudaSetDevice(dev0_));
    PCK(cudaMalloc(&d_own1_, total));
    PCK(cudaMemcpy(d_own1_, plan.owner.data(), total, cudaMemcpyHostToDevice));
    return true;
}

void PeerExperts::begin_token(int, float) {}

void PeerExperts::dispatch(int slot, int T, const int32_t* d_ids0, const __nv_bfloat16* d_lat0, float clamp, cudaStream_t st0) {
    const size_t nid = (size_t)T * 10 * 4, nlat = (size_t)T * 768 * 2, ny = (size_t)T * 10 * 768 * 4;
    if (merge_recorded_) PDIE(cudaStreamWaitEvent(st0, ev_out_, 0));     // the helper has read the previous inputs
    PDIE(cudaMemcpyAsync(h_disp_, d_ids0, nid, cudaMemcpyDeviceToHost, st0));
    PDIE(cudaMemcpyAsync(h_disp_ + sz_ids_, d_lat0, nlat, cudaMemcpyDeviceToHost, st0));
    PDIE(cudaEventRecord(ev_in_, st0));
    PDIE(cudaSetDevice(dev1_));
    PDIE(cudaStreamWaitEvent(s1_, ev_in_, 0));
    if (merge_recorded_) PDIE(cudaStreamWaitEvent(s1_, ev_yp_, 0));      // h_ret_ of the previous layer has been uploaded
    PDIE(cudaMemcpyAsync(d_ids1_, h_disp_, nid, cudaMemcpyHostToDevice, s1_));
    PDIE(cudaMemcpyAsync(d_lat1_, h_disp_ + sz_ids_, nlat, cudaMemcpyHostToDevice, s1_));
    const Codes c = g_codes[(size_t)slot];
    bridge_peer::experts(d_tab1_ + (size_t)slot * n_exp_, d_ids1_, d_lat1_, T, clamp, d_e8p1_, &xs1_, c.c1, c.c2, s1_);
    PDIE(cudaMemcpyAsync(h_ret_, xs1_.y, ny, cudaMemcpyDeviceToHost, s1_));
    PDIE(cudaEventRecord(ev_out_, s1_));
    (void)cudaStreamQuery(s1_);                                          // hand the queue to the card now, not at the next wait
    PDIE(cudaSetDevice(dev0_));
    if (merge_recorded_) PDIE(cudaStreamWaitEvent(s0c_, ev_merge_, 0));  // the landing buffer of the previous layer is consumed
    PDIE(cudaStreamWaitEvent(s0c_, ev_out_, 0));
    PDIE(cudaMemcpyAsync(d_yp0_, h_ret_, ny, cudaMemcpyHostToDevice, s0c_));
    PDIE(cudaEventRecord(ev_yp_, s0c_));
    (void)cudaStreamQuery(s0c_);
}

void PeerExperts::run_local(int, int, const int32_t*, const __nv_bfloat16*, float, const uint8_t*, ExpertScratch&, cudaStream_t) {}

void PeerExperts::finish(int slot, int T, const int32_t* d_ids0, const float* d_wts0, const ExpertScratch& xs0, __nv_bfloat16* d_z_out, cudaStream_t st0) {
    PDIE(cudaStreamWaitEvent(st0, ev_yp_, 0));
    k_combine_helper<<<T, 256, 0, st0>>>(xs0.y, d_yp0_, d_ids0, d_wts0, d_own1_ + (size_t)slot * n_exp_, 10, d_z_out);
    PDIE(cudaEventRecord(ev_merge_, st0));
    merge_recorded_ = true;
}
}  // namespace ncx

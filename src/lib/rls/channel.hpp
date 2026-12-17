//
// This file is a part of UERANSIM project.
// Copyright (c) 2023 ALİ GÜNGÖR.
//
// https://github.com/aligungr/UERANSIM/
// See README, LICENSE, and CONTRIBUTING files for licensing details.
//

#pragma once

#include <atomic>
#include <random>
#include <vector>

namespace rls
{

// Static channel impairment configuration (e.g. parsed from YAML)
struct ChannelConfig
{
    int lossPercent{};
    int delayMs{};
    int jitterMs{};
    int duplicatePercent{};
};

// Runtime channel impairment parameters, safely adjustable from other threads (e.g. CLI)
struct ChannelParams
{
    std::atomic<int> lossPercent{0};
    std::atomic<int> delayMs{0};
    std::atomic<int> jitterMs{0};
    std::atomic<int> duplicatePercent{0};

    void applyConfig(const ChannelConfig &config);
    [[nodiscard]] bool isActive() const;
};

// Decides the fate of a single packet over the simulated channel.
// Returns the release delay in milliseconds for each copy of the packet to be
// transmitted (0 means immediately). An empty result means the packet is lost.
std::vector<int> SimulateChannel(const ChannelParams &params, std::mt19937 &rng);

} // namespace rls

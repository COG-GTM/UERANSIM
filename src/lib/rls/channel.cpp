//
// This file is a part of UERANSIM project.
// Copyright (c) 2023 ALİ GÜNGÖR.
//
// https://github.com/aligungr/UERANSIM/
// See README, LICENSE, and CONTRIBUTING files for licensing details.
//

#include "channel.hpp"

#include <algorithm>

namespace rls
{

void ChannelParams::applyConfig(const ChannelConfig &config)
{
    lossPercent = config.lossPercent;
    delayMs = config.delayMs;
    jitterMs = config.jitterMs;
    duplicatePercent = config.duplicatePercent;
}

bool ChannelParams::isActive() const
{
    return lossPercent > 0 || delayMs > 0 || jitterMs > 0 || duplicatePercent > 0;
}

std::vector<int> SimulateChannel(const ChannelParams &params, std::mt19937 &rng)
{
    int loss = std::clamp(params.lossPercent.load(), 0, 100);
    int delay = std::max(params.delayMs.load(), 0);
    int jitter = std::max(params.jitterMs.load(), 0);
    int duplicate = std::clamp(params.duplicatePercent.load(), 0, 100);

    std::uniform_int_distribution<int> percent{1, 100};

    if (loss > 0 && percent(rng) <= loss)
        return {};

    int copies = 1;
    if (duplicate > 0 && percent(rng) <= duplicate)
        copies++;

    std::vector<int> delays{};
    delays.reserve(copies);

    for (int i = 0; i < copies; i++)
    {
        int d = delay;
        if (jitter > 0)
        {
            std::uniform_int_distribution<int> jitterDist{-jitter, jitter};
            d = std::max(0, d + jitterDist(rng));
        }
        delays.push_back(d);
    }

    return delays;
}

} // namespace rls

#include "finder.h"

#include <chrono>

namespace dcm {

EngineFinder::EngineFinder(Check c, Start s, int retry, int giveUp)
    : check(std::move(c)), start(std::move(s)), retryMs(retry), giveUpMs(giveUp)
{
}

EngineFinder::~EngineFinder()
{
    {
        std::lock_guard<std::mutex> lock(m);
        stopping = true;
    }
    wake.notify_all();
    // (Joined, not detached: the plug-in's code may be unloaded once its
    // last window is gone, and a thread still running it would crash Live.)
    if (worker.joinable())
        worker.join();
}

void EngineFinder::request(bool startIfNone)
{
    std::lock_guard<std::mutex> lock(m);
    if (running || stopping)
        return;
    if (worker.joinable())
        worker.join(); // (the last search, already over: returns at once)
    running = true;
    found.reset();
    isMissing = hasFailed = false;
    worker = std::thread([this, startIfNone] { run(startIfNone); });
}

bool EngineFinder::pause(int ms)
{
    std::unique_lock<std::mutex> lock(m);
    return !wake.wait_for(lock, std::chrono::milliseconds(ms), [this] { return stopping; });
}

void EngineFinder::run(bool startIfNone)
{
    auto card = check();
    bool missingNow = false, failedNow = false;
    if (!card && startIfNone) {
        if (!start()) {
            missingNow = true;
        } else {
            auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(giveUpMs);
            while (!card && std::chrono::steady_clock::now() < deadline && pause(retryMs))
                card = check();
            failedNow = !card;
        }
    }
    std::lock_guard<std::mutex> lock(m);
    found = card;
    isMissing = missingNow;
    hasFailed = failedNow && !stopping;
    running = false;
}

std::optional<EngineCard> EngineFinder::latest() const
{
    std::lock_guard<std::mutex> lock(m);
    return found;
}

bool EngineFinder::searching() const
{
    std::lock_guard<std::mutex> lock(m);
    return running;
}

bool EngineFinder::missing() const
{
    std::lock_guard<std::mutex> lock(m);
    return isMissing;
}

bool EngineFinder::failed() const
{
    std::lock_guard<std::mutex> lock(m);
    return hasFailed;
}

} // namespace dcm

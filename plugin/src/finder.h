// Finding the engine without holding up Live: the plug-in's window asks the
// engine whether it's there (and starts one if not) on a thread of its own,
// never on Live's interface thread, where a check that waits for an answer
// would freeze Live's window.
#pragma once

#include <condition_variable>
#include <functional>
#include <mutex>
#include <optional>
#include <thread>

#include "engine.h"

namespace dcm {

class EngineFinder {
public:
    /// check: the engine, if one runs and proves itself (runningEngine).
    /// start: starts one; false when there's none to start.
    using Check = std::function<std::optional<EngineCard>()>;
    using Start = std::function<bool()>;

    EngineFinder(Check check, Start start, int retryMs = 300, int giveUpMs = 30000);
    /// Stops a search: at once while it waits between checks; a check
    /// already asking ends first (well under a second).
    ~EngineFinder();
    EngineFinder(const EngineFinder&) = delete;
    EngineFinder& operator=(const EngineFinder&) = delete;

    /// Starts a search in the background, unless one runs: check; if there's
    /// no engine and startIfNone, start one and check again every retryMs
    /// until it proves itself, or giveUpMs pass. Returns at once.
    void request(bool startIfNone);

    /// The engine the last search found; nothing while a new one runs, or
    /// when none was found. Never waits.
    std::optional<EngineCard> latest() const;

    bool searching() const;
    /// The last search had no engine to start.
    bool missing() const;
    /// The last search started one, but none proved itself in time.
    bool failed() const;

private:
    void run(bool startIfNone);
    bool pause(int ms); // false when stopped

    Check check;
    Start start;
    int retryMs, giveUpMs;
    mutable std::mutex m;
    std::condition_variable wake;
    std::optional<EngineCard> found;
    bool running = false, isMissing = false, hasFailed = false, stopping = false;
    std::thread worker;
};

} // namespace dcm

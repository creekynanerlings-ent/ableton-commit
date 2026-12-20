// The engine: acm serve, on 127.0.0.1:8765, shared by every instance of
// the plug-in. The plug-in starts the one in its bundle when nothing answers
// there; the engine stops on its own once no window has asked it anything
// for a while (--idle-exit).
#pragma once

#include <string>
#include <vector>

namespace acm {

constexpr int kPort = 8765;
constexpr int kIdleExitSeconds = 600;

/// The app's page for this plug-in, its project (if any) in the query.
std::string pageUrl(int port, const std::string& project);

/// The page's address and everything under it: the only places the plug-in's
/// web view may go.
bool isEngineUrl(const std::string& url, int port);

/// %-encodes s for a URL query (UTF-8 bytes; unreserved characters as they are).
std::string percentEncode(const std::string& s);

/// Where the engine may be, in order: ACM_ENGINE, the bundle's own
/// Resources/engine, then an acm installed for the command line.
std::vector<std::string> engineCandidates(const std::string& bundleResources, const std::string& envEngine,
                                          const std::string& home);

/// The first candidate that is a file ("" when none is).
std::string findEngine(const std::vector<std::string>& candidates);

/// Whether something answers like the engine: GET /api/version gives 200
/// within timeoutMs.
bool engineAnswers(int port, int timeoutMs = 400);

/// Starts `engine serve --port <port> --idle-exit <idle>` on its own (it
/// outlives the plug-in and Live), its output to logFile. False when it
/// can't be started.
bool startEngine(const std::string& engine, int port, int idleExitSeconds, const std::string& logFile);

/// Where the engine writes what it says: ~/Library/Logs/Ableton Commit on
/// macOS, %LOCALAPPDATA%\Ableton Commit on Windows.
std::string engineLogFile();

/// This module's (the plug-in's) bundle: its Contents/Resources folder.
std::string bundleResources();

/// The user's home folder.
std::string homeFolder();

} // namespace acm

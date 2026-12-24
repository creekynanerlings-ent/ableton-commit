// The engine: dcm serve, on 127.0.0.1, shared by every instance of the
// plug-in (one engine per user). It writes a card, engine.json in the user's
// own settings folder, with its port and its secret token; its API answers
// only requests that carry the token. The plug-in uses an engine only after
// it proved it holds that token (GET /api/hello), then gives the token to
// the page after '#' in its address. With no such engine, the plug-in starts
// the one in its bundle on any free port; the engine stops on its own once
// no window has asked it anything for a while (--idle-exit).
#pragma once

#include <optional>
#include <string>
#include <vector>

namespace dcm {

constexpr int kIdleExitSeconds = 600;

/// What engine.json says: where the engine listens and its secret.
struct EngineCard {
    int port = 0;
    std::string token;
};

/// A card from engine.json's text; nullopt when it isn't one.
std::optional<EngineCard> parseCard(const std::string& json);

/// The card's file: ~/Library/Application Support/DAW Commit/engine.json on
/// macOS, %APPDATA%\DAW Commit\engine.json on Windows (DCM_CONFIG_DIR first,
/// as the engine reads it).
std::string engineCardFile();

/// HMAC-SHA256(key, message), as 64 lowercase hex digits (the system's
/// crypto: CommonCrypto on macOS, BCrypt on Windows).
std::string hmacSha256Hex(const std::string& key, const std::string& message);

/// 32 random lowercase hex digits, for /api/hello.
std::string randomNonce();

/// Whether the engine at card.port holds card.token: it answers
/// GET /api/hello?nonce=<random> with HMAC-SHA256(token, nonce). The token
/// itself is never sent.
bool engineProves(const EngineCard& card, int timeoutMs = 400);

/// The engine to use: the one cardFile names, when it proves itself.
std::optional<EngineCard> runningEngine(const std::string& cardFile, int timeoutMs = 400);

/// The page's address with the token after '#' (never sent to a server).
std::string pageUrlWithToken(int port, const std::string& project, const std::string& token);

/// The app's page for this plug-in, its project (if any) in the query.
std::string pageUrl(int port, const std::string& project);

/// The page's address and everything under it: the only places the plug-in's
/// web view may go.
bool isEngineUrl(const std::string& url, int port);

/// %-encodes s for a URL query (UTF-8 bytes; unreserved characters as they are).
std::string percentEncode(const std::string& s);

/// This Mac's chip, "arm64" or "x86_64", from the hardware rather than from
/// this process: Live run under Rosetta on an Apple Silicon Mac still gets
/// "arm64", so it runs the faster engine. "" off a Mac.
std::string macChip();

/// Where the engine may be, in order: DCM_ENGINE, the bundle's own
/// Resources/engine, then an dcm installed for the command line. On a Mac the
/// bundle carries one engine per chip (engine/arm64/dcm, engine/x86_64/dcm):
/// the one for `chip` comes first; on Apple Silicon the Intel one follows (it
/// runs under Rosetta), but never the other way round; then engine/dcm, a
/// one-chip developer build.
std::vector<std::string> engineCandidates(const std::string& bundleResources, const std::string& envEngine,
                                          const std::string& home, const std::string& chip = macChip());

/// The first candidate that is a file ("" when none is).
std::string findEngine(const std::vector<std::string>& candidates);

/// GET path on 127.0.0.1:port: the status and the body; nullopt when
/// nothing answers within timeoutMs.
struct HttpAnswer {
    int status = 0;
    std::string body;
};
std::optional<HttpAnswer> httpGet(int port, const std::string& path, int timeoutMs = 400);

/// Starts `engine serve --port <port> --idle-exit <idle>` on its own (it
/// outlives the plug-in and Live), its output to logFile. Port 0: any free
/// one (the engine's card says which). False when it can't be started.
bool startEngine(const std::string& engine, int port, int idleExitSeconds, const std::string& logFile);

/// Where the engine writes what it says: ~/Library/Logs/DAW Commit on
/// macOS, %LOCALAPPDATA%\DAW Commit on Windows.
std::string engineLogFile();

/// This module's (the plug-in's) bundle: its Contents/Resources folder.
std::string bundleResources();

/// The user's home folder.
std::string homeFolder();

} // namespace dcm

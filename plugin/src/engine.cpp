#include "engine.h"

#include <cstdlib>
#include <cstring>
#include <fstream>
#include <random>
#include <sstream>

#include "choc/text/choc_JSON.h"

#ifdef _WIN32
#include <windows.h>
#include <winsock2.h>
#include <ws2tcpip.h>
#include <shlobj.h>
#include <bcrypt.h>
#else
#include <CommonCrypto/CommonHMAC.h>
#include <arpa/inet.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <pwd.h>
#include <spawn.h>
#include <sys/socket.h>
#include <sys/stat.h>
#ifdef __APPLE__
#include <sys/sysctl.h>
#endif
#include <unistd.h>
extern char** environ;
#endif

namespace dcm {

std::string percentEncode(const std::string& s)
{
    static const char* hex = "0123456789ABCDEF";
    std::string out;
    for (unsigned char c : s) {
        if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_' ||
            c == '.' || c == '~') {
            out += static_cast<char>(c);
        } else {
            out += '%';
            out += hex[c >> 4];
            out += hex[c & 15];
        }
    }
    return out;
}

std::string pageUrl(int port, const std::string& project)
{
    std::string url = "http://127.0.0.1:" + std::to_string(port) + "/?view=plugin";
    if (!project.empty())
        url += "&project=" + percentEncode(project);
    return url;
}

bool isEngineUrl(const std::string& url, int port)
{
    for (const char* host : {"127.0.0.1", "localhost"}) {
        auto base = std::string("http://") + host + ":" + std::to_string(port);
        if (url == base || url.rfind(base + "/", 0) == 0 || url.rfind(base + "?", 0) == 0)
            return true;
    }
    return false;
}

static std::string join(std::string a, const std::string& b)
{
#ifdef _WIN32
    const char sep = '\\';
#else
    const char sep = '/';
#endif
    if (!a.empty() && a.back() != '/' && a.back() != '\\')
        a += sep;
    return a + b;
}

std::string macChip()
{
#ifdef __APPLE__
    int arm = 0;
    size_t size = sizeof(arm);
    if (sysctlbyname("hw.optional.arm64", &arm, &size, nullptr, 0) == 0 && arm == 1)
        return "arm64";
    return "x86_64";
#else
    return "";
#endif
}

std::vector<std::string> engineCandidates(const std::string& resources, const std::string& envEngine,
                                          const std::string& home, const std::string& chip)
{
    std::vector<std::string> out;
    if (!envEngine.empty())
        out.push_back(envEngine);
#ifdef _WIN32
    if (!resources.empty())
        out.push_back(join(join(resources, "engine"), "dcm.exe"));
    if (!home.empty())
        out.push_back(join(join(join(home, ".local"), "bin"), "dcm.exe"));
#else
    if (!resources.empty()) {
        auto engines = join(resources, "engine");
        if (!chip.empty())
            out.push_back(join(join(engines, chip), "dcm"));
        if (chip == "arm64")
            out.push_back(join(join(engines, "x86_64"), "dcm"));
        out.push_back(join(engines, "dcm"));
    }
    if (!home.empty())
        out.push_back(join(join(join(home, ".local"), "bin"), "dcm"));
    out.push_back("/opt/homebrew/bin/dcm");
    out.push_back("/usr/local/bin/dcm");
#endif
    return out;
}

static bool isFile(const std::string& p)
{
#ifdef _WIN32
    int n = MultiByteToWideChar(CP_UTF8, 0, p.c_str(), -1, nullptr, 0);
    std::wstring w(n > 0 ? n - 1 : 0, L'\0');
    if (n > 1)
        MultiByteToWideChar(CP_UTF8, 0, p.c_str(), -1, w.data(), n);
    DWORD a = GetFileAttributesW(w.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
#else
    struct stat st {};
    return stat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode);
#endif
}

std::string findEngine(const std::vector<std::string>& candidates)
{
    for (const auto& c : candidates)
        if (isFile(c))
            return c;
    return {};
}

// --- asking the engine ---

#ifdef _WIN32
using Socket = SOCKET;
static const Socket kNoSocket = INVALID_SOCKET;
static void closeSocket(Socket s) { closesocket(s); }
static bool startSockets()
{
    static bool ok = [] {
        WSADATA d;
        return WSAStartup(MAKEWORD(2, 2), &d) == 0;
    }();
    return ok;
}
#else
using Socket = int;
static const Socket kNoSocket = -1;
static void closeSocket(Socket s) { close(s); }
static bool startSockets() { return true; }
#endif

static bool waitFor(Socket s, bool write, int timeoutMs)
{
#ifdef _WIN32
    WSAPOLLFD p{};
    p.fd = s;
    p.events = write ? POLLWRNORM : POLLRDNORM;
    return WSAPoll(&p, 1, timeoutMs) > 0 && (p.revents & (write ? POLLWRNORM : POLLRDNORM));
#else
    pollfd p{s, static_cast<short>(write ? POLLOUT : POLLIN), 0};
    return poll(&p, 1, timeoutMs) > 0 && (p.revents & (write ? POLLOUT : POLLIN));
#endif
}

std::optional<HttpAnswer> httpGet(int port, const std::string& path, int timeoutMs)
{
    if (!startSockets())
        return std::nullopt;
    Socket s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == kNoSocket)
        return std::nullopt;
#ifdef _WIN32
    u_long nb = 1;
    ioctlsocket(s, FIONBIO, &nb);
#else
    fcntl(s, F_SETFL, fcntl(s, F_GETFL, 0) | O_NONBLOCK);
#endif
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(static_cast<unsigned short>(port));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    std::optional<HttpAnswer> out;
    if (connect(s, reinterpret_cast<sockaddr*>(&a), sizeof a) == 0 || waitFor(s, true, timeoutMs)) {
        int err = 0;
        socklen_t len = sizeof err;
        getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&err), &len);
        if (err == 0) {
            std::string req = "GET " + path + " HTTP/1.1\r\nHost: 127.0.0.1:" + std::to_string(port) +
                              "\r\nConnection: close\r\n\r\n";
            if (send(s, req.data(), static_cast<int>(req.size()), 0) == static_cast<int>(req.size())) {
                // Read until the server closes (Connection: close), at most 64 KiB.
                std::string raw;
                char buf[4096];
                while (raw.size() < 65536 && waitFor(s, false, timeoutMs * 2)) {
                    auto n = recv(s, buf, sizeof buf, 0);
                    if (n <= 0)
                        break;
                    raw.append(buf, static_cast<size_t>(n));
                }
                // "HTTP/1.x 200 OK\r\n...\r\n\r\nbody"
                auto sp = raw.find(' ');
                if (raw.rfind("HTTP/1.", 0) == 0 && sp != std::string::npos && raw.size() >= sp + 4) {
                    HttpAnswer ans;
                    ans.status = std::atoi(raw.substr(sp + 1, 3).c_str());
                    auto head = raw.find("\r\n\r\n");
                    if (head != std::string::npos)
                        ans.body = raw.substr(head + 4);
                    out = ans;
                }
            }
        }
    }
    closeSocket(s);
    return out;
}

// --- which engine: its card, and its proof ---

std::optional<EngineCard> parseCard(const std::string& json)
{
    try {
        auto v = choc::json::parse(json);
        if (!v.isObject() || !v.hasObjectMember("port") || !v.hasObjectMember("token") || !v["token"].isString())
            return std::nullopt;
        auto p = v["port"];
        if (!p.isInt() || p.getWithDefault<int64_t>(0) <= 0 || p.getWithDefault<int64_t>(0) > 65535)
            return std::nullopt;
        EngineCard c;
        c.port = static_cast<int>(p.getWithDefault<int64_t>(0));
        c.token = std::string(v["token"].getString());
        if (c.token.empty())
            return std::nullopt;
        return c;
    } catch (...) {
        return std::nullopt;
    }
}

static std::string toHex(const unsigned char* d, size_t n)
{
    static const char* hex = "0123456789abcdef";
    std::string out;
    out.reserve(n * 2);
    for (size_t i = 0; i < n; ++i) {
        out += hex[d[i] >> 4];
        out += hex[d[i] & 15];
    }
    return out;
}

std::string hmacSha256Hex(const std::string& key, const std::string& message)
{
    unsigned char mac[32] = {};
#ifdef _WIN32
    BCRYPT_ALG_HANDLE alg = nullptr;
    BCRYPT_HASH_HANDLE hash = nullptr;
    bool ok = BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, BCRYPT_ALG_HANDLE_HMAC_FLAG) == 0 &&
              BCryptCreateHash(alg, &hash, nullptr, 0, reinterpret_cast<PUCHAR>(const_cast<char*>(key.data())),
                               static_cast<ULONG>(key.size()), 0) == 0 &&
              BCryptHashData(hash, reinterpret_cast<PUCHAR>(const_cast<char*>(message.data())),
                             static_cast<ULONG>(message.size()), 0) == 0 &&
              BCryptFinishHash(hash, mac, sizeof mac, 0) == 0;
    if (hash)
        BCryptDestroyHash(hash);
    if (alg)
        BCryptCloseAlgorithmProvider(alg, 0);
    if (!ok)
        return {};
#else
    CCHmac(kCCHmacAlgSHA256, key.data(), key.size(), message.data(), message.size(), mac);
#endif
    return toHex(mac, sizeof mac);
}

std::string randomNonce()
{
    std::random_device rd; // (the system's random source on macOS and Windows)
    unsigned char b[16];
    for (auto& c : b)
        c = static_cast<unsigned char>(rd() & 0xff);
    return toHex(b, sizeof b);
}

bool engineProves(const EngineCard& card, int timeoutMs)
{
    auto nonce = randomNonce();
    auto ans = httpGet(card.port, "/api/hello?nonce=" + nonce, timeoutMs);
    if (!ans || ans->status != 200)
        return false;
    try {
        auto v = choc::json::parse(ans->body);
        if (!v.isObject() || !v.hasObjectMember("result") || !v["result"].isObject() ||
            !v["result"].hasObjectMember("proof") || !v["result"]["proof"].isString())
            return false;
        auto proof = std::string(v["result"]["proof"].getString());
        auto want = hmacSha256Hex(card.token, nonce);
        // (constant time: how much matched doesn't show in how long it took)
        if (want.empty() || proof.size() != want.size())
            return false;
        unsigned char diff = 0;
        for (size_t i = 0; i < want.size(); ++i)
            diff |= static_cast<unsigned char>(proof[i] ^ want[i]);
        return diff == 0;
    } catch (...) {
        return false;
    }
}

std::optional<EngineCard> runningEngine(const std::string& cardFile, int timeoutMs)
{
    std::ifstream in(cardFile, std::ios::binary);
    if (!in)
        return std::nullopt;
    std::stringstream text;
    text << in.rdbuf();
    auto card = parseCard(text.str());
    if (card && engineProves(*card, timeoutMs))
        return card;
    return std::nullopt;
}

std::string pageUrlWithToken(int port, const std::string& project, const std::string& token)
{
    return pageUrl(port, project) + "#t=" + percentEncode(token);
}

// --- starting it ---

#ifdef _WIN32
static std::wstring wide(const std::string& s)
{
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
    std::wstring w(n > 0 ? n - 1 : 0, L'\0');
    if (n > 1)
        MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, w.data(), n);
    return w;
}

static std::string narrow(const std::wstring& w)
{
    int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, nullptr, 0, nullptr, nullptr);
    std::string s(n > 0 ? n - 1 : 0, '\0');
    if (n > 1)
        WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, s.data(), n, nullptr, nullptr);
    return s;
}
#endif

static void makeFolders(const std::string& file)
{
    auto cut = file.find_last_of("/\\");
    if (cut == std::string::npos)
        return;
    std::string dir = file.substr(0, cut);
#ifdef _WIN32
    SHCreateDirectoryExW(nullptr, wide(dir).c_str(), nullptr);
#else
    for (size_t i = 1; i <= dir.size(); ++i)
        if (i == dir.size() || dir[i] == '/')
            mkdir(dir.substr(0, i).c_str(), 0755);
#endif
}

bool startEngine(const std::string& engine, int port, int idleExitSeconds, const std::string& logFile)
{
    if (!logFile.empty())
        makeFolders(logFile);
    std::string portArg = std::to_string(port);
    std::string idleArg = std::to_string(idleExitSeconds);
#ifdef _WIN32
    std::wstring cmd = L"\"" + wide(engine) + L"\" serve --port " + wide(portArg) + L" --idle-exit " + wide(idleArg);
    SECURITY_ATTRIBUTES sa{sizeof sa, nullptr, TRUE};
    HANDLE log = INVALID_HANDLE_VALUE;
    if (!logFile.empty())
        log = CreateFileW(wide(logFile).c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa,
                          OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    STARTUPINFOW si{};
    si.cb = sizeof si;
    if (log != INVALID_HANDLE_VALUE) {
        si.dwFlags = STARTF_USESTDHANDLES;
        si.hStdOutput = si.hStdError = log;
        si.hStdInput = nullptr;
    }
    PROCESS_INFORMATION pi{};
    BOOL ok = CreateProcessW(nullptr, cmd.data(), nullptr, nullptr, log != INVALID_HANDLE_VALUE,
                             CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP, nullptr, nullptr, &si, &pi);
    if (log != INVALID_HANDLE_VALUE)
        CloseHandle(log);
    if (!ok)
        return false;
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return true;
#else
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0);
    const char* out = logFile.empty() ? "/dev/null" : logFile.c_str();
    posix_spawn_file_actions_addopen(&fa, 1, out, O_WRONLY | O_CREAT | O_APPEND, 0644);
    posix_spawn_file_actions_adddup2(&fa, 1, 2);
    posix_spawnattr_t attr;
    posix_spawnattr_init(&attr);
    // Its own session: it outlives Live, and Live's signals don't reach it.
    posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETSID);
    char* argv[] = {const_cast<char*>(engine.c_str()), const_cast<char*>("serve"), const_cast<char*>("--port"),
                    const_cast<char*>(portArg.c_str()), const_cast<char*>("--idle-exit"),
                    const_cast<char*>(idleArg.c_str()), nullptr};
    pid_t pid = 0;
    int rc = posix_spawn(&pid, engine.c_str(), &fa, &attr, argv, environ);
    posix_spawn_file_actions_destroy(&fa);
    posix_spawnattr_destroy(&attr);
    return rc == 0;
#endif
}

std::string homeFolder()
{
#ifdef _WIN32
    wchar_t buf[MAX_PATH];
    if (SHGetFolderPathW(nullptr, CSIDL_PROFILE, nullptr, 0, buf) == S_OK)
        return narrow(buf);
    return {};
#else
    if (const char* h = std::getenv("HOME"))
        return h;
    if (auto* pw = getpwuid(getuid()))
        return pw->pw_dir;
    return {};
#endif
}

std::string engineCardFile()
{
    if (const char* d = std::getenv("DCM_CONFIG_DIR"); d && *d)
        return join(d, "engine.json");
#ifdef _WIN32
    wchar_t buf[MAX_PATH];
    if (SHGetFolderPathW(nullptr, CSIDL_APPDATA, nullptr, 0, buf) == S_OK)
        return narrow(buf) + "\\DAW Commit\\engine.json";
    return {};
#else
    auto home = homeFolder();
    return home.empty() ? std::string() : home + "/Library/Application Support/DAW Commit/engine.json";
#endif
}

std::string engineLogFile()
{
#ifdef _WIN32
    wchar_t buf[MAX_PATH];
    if (SHGetFolderPathW(nullptr, CSIDL_LOCAL_APPDATA, nullptr, 0, buf) == S_OK)
        return narrow(buf) + "\\DAW Commit\\engine.log";
    return {};
#else
    auto home = homeFolder();
    return home.empty() ? std::string() : home + "/Library/Logs/DAW Commit/engine.log";
#endif
}

std::string bundleResources()
{
    // This module's file: .../DAW Commit.vst3/Contents/<MacOS|x86_64-win>/<binary>
    std::string self;
#ifdef _WIN32
    HMODULE mod = nullptr;
    if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           reinterpret_cast<LPCWSTR>(&bundleResources), &mod)) {
        wchar_t buf[32768];
        DWORD n = GetModuleFileNameW(mod, buf, 32768);
        if (n > 0 && n < 32768)
            self = narrow(std::wstring(buf, n));
    }
#else
    Dl_info info{};
    if (dladdr(reinterpret_cast<void*>(&bundleResources), &info) && info.dli_fname)
        self = info.dli_fname;
#endif
    // Up two: the binary's folder, then Contents.
    for (int i = 0; i < 2; ++i) {
        auto cut = self.find_last_of("/\\");
        if (cut == std::string::npos)
            return {};
        self = self.substr(0, cut);
    }
    return join(self, "Resources");
}

} // namespace dcm

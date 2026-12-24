// Unit tests for what the plug-in decides on its own: the page's address,
// where the engine is, asking it, starting it, and the saved state.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <functional>
#include <thread>

#include "engine.h"
#include "finder.h"
#include "pages.h"
#include "state.h"

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

using namespace dcm;

TEST_CASE("the page's address carries the project, encoded")
{
    CHECK(pageUrl(8765, "") == "http://127.0.0.1:8765/?view=plugin");
    CHECK(pageUrl(8765, "/Users/yi/Music/Song Project") ==
          "http://127.0.0.1:8765/?view=plugin&project=%2FUsers%2Fyi%2FMusic%2FSong%20Project");
    CHECK(pageUrl(8765, "C:\\Music\\Ünd & Co") == "http://127.0.0.1:8765/?view=plugin&project=C%3A%5CMusic%5C%C3%9Cnd%20%26%20Co");
    CHECK(percentEncode("a-b_c.d~e") == "a-b_c.d~e");
}

TEST_CASE("the web view goes only to the engine")
{
    CHECK(isEngineUrl("http://127.0.0.1:8765/?view=plugin", 8765));
    CHECK(isEngineUrl("http://localhost:8765/assets/x.js", 8765));
    CHECK(isEngineUrl("http://127.0.0.1:8765", 8765));
    CHECK_FALSE(isEngineUrl("http://127.0.0.1:87650/", 8765));
    CHECK_FALSE(isEngineUrl("http://127.0.0.1:8765.evil.com/", 8765));
    CHECK_FALSE(isEngineUrl("https://example.com/", 8765));
    CHECK_FALSE(isEngineUrl("file:///etc/passwd", 8765));
}

TEST_CASE("where the engine may be, in order")
{
    auto c = engineCandidates("/B/Contents/Resources", "/env/dcm", "/home/yi");
    REQUIRE(c.size() >= 3);
    CHECK(c[0] == "/env/dcm");
#ifdef _WIN32
    CHECK(c[1] == "/B/Contents/Resources\\engine\\dcm.exe");
#else
    c = engineCandidates("/B/Contents/Resources", "/env/dcm", "/home/yi", "");
    CHECK(c[1] == "/B/Contents/Resources/engine/dcm");
    CHECK(c[2] == "/home/yi/.local/bin/dcm");
#endif
    CHECK(engineCandidates("", "", "").size() <= 2); // (only the fixed places)
}

#ifndef _WIN32
TEST_CASE("a Mac runs the engine for its own chip first")
{
    auto arm = engineCandidates("/R", "", "/h", "arm64");
    REQUIRE(arm.size() >= 4);
    CHECK(arm[0] == "/R/engine/arm64/dcm");
    CHECK(arm[1] == "/R/engine/x86_64/dcm"); // (runs under Rosetta)
    CHECK(arm[2] == "/R/engine/dcm");
    CHECK(arm[3] == "/h/.local/bin/dcm");

    auto intel = engineCandidates("/R", "", "/h", "x86_64");
    REQUIRE(intel.size() >= 3);
    CHECK(intel[0] == "/R/engine/x86_64/dcm");
    CHECK(intel[1] == "/R/engine/dcm"); // never the arm64 one: it can't run
    for (const auto& p : intel)
        CHECK(p.find("arm64") == std::string::npos);
}
#endif

TEST_CASE("macChip names this Mac's chip")
{
#ifdef __APPLE__
    auto chip = macChip();
    CHECK((chip == "arm64" || chip == "x86_64"));
#else
    CHECK(macChip().empty());
#endif
}

TEST_CASE("findEngine takes the first file there")
{
    auto f = std::string("dcm-test-engine.tmp");
    std::ofstream(f) << "x";
    CHECK(findEngine({"/no/such/dcm", f}) == f);
    CHECK(findEngine({"/no/such/dcm"}).empty());
    std::remove(f.c_str());
}

namespace {
// A one-shot HTTP server on a free port answering with `reply`.
struct FakeServer {
    int port = 0;
    std::thread t;
#ifdef _WIN32
    SOCKET s = INVALID_SOCKET;
#else
    int s = -1;
#endif
    explicit FakeServer(std::string reply) : FakeServer([reply](const std::string&) { return reply; }) {}
    explicit FakeServer(std::function<std::string(const std::string&)> reply)
    {
#ifdef _WIN32
        WSADATA d;
        WSAStartup(MAKEWORD(2, 2), &d);
#endif
        s = socket(AF_INET, SOCK_STREAM, 0);
        sockaddr_in a{};
        a.sin_family = AF_INET;
        a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        bind(s, reinterpret_cast<sockaddr*>(&a), sizeof a);
        listen(s, 1);
        socklen_t len = sizeof a;
        getsockname(s, reinterpret_cast<sockaddr*>(&a), &len);
        port = ntohs(a.sin_port);
        t = std::thread([this, reply] {
            auto c = accept(s, nullptr, nullptr);
            char buf[1024];
            auto n = recv(c, buf, sizeof buf, 0);
            auto out = reply(std::string(buf, n > 0 ? static_cast<size_t>(n) : 0));
            send(c, out.data(), static_cast<int>(out.size()), 0);
#ifdef _WIN32
            closesocket(c);
#else
            close(c);
#endif
        });
    }
    ~FakeServer()
    {
        t.join();
#ifdef _WIN32
        closesocket(s);
#else
        close(s);
#endif
    }
};
} // namespace

TEST_CASE("asking the engine")
{
    {
        FakeServer srv("HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\": true}");
        auto a = httpGet(srv.port, "/api/version", 2000);
        REQUIRE(a);
        CHECK(a->status == 200);
        CHECK(a->body == "{\"ok\": true}");
    }
    {
        FakeServer srv("HTTP/1.0 403 Forbidden\r\n\r\n{}");
        auto a = httpGet(srv.port, "/api/version", 2000);
        REQUIRE(a);
        CHECK(a->status == 403);
    }
    // Nothing there: no answer, and quickly.
    int free;
    {
        FakeServer srv("HTTP/1.0 200 OK\r\n\r\n");
        free = srv.port;
        httpGet(srv.port, "/", 2000); // (lets the fake server end)
    }
    auto t0 = std::chrono::steady_clock::now();
    CHECK_FALSE(httpGet(free, "/", 400));
    CHECK(std::chrono::steady_clock::now() - t0 < std::chrono::seconds(2));
}

TEST_CASE("HMAC-SHA256 (RFC 4231)")
{
    CHECK(hmacSha256Hex(std::string(20, '\x0b'), "Hi There") ==
          "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7");
    CHECK(hmacSha256Hex("Jefe", "what do ya want for nothing?") ==
          "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843");
    auto n = randomNonce();
    CHECK(n.size() == 32);
    CHECK(n.find_first_not_of("0123456789abcdef") == std::string::npos);
    CHECK(n != randomNonce());
}

TEST_CASE("the engine's card")
{
    auto c = parseCard(R"({"port": 51234, "pid": 9, "token": "tok", "version": "0.2.0"})");
    REQUIRE(c);
    CHECK(c->port == 51234);
    CHECK(c->token == "tok");
    CHECK_FALSE(parseCard("{"));
    CHECK_FALSE(parseCard("[]"));
    CHECK_FALSE(parseCard(R"({"port": "1", "token": "t"})"));
    CHECK_FALSE(parseCard(R"({"port": 0, "token": "t"})"));
    CHECK_FALSE(parseCard(R"({"port": 1, "token": ""})"));
    CHECK_FALSE(parseCard(R"({"port": 1})"));
    CHECK(pageUrlWithToken(5, "", "a-b_c") == "http://127.0.0.1:5/?view=plugin#t=a-b_c");
}

namespace {
// Answers /api/hello the way an engine holding `token` does.
std::string helloReply(const std::string& request, const std::string& token)
{
    auto at = request.find("nonce=");
    auto nonce = at == std::string::npos ? std::string() : request.substr(at + 6, 32);
    auto body = "{\"ok\": true, \"result\": {\"proof\": \"" + hmacSha256Hex(token, nonce) + "\", \"version\": \"x\"}}";
    return "HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + body;
}
} // namespace

TEST_CASE("only an engine that holds the token is used")
{
    {
        FakeServer srv([](const std::string& r) { return helloReply(r, "secret"); });
        CHECK(engineProves({srv.port, "secret"}, 2000));
    }
    {
        // Something else on the port: answers, but can't work out the proof.
        FakeServer srv([](const std::string& r) { return helloReply(r, "a guess"); });
        CHECK_FALSE(engineProves({srv.port, "secret"}, 2000));
    }
    {
        FakeServer srv("HTTP/1.0 200 OK\r\n\r\n{\"ok\": true, \"result\": {}}");
        CHECK_FALSE(engineProves({srv.port, "secret"}, 2000));
    }
    // runningEngine reads the card, then asks.
    auto file = std::string("dcm-test-engine.json");
    {
        FakeServer srv([](const std::string& r) { return helloReply(r, "secret"); });
        {
            std::ofstream f(file);
            f << R"({"port": )" << srv.port << R"(, "token": "secret"})";
        }
        auto card = runningEngine(file, 2000);
        REQUIRE(card);
        CHECK(card->port == srv.port);
    }
    std::remove(file.c_str());
    CHECK_FALSE(runningEngine(file, 400)); // (no card)
}

#ifndef _WIN32
TEST_CASE("starting the engine runs it on its own, its output to the log")
{
    auto script = std::string("dcm-test-start.sh");
    auto log = std::string("dcm-test-start.log");
    std::remove(log.c_str());
    {
        std::ofstream f(script);
        f << "#!/bin/sh\necho \"$@\"\n";
    }
    std::system(("chmod +x " + script).c_str());
    REQUIRE(startEngine("./" + script, 0, 600, log));
    std::string line;
    for (int i = 0; i < 50 && line.empty(); ++i) {
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
        std::ifstream in(log);
        std::getline(in, line);
    }
    CHECK(line == "serve --port 0 --idle-exit 600");
    CHECK_FALSE(startEngine("./no-such-engine", 8765, 600, log));
    std::remove(script.c_str());
    std::remove(log.c_str());
}
#endif

TEST_CASE("the saved state")
{
    State s{"/Users/yi/Music/Söng \"Project\""};
    auto bytes = encodeState(s);
    auto back = decodeState(bytes);
    REQUIRE(back);
    CHECK(back->project == s.project);
    CHECK(decodeState("{}")->project.empty()); // (a newer save without it)
    CHECK(decodeState("{\"project\": 3}")->project.empty());
    CHECK_FALSE(decodeState("not json"));
    CHECK_FALSE(decodeState("[1,2]"));
    CHECK_FALSE(decodeState(""));
}

TEST_CASE("the plug-in's own pages escape what they show")
{
    auto p = startingPage(30000, "C:\\Logs\\</script><b>\"x\".log");
    CHECK(p.find("</script><b>") == std::string::npos); // (only the page's own </script>)
    CHECK(p.find("\"C:\\\\Logs\\\\\\u003c/script\\u003e\\u003cb\\u003e\\\"x\\\".log\"") != std::string::npos);
    CHECK(p.find("dcmPluginEngineUrl") != std::string::npos);
    CHECK(p.find("missing:") != std::string::npos);
    CHECK(p.find("#t=") == std::string::npos); // (no token in it)
}

TEST_CASE("jsString")
{
    CHECK(jsString("") == "\"\"");
    CHECK(jsString("a\"b\\c") == "\"a\\\"b\\\\c\"");
    CHECK(jsString("<\n") == "\"\\u003c\\u000a\"");
    CHECK(jsString("caf\xc3\xa9") == "\"caf\xc3\xa9\""); // (UTF-8 kept)
}

// --- finding the engine without holding up Live ---

namespace {
EngineCard card(int port) { return EngineCard{port, "tok"}; }

template <class F> bool waitFor(F ok, int ms = 3000)
{
    auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    while (!ok()) {
        if (std::chrono::steady_clock::now() > until)
            return false;
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    return true;
}

double msSince(std::chrono::steady_clock::time_point t)
{
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t).count();
}
} // namespace

TEST_CASE("the finder never waits for a slow engine")
{
    EngineFinder f([] { std::this_thread::sleep_for(std::chrono::milliseconds(500)); return std::optional(card(4321)); },
                   [] { return true; });
    auto t = std::chrono::steady_clock::now();
    f.request(true);
    CHECK_FALSE(f.latest());
    CHECK(f.searching());
    CHECK(msSince(t) < 50);
    REQUIRE(waitFor([&] { return f.latest().has_value(); }));
    CHECK(f.latest()->port == 4321);
    CHECK_FALSE(f.searching());
}

TEST_CASE("the finder starts the engine once, then waits for it to prove itself")
{
    std::atomic<int> checks{0}, starts{0};
    EngineFinder f([&]() -> std::optional<EngineCard> {
                       return ++checks >= 4 ? std::optional(card(5555)) : std::nullopt;
                   },
                   [&] { ++starts; return true; }, 10, 3000);
    f.request(true);
    f.request(true); // (one search at a time: this one joins it)
    REQUIRE(waitFor([&] { return f.latest().has_value(); }));
    CHECK(starts == 1);
    CHECK(checks == 4);
    CHECK_FALSE(f.missing());
    CHECK_FALSE(f.failed());
}

TEST_CASE("the finder says when there's no engine, or it never answered")
{
    std::atomic<int> starts{0};
    EngineFinder none([] { return std::optional<EngineCard>(); }, [&] { ++starts; return false; }, 10, 200);
    none.request(true);
    REQUIRE(waitFor([&] { return !none.searching(); }));
    CHECK(none.missing());
    CHECK_FALSE(none.failed());
    CHECK(starts == 1);

    EngineFinder silent([] { return std::optional<EngineCard>(); }, [] { return true; }, 10, 200);
    silent.request(true);
    REQUIRE(waitFor([&] { return !silent.searching(); }));
    CHECK(silent.failed());
    CHECK_FALSE(silent.missing());

    std::atomic<int> started{0};
    EngineFinder lookOnly([] { return std::optional<EngineCard>(); }, [&] { ++started; return true; });
    lookOnly.request(false);
    REQUIRE(waitFor([&] { return !lookOnly.searching(); }));
    CHECK(started == 0);
    CHECK_FALSE(lookOnly.latest());
}

TEST_CASE("a new search forgets the engine found before")
{
    std::atomic<int> port{1111};
    EngineFinder f([&] { return std::optional(card(port)); }, [] { return true; });
    f.request(true);
    REQUIRE(waitFor([&] { return f.latest().has_value(); }));
    port = 2222; // (the engine stopped, and a new one runs on another port)
    f.request(true);
    REQUIRE(waitFor([&] { return f.latest().has_value(); }));
    CHECK(f.latest()->port == 2222);
}

TEST_CASE("closing the window during a search doesn't wait for the engine to start")
{
    auto t = std::chrono::steady_clock::now();
    {
        EngineFinder f([] { return std::optional<EngineCard>(); }, [] { return true; }, 300, 30000);
        f.request(true);
        std::this_thread::sleep_for(std::chrono::milliseconds(50)); // (in its wait between checks)
    }
    CHECK(msSince(t) < 300);
}

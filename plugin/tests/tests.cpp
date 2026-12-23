// Unit tests for what the plug-in decides on its own: the page's address,
// where the engine is, asking it, starting it, and the saved state.
#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN
#include "doctest.h"

#include <chrono>
#include <cstdio>
#include <fstream>
#include <functional>
#include <thread>

#include "engine.h"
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
    CHECK(c[1] == "/B/Contents/Resources/engine/dcm");
    CHECK(c[2] == "/home/yi/.local/bin/dcm");
#endif
    CHECK(engineCandidates("", "", "").size() <= 2); // (only the fixed places)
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
    auto p = startingPage(30000, "/tmp/<log>");
    CHECK(p.find("&lt;log&gt;") != std::string::npos);
    CHECK(p.find("dcmPluginEngineUrl") != std::string::npos);
    CHECK(p.find("#t=") == std::string::npos); // (no token in it)
    CHECK(noEnginePage("C:\\<x>").find("&lt;x&gt;") != std::string::npos);
}

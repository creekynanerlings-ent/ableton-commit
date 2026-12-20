// The pages the plug-in shows itself before the app's page can: while the
// engine starts (it asks until the engine answers, then goes to the app),
// and when it couldn't start.
#pragma once

#include <string>

namespace acm {

inline std::string htmlEscape(const std::string& s)
{
    std::string out;
    for (char c : s) {
        switch (c) {
        case '&': out += "&amp;"; break;
        case '<': out += "&lt;"; break;
        case '>': out += "&gt;"; break;
        case '"': out += "&quot;"; break;
        case '\'': out += "&#39;"; break;
        default: out += c;
        }
    }
    return out;
}

inline const char* kPageStyle = R"(
<style>
  :root { color-scheme: dark; }
  html, body { margin: 0; height: 100%; background: #0e0a15; color: #f1ecfa;
    font: 13px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  .box { max-width: 460px; margin: 18vh auto 0; text-align: center; padding: 0 16px; }
  .logo { width: 28px; height: 28px; border-radius: 8px; margin: 0 auto 14px;
    background: linear-gradient(135deg, #d07bff, #8f5bff); box-shadow: 0 0 0 4px rgba(166,120,255,.16); }
  h1 { font-size: 17px; margin: 0 0 6px; }
  p { margin: 0 0 6px; color: #ab9ec2; }
  code { font: 12px ui-monospace, Menlo, Consolas, monospace; background: #1e162c; padding: 1px 6px; border-radius: 4px;
    color: #dccbff; word-break: break-all; }
  .bar { height: 3px; border-radius: 3px; background: #1e162c; overflow: hidden; margin: 16px auto 0; width: 160px; }
  .bar i { display: block; height: 100%; width: 40%; background: #a678ff; border-radius: 3px;
    animation: go 1.1s ease-in-out infinite; }
  @keyframes go { 0% { transform: translateX(-100%); } 100% { transform: translateX(250%); } }
</style>)";

/// Shown while the engine starts: asks it every 400 ms (an answer of any kind
/// means it's up: no-cors), then goes to the app; after timeoutMs, says so.
inline std::string startingPage(const std::string& appUrl, int port, int timeoutMs, const std::string& logFile)
{
    std::string url = htmlEscape(appUrl);
    return std::string("<!doctype html><html><head><meta charset=\"utf-8\"><title>Ableton Commit</title>") +
           kPageStyle + R"(</head><body><div class="box"><div class="logo"></div>
<h1 id="t">Starting Ableton Commit…</h1><p id="m">Reading your project's versions.</p><div class="bar" id="b"><i></i></div>
</div><script>
const app = ")" + url + R"(";
const ping = "http://127.0.0.1:)" + std::to_string(port) + R"(/api/version";
const until = Date.now() + )" + std::to_string(timeoutMs) + R"(;
async function poll() {
  try {
    await fetch(ping, { mode: "no-cors", cache: "no-store" });
    location.replace(app);
    return;
  } catch (e) {}
  if (Date.now() > until) {
    document.getElementById("t").textContent = "Ableton Commit didn't start";
    document.getElementById("m").innerHTML = "What it said is in <code>)" + htmlEscape(logFile) + R"(</code>. Close this window and open it again to try once more.";
    document.getElementById("b").remove();
    return;
  }
  setTimeout(poll, 400);
}
poll();
</script></body></html>)";
}

/// Shown when there's no engine to start.
inline std::string noEnginePage(const std::string& looked)
{
    return std::string("<!doctype html><html><head><meta charset=\"utf-8\"><title>Ableton Commit</title>") +
           kPageStyle + R"(</head><body><div class="box"><div class="logo"></div>
<h1>Ableton Commit's engine is missing</h1>
<p>The plug-in looked in <code>)" + htmlEscape(looked) + R"(</code>.</p>
<p>Install Ableton Commit again (its installer puts the engine inside the plug-in).</p>
</div></body></html>)";
}

} // namespace acm

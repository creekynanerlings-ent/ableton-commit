// The pages the plug-in shows itself before the app's page can: while the
// engine starts (it asks until the engine answers, then goes to the app),
// and when it couldn't start.
#pragma once

#include <string>

namespace dcm {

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

/// Shown while the engine starts: asks the plug-in every 400 ms for the
/// app's address (window.dcmPluginEngineUrl: "" until an engine has proved
/// itself), then goes there; after timeoutMs, says so. The token isn't in
/// this page: the plug-in hands over the address only once the engine is checked.
inline std::string startingPage(int timeoutMs, const std::string& logFile)
{
    return std::string("<!doctype html><html><head><meta charset=\"utf-8\"><title>DAW Commit</title>") +
           kPageStyle + R"(</head><body><div class="box"><div class="logo"></div>
<h1 id="t">Starting DAW Commit…</h1><p id="m">Reading your project's versions.</p><div class="bar" id="b"><i></i></div>
</div><script>
const until = Date.now() + )" + std::to_string(timeoutMs) + R"(;
async function poll() {
  try {
    const url = window.dcmPluginEngineUrl ? await window.dcmPluginEngineUrl() : "";
    if (url) {
      location.replace(url);
      return;
    }
  } catch (e) {}
  if (Date.now() > until) {
    document.getElementById("t").textContent = "DAW Commit didn't start";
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
    return std::string("<!doctype html><html><head><meta charset=\"utf-8\"><title>DAW Commit</title>") +
           kPageStyle + R"(</head><body><div class="box"><div class="logo"></div>
<h1>DAW Commit's engine is missing</h1>
<p>The plug-in looked in <code>)" + htmlEscape(looked) + R"(</code>.</p>
<p>Install DAW Commit again (its installer puts the engine inside the plug-in).</p>
</div></body></html>)";
}

} // namespace dcm

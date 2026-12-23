// The page the plug-in shows itself before the app's page can: while it
// finds or starts the engine (it asks until the engine answers, then goes to
// the app), and when there's none or it couldn't start.
#pragma once

#include <string>

namespace dcm {

/// s as a JavaScript string literal, safe inside a <script> (no "</script>").
inline std::string jsString(const std::string& s)
{
    static const char* hex = "0123456789abcdef";
    std::string out = "\"";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') {
            out += '\\';
            out += char(c);
        } else if (c < 0x20 || c == '<' || c == '>' || c == '&') {
            out += "\\u00";
            out += hex[c >> 4];
            out += hex[c & 15];
        } else {
            out += char(c);
        }
    }
    return out + "\"";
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
const say = (title, text) => {
  document.getElementById("t").textContent = title;
  document.getElementById("m").replaceChildren(...text);
  document.getElementById("b").remove();
};
const code = (t) => Object.assign(document.createElement("code"), { textContent: t });
async function poll() {
  let url = "";
  try {
    url = window.dcmPluginEngineUrl ? await window.dcmPluginEngineUrl() : "";
  } catch (e) {}
  if (url.startsWith("missing:"))
    return say("DAW Commit's engine is missing", ["The plug-in looked in ", code(url.slice(8)),
      ". Install DAW Commit again (its installer puts the engine inside the plug-in)."]);
  if (url === "failed" || (!url && Date.now() > until))
    return say("DAW Commit didn't start", ["What it said is in ", code()" + jsString(logFile) + R"(),
      ". Close this window and open it again to try once more."]);
  if (url)
    return location.replace(url);
  setTimeout(poll, 150); // (the finder checks in the background: an engine already running answers at once)
}
poll();
</script></body></html>)";
}

} // namespace dcm

#include "editor.h"

#include <chrono>
#include <cstdlib>

#include "choc/gui/choc_WebView.h"
#include "controller.h"
#include "engine.h"
#include "pages.h"

using namespace Steinberg;

namespace dcm {

Editor::Editor(Controller* c)
    : CPluginView(nullptr), controller(c),
      finder([] { return runningEngine(engineCardFile()); }, [] { return !startOwnEngine().empty(); })
{
    ViewRect r(0, 0, kWidth, kHeight);
    setRect(r);
}

Editor::~Editor() { stopHeartbeat(); }

tresult PLUGIN_API Editor::isPlatformTypeSupported(FIDString type)
{
#if defined(__APPLE__)
    return std::string(type) == kPlatformTypeNSView ? kResultTrue : kResultFalse;
#elif defined(_WIN32)
    return std::string(type) == kPlatformTypeHWND ? kResultTrue : kResultFalse;
#else
    return kResultFalse;
#endif
}

tresult PLUGIN_API Editor::checkSizeConstraint(ViewRect* r)
{
    if (r->getWidth() < kMinWidth)
        r->right = r->left + kMinWidth;
    if (r->getHeight() < kMinHeight)
        r->bottom = r->top + kMinHeight;
    return kResultTrue;
}

tresult PLUGIN_API Editor::onSize(ViewRect* newSize)
{
    CPluginView::onSize(newSize);
    if (web)
        platform::resize(web->getViewHandle(), newSize->getWidth(), newSize->getHeight());
    if (message)
        platform::resize(message, newSize->getWidth(), newSize->getHeight());
    return kResultTrue;
}

void Editor::attachedToParent()
{
    choc::ui::WebView::Options o;
    o.acceptsFirstMouseClick = true; // (a click in Live's floating window works at once)
    o.transparentBackground = false;
    o.enableJavascriptClipboardAccess = false;
    o.enableDebugMode = std::getenv("DCM_PLUGIN_DEBUG") != nullptr;
    // Only the engine's page: links elsewhere don't open in here.
    o.shouldAllowRequest = [this](const choc::ui::WebView::Options::Request& r) {
        // (before an engine is found: only the plug-in's own pages, set as HTML)
        auto port = enginePort.load();
        return port > 0 && isEngineUrl(r.uri, port);
    };
    o.webviewIsReady = [this](choc::ui::WebView&) { load(); };
    web = std::make_unique<choc::ui::WebView>(o);
    if (!web->loadedOK()) {
        // (On Windows: no WebView2 runtime. Say so, rather than a blank window.)
        web.reset();
        message = platform::showNoWebView(systemWindow, rect.getWidth(), rect.getHeight());
        return;
    }
    bindFunctions();
    platform::attach(systemWindow, web->getViewHandle(), rect.getWidth(), rect.getHeight());
    if (web->isReady())
        load();
    startHeartbeat();
}

void Editor::removedFromParent()
{
    stopHeartbeat();
    if (web) {
        platform::detach(web->getViewHandle());
        web.reset();
    }
    if (message) {
        platform::destroyMessage(message);
        message = nullptr;
    }
}

void Editor::load()
{
    // The starting page at once; it asks dcmPluginEngineUrl until the finder
    // has an engine (straight away when one already runs). (webviewIsReady
    // and attachedToParent can both ask: a second request joins the first.)
    if (!web)
        return;
    finder.request(true);
    showStartingPage();
}

std::string Editor::lookedFor()
{
    const char* env = std::getenv("DCM_ENGINE");
    auto candidates = engineCandidates(bundleResources(), env ? env : "", homeFolder());
    auto engine = findEngine(candidates);
    if (!engine.empty())
        return engine;
    return candidates.size() > 1 ? candidates[1] : bundleResources();
}

/// Starts the engine this plug-in carries (or DCM_ENGINE) on any free port;
/// its path, or "". (A second engine started meanwhile by another window
/// exits at once: one runs per user.)
std::string Editor::startOwnEngine()
{
    const char* env = std::getenv("DCM_ENGINE");
    auto engine = findEngine(engineCandidates(bundleResources(), env ? env : "", homeFolder()));
    if (engine.empty() || !startEngine(engine, 0, kIdleExitSeconds, engineLogFile()))
        return {};
    return engine;
}

void Editor::startHeartbeat()
{
    stopHeartbeat();
    heartbeatStop = false;
    heartbeat = std::thread([this] {
        std::unique_lock<std::mutex> lock(heartbeatMutex);
        while (!heartbeatWake.wait_for(lock, std::chrono::seconds(kHeartbeatSeconds), [this] { return heartbeatStop; })) {
            lock.unlock();
            // Asking keeps the engine from stopping for being idle. If it
            // stopped anyway, start another. It listens on a new port with a
            // new token: the page's next request fails, and the page then asks
            // the plug-in to go to it (dcmPluginStartEngine). (This thread
            // never touches the web view: the window may be closing.)
            if (!runningEngine(engineCardFile(), 1000) && !runningEngine(engineCardFile(), 2000))
                startOwnEngine();
            lock.lock();
        }
    });
}

void Editor::showStartingPage()
{
    if (web)
        web->setHTML(startingPage(30000, engineLogFile()));
}

void Editor::stopHeartbeat()
{
    {
        std::lock_guard<std::mutex> lock(heartbeatMutex);
        heartbeatStop = true;
    }
    heartbeatWake.notify_all();
    if (heartbeat.joinable())
        heartbeat.join();
}

void Editor::bindFunctions()
{
    // The page asks for these with window.dcmPluginGetProject() and so on
    // (ui/src/lib/bridge.ts); each answers with a promise.
    web->bind("dcmPluginGetProject", [this](const choc::value::ValueView&) -> choc::value::Value {
        return choc::value::createString(controller->project());
    });
    web->bind("dcmPluginSetProject", [this](const choc::value::ValueView& args) -> choc::value::Value {
        if (args.isArray() && args.size() > 0 && args[0].isString())
            controller->setProject(std::string(args[0].getString()));
        return choc::value::createBool(true);
    });
    web->bind("dcmPluginStartEngine", [this](const choc::value::ValueView&) -> choc::value::Value {
        // The page lost its engine: look again (a new one may run on a new
        // port), starting one if there's none, and wait on the starting page.
        finder.request(true);
        showStartingPage();
        return choc::value::createBool(true);
    });
    // The starting page asks this until it answers: the app's page with the
    // token once an engine has proved it holds that token, "missing:<where
    // the plug-in looked>" when there's no engine to start, "failed" when it
    // started but never answered, "" while the finder is still looking.
    // (Never waits: it only reads what the finder found.)
    web->bind("dcmPluginEngineUrl", [this](const choc::value::ValueView&) -> choc::value::Value {
        auto card = finder.latest();
        if (!card) {
            if (finder.missing())
                return choc::value::createString("missing:" + lookedFor());
            if (finder.failed())
                return choc::value::createString("failed");
            if (!finder.searching())
                finder.request(true);
            return choc::value::createString("");
        }
        enginePort = card->port;
        return choc::value::createString(pageUrlWithToken(card->port, controller->project(), card->token));
    });
    web->bind("dcmPluginChooseFolder", [this](const choc::value::ValueView&) -> choc::value::Value {
        return choc::value::createString(platform::chooseFolder(systemWindow, controller->project()));
    });
}

} // namespace dcm

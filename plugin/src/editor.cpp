#include "editor.h"

#include <cstdlib>

#include "choc/gui/choc_WebView.h"
#include "controller.h"
#include "engine.h"
#include "pages.h"

using namespace Steinberg;

namespace acm {

Editor::Editor(Controller* c) : CPluginView(nullptr), controller(c)
{
    ViewRect r(0, 0, kWidth, kHeight);
    setRect(r);
}

Editor::~Editor() = default;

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
    return kResultTrue;
}

void Editor::attachedToParent()
{
    choc::ui::WebView::Options o;
    o.acceptsFirstMouseClick = true; // (a click in Live's floating window works at once)
    o.transparentBackground = false;
    o.enableJavascriptClipboardAccess = false;
    o.enableDebugMode = std::getenv("ACM_PLUGIN_DEBUG") != nullptr;
    // Only the engine's page: links elsewhere don't open in here.
    o.shouldAllowRequest = [](const choc::ui::WebView::Options::Request& r) { return isEngineUrl(r.uri, kPort); };
    o.webviewIsReady = [this](choc::ui::WebView&) { load(); };
    web = std::make_unique<choc::ui::WebView>(o);
    if (!web->loadedOK()) {
        web.reset();
        return;
    }
    bindFunctions();
    platform::attach(systemWindow, web->getViewHandle(), rect.getWidth(), rect.getHeight());
    if (web->isReady())
        load();
}

void Editor::removedFromParent()
{
    if (web) {
        platform::detach(web->getViewHandle());
        web.reset();
    }
}

void Editor::load()
{
    if (!web || loading) // (webviewIsReady and attachedToParent can both ask)
        return;
    loading = true;
    auto url = pageUrl(kPort, controller->project());
    if (engineAnswers(kPort)) {
        web->navigate(url);
    } else {
        const char* env = std::getenv("ACM_ENGINE");
        auto candidates = engineCandidates(bundleResources(), env ? env : "", homeFolder());
        auto engine = findEngine(candidates);
        if (engine.empty())
            web->setHTML(noEnginePage(candidates.size() > 1 ? candidates[1] : bundleResources()));
        else if (!startEngine(engine, kPort, kIdleExitSeconds, engineLogFile()))
            web->setHTML(noEnginePage(engine));
        else
            web->setHTML(startingPage(url, kPort, 30000, engineLogFile()));
    }
    loading = false;
}

void Editor::bindFunctions()
{
    // The page asks for these with window.acmPluginGetProject() and so on
    // (ui/src/lib/bridge.ts); each answers with a promise.
    web->bind("acmPluginGetProject", [this](const choc::value::ValueView&) -> choc::value::Value {
        return choc::value::createString(controller->project());
    });
    web->bind("acmPluginSetProject", [this](const choc::value::ValueView& args) -> choc::value::Value {
        if (args.isArray() && args.size() > 0 && args[0].isString())
            controller->setProject(std::string(args[0].getString()));
        return choc::value::createBool(true);
    });
    web->bind("acmPluginChooseFolder", [this](const choc::value::ValueView&) -> choc::value::Value {
        return choc::value::createString(platform::chooseFolder(systemWindow, controller->project()));
    });
}

} // namespace acm

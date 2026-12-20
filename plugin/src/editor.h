// The plug-in's window: the app's page in the system's web view (WKWebView
// on macOS, WebView2 on Windows), resizable. Opening it starts the engine
// when nothing answers yet.
#pragma once

#include <memory>
#include <string>

#include "public.sdk/source/common/pluginview.h"

namespace choc::ui {
class WebView;
}

namespace acm {

class Controller;

class Editor : public Steinberg::CPluginView {
public:
    explicit Editor(Controller* controller);
    ~Editor() override;

    Steinberg::tresult PLUGIN_API isPlatformTypeSupported(Steinberg::FIDString type) SMTG_OVERRIDE;
    Steinberg::tresult PLUGIN_API canResize() SMTG_OVERRIDE { return Steinberg::kResultTrue; }
    Steinberg::tresult PLUGIN_API checkSizeConstraint(Steinberg::ViewRect* rect) SMTG_OVERRIDE;
    Steinberg::tresult PLUGIN_API onSize(Steinberg::ViewRect* newSize) SMTG_OVERRIDE;

    void attachedToParent() override;
    void removedFromParent() override;

    static constexpr int kWidth = 900, kHeight = 620, kMinWidth = 520, kMinHeight = 260;

private:
    void load();
    void bindFunctions();

    Steinberg::IPtr<Controller> controller;
    std::unique_ptr<choc::ui::WebView> web;
    bool loading = false;
};

// What each system does (platform_mac.mm, platform_win.cpp).
namespace platform {
/// Puts the web view's own view/window inside the host's.
void attach(void* parent, void* child, int width, int height);
void resize(void* child, int width, int height);
void detach(void* child);
/// The system's "choose a folder" dialog; "" when cancelled.
std::string chooseFolder(void* parent, const std::string& start);
} // namespace platform

} // namespace acm

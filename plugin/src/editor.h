// The plug-in's window: the app's page in the system's web view (WKWebView
// on macOS, WebView2 on Windows), resizable. Opening it finds the user's
// engine (engine.json, checked with /api/hello) or starts one.
#pragma once

#include <atomic>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

#include "finder.h"
#include "public.sdk/source/common/pluginview.h"

namespace choc::ui {
class WebView;
}

namespace dcm {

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
    void showStartingPage();
    std::string lookedFor();
    static std::string startOwnEngine();
    void bindFunctions();
    void startHeartbeat();
    void stopHeartbeat();

    // While the window exists, a background thread asks the engine every
    // kHeartbeatSeconds: that keeps it from stopping for being idle while the
    // page is hidden (Live in the background stops the page's own polling),
    // and starts it again if it stopped anyway.
    static constexpr int kHeartbeatSeconds = 60;

    Steinberg::IPtr<Controller> controller;
    std::unique_ptr<choc::ui::WebView> web;
    void* message = nullptr; // (showNoWebView's, while there's no web view)
    // Finds (or starts) the engine on a thread of its own: nothing that waits
    // for the engine runs on Live's interface thread.
    EngineFinder finder;
    // The engine's port once one proved itself (0 before): the only place the
    // web view may go.
    std::atomic<int> enginePort{0};
    std::thread heartbeat;
    std::mutex heartbeatMutex;
    std::condition_variable heartbeatWake;
    bool heartbeatStop = false;
};

// What each system does (platform_mac.mm, platform_win.cpp).
namespace platform {
/// Puts the web view's own view/window inside the host's.
void attach(void* parent, void* child, int width, int height);
void resize(void* child, int width, int height);
void detach(void* child);
/// Shown in place of the app when the system's web view can't start (on
/// Windows: the WebView2 runtime is missing). A view/window of its own,
/// inside parent; resize() sizes it. destroyMessage() takes it away.
void* showNoWebView(void* parent, int width, int height);
void destroyMessage(void* view);
/// The system's "choose a folder" dialog; "" when cancelled.
std::string chooseFolder(void* parent, const std::string& start);
} // namespace platform

} // namespace dcm

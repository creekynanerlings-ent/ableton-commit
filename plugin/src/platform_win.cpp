// Windows: the web view's window inside Live's, the message shown when
// there's no WebView2 runtime, and the system's folder dialog
// (IFileOpenDialog).
#include <string>

#include <windows.h>
#include <shellapi.h>
#include <shobjidl.h>

namespace dcm::platform {

void attach(void* parent, void* child, int width, int height)
{
    HWND c = static_cast<HWND>(child);
    if (!parent || !c)
        return;
    SetParent(c, static_cast<HWND>(parent));
    LONG_PTR style = GetWindowLongPtrW(c, GWL_STYLE);
    style = (style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME)) | WS_CHILD | WS_VISIBLE;
    SetWindowLongPtrW(c, GWL_STYLE, style);
    SetWindowPos(c, nullptr, 0, 0, width, height, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW);
}

void resize(void* child, int width, int height)
{
    if (child)
        SetWindowPos(static_cast<HWND>(child), nullptr, 0, 0, width, height, SWP_NOZORDER | SWP_NOMOVE);
}

void detach(void* child)
{
    if (child) {
        ShowWindow(static_cast<HWND>(child), SW_HIDE);
        SetParent(static_cast<HWND>(child), nullptr);
    }
}

// --- no WebView2: a window of our own with the message and a button ---

static const wchar_t* kMessageClass = L"DAWCommitNoWebView";
static const wchar_t* kWebView2Page = L"https://developer.microsoft.com/microsoft-edge/webview2/";
static const wchar_t* kMessageText =
    L"DAW Commit needs Microsoft Edge WebView2 Runtime to show its window, and it isn't on this PC.\r\n\r\n"
    L"It's free from Microsoft: click the button, download and install the \"Evergreen\" runtime, "
    L"then close this window and open it again. Your music isn't affected: the plug-in passes "
    L"sound through as before.";
enum { kTextId = 1, kButtonId = 2 };

static void layoutMessage(HWND w)
{
    RECT r;
    GetClientRect(w, &r);
    int width = r.right - r.left, height = r.bottom - r.top;
    int pad = 32, textW = width - 2 * pad > 200 ? width - 2 * pad : 200;
    SetWindowPos(GetDlgItem(w, kTextId), nullptr, pad, height / 2 - 90, textW, 110, SWP_NOZORDER);
    SetWindowPos(GetDlgItem(w, kButtonId), nullptr, pad, height / 2 + 30, 300, 34, SWP_NOZORDER);
}

static LRESULT CALLBACK messageProc(HWND w, UINT msg, WPARAM wp, LPARAM lp)
{
    switch (msg) {
    case WM_CREATE: {
        auto font = static_cast<HFONT>(GetStockObject(DEFAULT_GUI_FONT));
        HWND text = CreateWindowExW(0, L"STATIC", kMessageText, WS_CHILD | WS_VISIBLE | SS_LEFT, 0, 0, 0, 0, w,
                                    reinterpret_cast<HMENU>(static_cast<INT_PTR>(kTextId)), nullptr, nullptr);
        HWND button = CreateWindowExW(0, L"BUTTON", L"Get WebView2 from Microsoft", WS_CHILD | WS_VISIBLE | BS_PUSHBUTTON,
                                      0, 0, 0, 0, w, reinterpret_cast<HMENU>(static_cast<INT_PTR>(kButtonId)), nullptr,
                                      nullptr);
        SendMessageW(text, WM_SETFONT, reinterpret_cast<WPARAM>(font), TRUE);
        SendMessageW(button, WM_SETFONT, reinterpret_cast<WPARAM>(font), TRUE);
        layoutMessage(w);
        return 0;
    }
    case WM_SIZE:
        layoutMessage(w);
        return 0;
    case WM_COMMAND:
        if (LOWORD(wp) == kButtonId)
            ShellExecuteW(nullptr, L"open", kWebView2Page, nullptr, nullptr, SW_SHOWNORMAL);
        return 0;
    case WM_CTLCOLORSTATIC:
        SetBkMode(reinterpret_cast<HDC>(wp), TRANSPARENT);
        return reinterpret_cast<LRESULT>(GetSysColorBrush(COLOR_WINDOW));
    }
    return DefWindowProcW(w, msg, wp, lp);
}

static HINSTANCE thisModule()
{
    HMODULE m = nullptr;
    GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                       reinterpret_cast<LPCWSTR>(&messageProc), &m);
    return m;
}

void* showNoWebView(void* parent, int width, int height)
{
    if (!parent)
        return nullptr;
    HINSTANCE module = thisModule();
    WNDCLASSW wc = {};
    wc.lpfnWndProc = messageProc;
    wc.hInstance = module;
    wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    wc.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    wc.lpszClassName = kMessageClass;
    RegisterClassW(&wc); // (fails harmlessly when a window before already registered it)
    return CreateWindowExW(0, kMessageClass, L"", WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN, 0, 0, width, height,
                           static_cast<HWND>(parent), nullptr, module, nullptr);
}

void destroyMessage(void* view)
{
    if (!view)
        return;
    DestroyWindow(static_cast<HWND>(view));
    // (Unregistered once its last window is gone: Live may unload the
    // plug-in, and a class left pointing at its code would crash the next one.
    // Fails harmlessly while another window still uses it.)
    UnregisterClassW(kMessageClass, thisModule());
}

static std::string narrow(const wchar_t* w)
{
    int n = WideCharToMultiByte(CP_UTF8, 0, w, -1, nullptr, 0, nullptr, nullptr);
    std::string s(n > 0 ? n - 1 : 0, '\0');
    if (n > 1)
        WideCharToMultiByte(CP_UTF8, 0, w, -1, s.data(), n, nullptr, nullptr);
    return s;
}

std::string chooseFolder(void* parent, const std::string&)
{
    std::string out;
    HRESULT init = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    IFileOpenDialog* dlg = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&dlg)))) {
        DWORD opts = 0;
        dlg->GetOptions(&opts);
        dlg->SetOptions(opts | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST);
        dlg->SetTitle(L"Choose the Live project folder (the one with \"Ableton Project Info\" in it)");
        if (SUCCEEDED(dlg->Show(static_cast<HWND>(parent)))) {
            IShellItem* item = nullptr;
            if (SUCCEEDED(dlg->GetResult(&item))) {
                PWSTR path = nullptr;
                if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path))) {
                    out = narrow(path);
                    CoTaskMemFree(path);
                }
                item->Release();
            }
        }
        dlg->Release();
    }
    if (SUCCEEDED(init))
        CoUninitialize();
    return out;
}

} // namespace dcm::platform

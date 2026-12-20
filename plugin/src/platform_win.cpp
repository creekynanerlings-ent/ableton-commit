// Windows: the web view's window inside Live's, and the system's folder
// dialog (IFileOpenDialog).
#include <string>

#include <windows.h>
#include <shobjidl.h>

namespace acm::platform {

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

} // namespace acm::platform

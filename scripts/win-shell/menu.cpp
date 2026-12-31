#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <new>
#include <string>

// Hosted by the packaged COM surrogate. Never initialize Python or Qt here.
static constexpr GUID commandId = {0x69bce721,0x5597,0x44d2,{0xaa,0xbd,0x17,0xa2,0x5c,0xb9,0x34,0xfb}};
static LONG objects;
static HMODULE module;

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) module = instance;
    return TRUE;
}

static HRESULT currentFolder(IUnknown* site, IShellItem** result) {
    if (!site) return E_FAIL;
    IFolderView* view = nullptr;
    HRESULT hr = IUnknown_QueryService(site, SID_SFolderView, IID_PPV_ARGS(&view));
    if (FAILED(hr)) return hr;
    IPersistFolder2* folder = nullptr;
    hr = view->GetFolder(IID_PPV_ARGS(&folder));
    view->Release();
    if (FAILED(hr)) return hr;
    PIDLIST_ABSOLUTE pidl = nullptr;
    hr = folder->GetCurFolder(&pidl);
    folder->Release();
    if (FAILED(hr)) return hr;
    hr = SHCreateItemFromIDList(pidl, IID_PPV_ARGS(result));
    CoTaskMemFree(pidl);
    return hr;
}

class Command final : public IExplorerCommand, public IObjectWithSite {
    LONG refs = 1;
    IUnknown* site = nullptr;
public:
    Command() { InterlockedIncrement(&objects); }
    ~Command() { if (site) site->Release(); InterlockedDecrement(&objects); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        *out = nullptr;
        if (iid == IID_IUnknown || iid == IID_IExplorerCommand) *out = static_cast<IExplorerCommand*>(this);
        else if (iid == IID_IObjectWithSite) *out = static_cast<IObjectWithSite*>(this);
        else return E_NOINTERFACE;
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n = InterlockedDecrement(&refs);
        if (!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE SetSite(IUnknown* value) override {
        if (value) value->AddRef();
        if (site) site->Release();
        site = value;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetSite(REFIID iid, void** out) override {
        *out = nullptr;
        return site ? site->QueryInterface(iid, out) : E_FAIL;
    }
    HRESULT STDMETHODCALLTYPE GetTitle(IShellItemArray*, PWSTR* out) override {
        WCHAR label[100] = {};
        DWORD size = sizeof(label);
        LSTATUS error = RegGetValueW(HKEY_CURRENT_USER, L"Software\\AddBean\\DDTool\\Explorer",
                                     L"Label", RRF_RT_REG_SZ, nullptr, label, &size);
        return SHStrDupW(error ? L"DDTool" : label, out);
    }
    HRESULT STDMETHODCALLTYPE GetIcon(IShellItemArray*, PWSTR* out) override {
        WCHAR path[MAX_PATH];
        if (!GetModuleFileNameW(module, path, MAX_PATH) || !PathRemoveFileSpecW(path)
            || !PathAppendW(path, L"DDTool.exe")) return E_FAIL;
        return SHStrDupW(path, out);
    }
    HRESULT STDMETHODCALLTYPE GetToolTip(IShellItemArray*, PWSTR* out) override { *out = nullptr; return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE GetCanonicalName(GUID* out) override { *out = commandId; return S_OK; }
    HRESULT STDMETHODCALLTYPE GetFlags(EXPCMDFLAGS* out) override { *out = ECF_DEFAULT; return S_OK; }
    HRESULT STDMETHODCALLTYPE EnumSubCommands(IEnumExplorerCommand** out) override { *out = nullptr; return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE GetState(IShellItemArray* items, BOOL, EXPCMDSTATE* out) override {
        DWORD count = 0;
        *out = items && (FAILED(items->GetCount(&count)) || count > 1) ? ECS_HIDDEN : ECS_ENABLED;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Invoke(IShellItemArray* items, IBindCtx*) override try {
        DWORD count = 0;
        if (items && (FAILED(items->GetCount(&count)) || count > 1)) return E_INVALIDARG;
        IShellItem* item = nullptr;
        HRESULT hr = count ? items->GetItemAt(0, &item) : currentFolder(site, &item);
        if (FAILED(hr)) return hr;
        PWSTR raw = nullptr;
        hr = item->GetDisplayName(SIGDN_FILESYSPATH, &raw);
        item->Release();
        if (FAILED(hr)) return hr;
        std::wstring path(raw);
        CoTaskMemFree(raw);
        if (path.empty() || path.find(L'"') != std::wstring::npos) return E_INVALIDARG;
        DWORD attrs = GetFileAttributesW(path.c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES) return HRESULT_FROM_WIN32(GetLastError());
        bool directory = (attrs & FILE_ATTRIBUTE_DIRECTORY) != 0;
        if (!count && !directory) return E_INVALIDARG;
        PWSTR exe = nullptr;
        hr = GetIcon(nullptr, &exe);
        if (FAILED(hr)) return hr;
        std::wstring program(exe);
        CoTaskMemFree(exe);
        std::wstring args = L"\"" + program + L"\" --shell-shortcut ";
        args += !count ? L"background" : directory ? L"directory" : L"file";
        if (path.back() == L'\\') path += L".";
        args += L" \"" + path + L"\"";
        STARTUPINFOW si = {sizeof(si)};
        PROCESS_INFORMATION pi = {};
        if (!CreateProcessW(program.c_str(), args.data(), nullptr, nullptr, FALSE, 0,
                            nullptr, nullptr, &si, &pi)) return HRESULT_FROM_WIN32(GetLastError());
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
        return S_OK;
    } catch (...) { return E_OUTOFMEMORY; }
};

class Factory final : public IClassFactory {
public:
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        *out = nullptr;
        if (iid != IID_IUnknown && iid != IID_IClassFactory) return E_NOINTERFACE;
        *out = this;
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&objects); }
    ULONG STDMETHODCALLTYPE Release() override { return InterlockedDecrement(&objects); }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        if (lock) AddRef(); else Release();
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer, REFIID iid, void** out) override {
        *out = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        auto cmd = new(std::nothrow) Command;
        if (!cmd) return E_OUTOFMEMORY;
        HRESULT hr = cmd->QueryInterface(iid, out);
        cmd->Release();
        return hr;
    }
};

extern "C" __declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID cls, REFIID iid, void** out) {
    static Factory factory;
    *out = nullptr;
    return cls == commandId ? factory.QueryInterface(iid, out) : CLASS_E_CLASSNOTAVAILABLE;
}
extern "C" __declspec(dllexport) HRESULT WINAPI DllCanUnloadNow() {
    return InterlockedCompareExchange(&objects, 0, 0) ? S_FALSE : S_OK;
}

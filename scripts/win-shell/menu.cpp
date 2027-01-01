#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <new>
#include <string>
#include <vector>
#include <atomic>

// Hosted by the packaged COM surrogate. Never initialize Python or Qt here.
static constexpr GUID smartId = {0x69bce721,0x5597,0x44d2,{0xaa,0xbd,0x17,0xa2,0x5c,0xb9,0x34,0xfb}};
static constexpr GUID pinId = {0x8f3c2a11,0x6d47,0x4b9e,{0xa2,0x15,0x9e,0x70,0xc4,0xd8,0x1b,0x56}};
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

using Entries = std::vector<std::wstring>;
struct Section { std::wstring selector; Entries entries; };
using Sections = std::vector<Section>;
static Sections readEntries(const wchar_t* name) {
    constexpr auto key = L"Software\\AddBean\\DDTool\\Explorer";
    DWORD size = 0;
    if (RegGetValueW(HKEY_CURRENT_USER, key, name, RRF_RT_REG_MULTI_SZ,
                     nullptr, nullptr, &size) || !size || size > 1024 * 1024) return {};
    std::vector<WCHAR> data(size / sizeof(WCHAR) + 2, 0);
    if (RegGetValueW(HKEY_CURRENT_USER, key, name, RRF_RT_REG_MULTI_SZ,
                     nullptr, data.data(), &size)) return {};
    Sections result;
    for (auto pos = data.data(); *pos; pos += wcslen(pos) + 1) {
        if (*pos == L':') result.push_back({pos + 1, {}});
        else if (!result.empty() && wcslen(pos) > 24 && wcsspn(pos, L"0123456789abcdef") >= 24)
            result.back().entries.emplace_back(pos);
    }
    return result;
}

class Command final : public IExplorerCommand, public IObjectWithSite {
    LONG refs = 1;
    IUnknown* site = nullptr;
    const GUID id;
    const wchar_t* valueName;
    const wchar_t* title;
    const Sections sections;
    const std::wstring entry;
    std::atomic<const Entries*> selected{nullptr};

    // EnumSubCommands receives no selection. Snapshot it from Explorer's
    // state/title callbacks; enumerators retain the immutable section.
    void select(IShellItemArray* items, DWORD count) {
        const wchar_t* group = L"background";
        if (count) {
            IShellItem* item = nullptr;
            if (FAILED(items->GetItemAt(0, &item))) { selected = nullptr; return; }
            PWSTR raw = nullptr;
            HRESULT hr = item->GetDisplayName(SIGDN_FILESYSPATH, &raw);
            item->Release();
            if (FAILED(hr)) { selected = nullptr; return; }
            DWORD attrs = GetFileAttributesW(raw);
            if (attrs == INVALID_FILE_ATTRIBUTES) {
                CoTaskMemFree(raw);
                selected = nullptr;
                return;
            }
            if (attrs & FILE_ATTRIBUTE_DIRECTORY) {
                group = L"directory";
                WCHAR wrapper[MAX_PATH];
                if (PathCombineW(wrapper, raw, L"gradlew.bat") && PathFileExistsW(wrapper))
                    group = L"project";
            } else {
                group = L"file";
                auto ext = PathFindExtensionW(raw);
                const auto length = wcslen(ext);
                for (const auto& section : sections) {
                    auto part = section.selector.c_str();
                    while (*part == L'.') {
                        auto size = wcscspn(part, L"|");
                        if (length == size && !_wcsnicmp(part, ext, size)) {
                            CoTaskMemFree(raw);
                            selected = section.entries.empty() ? nullptr : &section.entries;
                            return;
                        }
                        if (!part[size]) break;
                        part += size + 1;
                    }
                }
            }
            CoTaskMemFree(raw);
        }
        for (const auto& section : sections)
            if (section.selector == group) {
                selected = section.entries.empty() ? nullptr : &section.entries;
                return;
            }
        selected = nullptr;
    }
public:
    Command(const GUID& commandId, const wchar_t* entriesName, const wchar_t* label)
        : id(commandId), valueName(entriesName), title(label), sections(readEntries(entriesName)) {
        InterlockedIncrement(&objects);
    }
    Command(const std::wstring& value, IUnknown* parent, const GUID& commandId)
        : id(commandId), valueName(L""), title(L""), entry(value) {
        SetSite(parent);
        InterlockedIncrement(&objects);
    }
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
    HRESULT STDMETHODCALLTYPE GetTitle(IShellItemArray* items, PWSTR* out) override {
        if (!entry.empty()) return SHStrDupW(entry.c_str() + (entry[24] == L'\t' ? 25 : 24), out);
        DWORD count = 0;
        if (items && SUCCEEDED(items->GetCount(&count)) && count <= 1) select(items, count);
        return SHStrDupW(title, out);
    }
    HRESULT STDMETHODCALLTYPE GetIcon(IShellItemArray*, PWSTR* out) override {
        WCHAR path[MAX_PATH];
        if (!GetModuleFileNameW(module, path, MAX_PATH) || !PathRemoveFileSpecW(path)
            || !PathAppendW(path, L"DDTool.exe")) return E_FAIL;
        return SHStrDupW(path, out);
    }
    HRESULT STDMETHODCALLTYPE GetToolTip(IShellItemArray*, PWSTR* out) override { *out = nullptr; return E_NOTIMPL; }
    HRESULT STDMETHODCALLTYPE GetCanonicalName(GUID* out) override {
        *out = id;
        // Each child needs a stable identity distinct from its siblings.
        if (!entry.empty()) {
            auto bytes = reinterpret_cast<unsigned char*>(out);
            for (size_t i = 0; i < 12; ++i) {
                WCHAR pair[] = {entry[i * 2], entry[i * 2 + 1], 0};
                bytes[4 + i] = static_cast<unsigned char>(wcstoul(pair, nullptr, 16));
            }
        }
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetFlags(EXPCMDFLAGS* out) override {
        *out = !sections.empty() ? ECF_HASSUBCOMMANDS :
               !entry.empty() && entry[24] == L'\t' ? ECF_SEPARATORBEFORE : ECF_DEFAULT;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE EnumSubCommands(IEnumExplorerCommand** out) override;
    HRESULT STDMETHODCALLTYPE GetState(IShellItemArray* items, BOOL, EXPCMDSTATE* out) override {
        DWORD count = 0;
        *out = items && (FAILED(items->GetCount(&count)) || count > 1) ? ECS_HIDDEN : ECS_ENABLED;
        if (*out == ECS_ENABLED && !sections.empty()) {
            select(items, count);
            if (!selected.load()) *out = ECS_HIDDEN;
        } else if (*out == ECS_ENABLED && sections.empty() && entry.empty()) {
            *out = ECS_HIDDEN;
        }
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
        if (!sections.empty()) return E_UNEXPECTED;
        if (!entry.empty()) args += L" --entry=" + entry.substr(0, 24);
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

class CommandEnumerator final : public IEnumExplorerCommand {
    LONG refs = 1;
    Command* parent;
    const Entries& entries;
    IUnknown* site;
    size_t index;
public:
    CommandEnumerator(Command* cmd, const Entries& values, IUnknown* source, size_t start = 0)
        : parent(cmd), entries(values), site(source), index(start) {
        parent->AddRef();
        if (site) site->AddRef();
    }
    ~CommandEnumerator() {
        if (site) site->Release();
        parent->Release();
    }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        *out = nullptr;
        if (iid != IID_IUnknown && iid != IID_IEnumExplorerCommand) return E_NOINTERFACE;
        *out = static_cast<IEnumExplorerCommand*>(this);
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n = InterlockedDecrement(&refs);
        if (!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE Next(ULONG count, IExplorerCommand** items, ULONG* fetched) override {
        if (!items || (!fetched && count != 1)) return E_POINTER;
        if (fetched) *fetched = 0;
        ULONG n = 0;
        try {
            while (n < count && index + n < entries.size()) {
                GUID id = {};
                parent->GetCanonicalName(&id);
                items[n] = new Command(entries[index + n], site, id);
                ++n;
            }
        } catch (...) {
            while (n) items[--n]->Release();
            return E_OUTOFMEMORY;
        }
        index += n;
        if (fetched) *fetched = n;
        return n == count ? S_OK : S_FALSE;
    }
    HRESULT STDMETHODCALLTYPE Skip(ULONG count) override {
        if (count > entries.size() - index) {
            index = entries.size();
            return S_FALSE;
        }
        index += count;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Reset() override { index = 0; return S_OK; }
    HRESULT STDMETHODCALLTYPE Clone(IEnumExplorerCommand** out) override {
        *out = new(std::nothrow) CommandEnumerator(parent, entries, site, index);
        return *out ? S_OK : E_OUTOFMEMORY;
    }
};

HRESULT STDMETHODCALLTYPE Command::EnumSubCommands(IEnumExplorerCommand** out) {
    *out = nullptr;
    const Entries* entries = selected.load();
    if (!entries) return E_NOTIMPL;
    *out = new(std::nothrow) CommandEnumerator(this, *entries, site);
    return *out ? S_OK : E_OUTOFMEMORY;
}

class Factory final : public IClassFactory {
    const GUID id;
    const wchar_t* valueName;
    const wchar_t* title;
public:
    Factory(const GUID& commandId, const wchar_t* entriesName, const wchar_t* label)
        : id(commandId), valueName(entriesName), title(label) {}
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
        Command* cmd;
        try { cmd = new Command(id, valueName, title); } catch (...) { return E_OUTOFMEMORY; }
        if (!cmd) return E_OUTOFMEMORY;
        HRESULT hr = cmd->QueryInterface(iid, out);
        cmd->Release();
        return hr;
    }
};

STDAPI DllGetClassObject(REFCLSID cls, REFIID iid, void** out) {
    static Factory smart(smartId, L"Entries", L"豆荚智能");
    static Factory pin(pinId, L"PinEntries", L"豆荚工具");
    *out = nullptr;
    if (cls == smartId) return smart.QueryInterface(iid, out);
    if (cls == pinId) return pin.QueryInterface(iid, out);
    return CLASS_E_CLASSNOTAVAILABLE;
}
STDAPI DllCanUnloadNow() {
    return InterlockedCompareExchange(&objects, 0, 0) ? S_FALSE : S_OK;
}

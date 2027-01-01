#include <windows.h>
#include <shlobj.h>
#include <cstdio>
#include <string>

static constexpr GUID pinId = {0x8f3c2a11,0x6d47,0x4b9e,{0xa2,0x15,0x9e,0x70,0xc4,0xd8,0x1b,0x56}};

// Redirect HKCU in this process only, without touching a user's real settings.
static HRESULT createTestCommand(IClassFactory* factory, IExplorerCommand** command) {
    std::wstring path = L"Software\\DDToolMenuTest-" + std::to_wstring(GetCurrentProcessId());
    HKEY root = nullptr;
    DWORD disposition = 0;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, path.c_str(), 0, nullptr, REG_OPTION_VOLATILE,
                        KEY_ALL_ACCESS, nullptr, &root, &disposition)) return E_FAIL;
    if (disposition != REG_CREATED_NEW_KEY) { RegCloseKey(root); return E_FAIL; }
    HRESULT result = E_FAIL;
    HKEY key = nullptr;
    if (!RegCreateKeyExW(root, L"Software\\AddBean\\DDTool\\Explorer", 0, nullptr,
                         REG_OPTION_VOLATILE, KEY_ALL_ACCESS, nullptr, &key, nullptr)) {
        constexpr WCHAR entries[] = L":.png|.jpg\0" L"0123456789abcdef01234567Compress\0"
                                    L":file\0" L"123456789abcdef012345678Checksum\0"
                                    L":background\0" L"23456789abcdef0123456789Open\0";
        constexpr WCHAR pins[] = L":file\0" L"3456789abcdef0123456789aFolder\0"
                                 L":directory\0" L"456789abcdef0123456789abProject\0"
                                 L":background\0" L"23456789abcdef0123456789Open\0";
        if (!RegSetValueExW(key, L"Entries", 0, REG_MULTI_SZ, reinterpret_cast<const BYTE*>(entries),
                            sizeof(entries))
            && !RegSetValueExW(key, L"PinEntries", 0, REG_MULTI_SZ, reinterpret_cast<const BYTE*>(pins),
                               sizeof(pins))
            && !RegOverridePredefKey(HKEY_CURRENT_USER, root)) {
            result = factory->CreateInstance(nullptr, IID_PPV_ARGS(command));
            RegOverridePredefKey(HKEY_CURRENT_USER, nullptr);
        }
        RegCloseKey(key);
    }
    RegCloseKey(root);
    RegDeleteTreeW(HKEY_CURRENT_USER, path.c_str());
    return result;
}

static IShellItemArray* selection(const wchar_t* path) {
    if (!path) return nullptr;
    IShellItem* item = nullptr;
    if (FAILED(SHCreateItemFromParsingName(path, nullptr, IID_PPV_ARGS(&item)))) return nullptr;
    IShellItemArray* items = nullptr;
    HRESULT hr = SHCreateShellItemArrayFromShellItem(item, IID_PPV_ARGS(&items));
    item->Release();
    return SUCCEEDED(hr) ? items : nullptr;
}

static bool checkSelection(IExplorerCommand* command, const wchar_t* path, const wchar_t* expected) {
    IShellItemArray* items = selection(path);
    EXPCMDSTATE state = ECS_HIDDEN;
    HRESULT hr = command->GetState(items, TRUE, &state);
    if (items) items->Release();
    if (FAILED(hr) || state != ECS_ENABLED) return false;
    IEnumExplorerCommand* children = nullptr;
    if (FAILED(command->EnumSubCommands(&children))) return false;
    IExplorerCommand* child = nullptr;
    bool ok = children->Next(1, &child, nullptr) == S_OK;
    if (ok) {
        PWSTR title = nullptr;
        ok = SUCCEEDED(child->GetTitle(nullptr, &title)) && title && !wcscmp(title, expected);
        CoTaskMemFree(title);
        child->Release();
    }
    children->Release();
    return ok;
}

static bool checkHidden(IExplorerCommand* command, const wchar_t* path) {
    IShellItemArray* items = selection(path);
    EXPCMDSTATE state = ECS_ENABLED;
    HRESULT hr = command->GetState(items, TRUE, &state);
    if (items) items->Release();
    return SUCCEEDED(hr) && state == ECS_HIDDEN;
}

// Exercise the exact CLSID in AppxManifest.xml without installing anything.
int wmain(int argc, wchar_t** argv) {
    if (argc != 3 || FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 1;
    CLSID id = {};
    if (FAILED(CLSIDFromString(argv[2], &id))) return 2;
    HMODULE dll = LoadLibraryW(argv[1]);
    if (!dll) return 3;
    auto factoryFor = reinterpret_cast<decltype(&DllGetClassObject)>(GetProcAddress(dll, "DllGetClassObject"));
    auto canUnload = reinterpret_cast<decltype(&DllCanUnloadNow)>(GetProcAddress(dll, "DllCanUnloadNow"));
    if (!factoryFor || !canUnload) return 4;
    IClassFactory* factory = nullptr;
    if (FAILED(factoryFor(id, IID_PPV_ARGS(&factory)))) return 5;
    IExplorerCommand* command = nullptr;
    if (FAILED(createTestCommand(factory, &command))) return 6;
    factory->Release();
    GUID canonical = {};
    if (FAILED(command->GetCanonicalName(&canonical)) || canonical != id) return 7;
    PWSTR label = nullptr;
    if (FAILED(command->GetTitle(nullptr, &label)) || !label || !*label) return 8;
    const bool pin = id == pinId;
    const wchar_t* expected = pin ? L"豆荚工具" : L"豆荚智能";
    if (wcscmp(label, expected)) { CoTaskMemFree(label); return 8; }
    CoTaskMemFree(label);
    PWSTR icon = nullptr;
    if (FAILED(command->GetIcon(nullptr, &icon)) || GetFileAttributesW(icon) == INVALID_FILE_ATTRIBUTES) return 9;
    CoTaskMemFree(icon);
    IObjectWithSite* site = nullptr;
    if (FAILED(command->QueryInterface(IID_PPV_ARGS(&site)))) return 10;
    site->Release();
    std::wstring logo(argv[1]);
    logo.resize(logo.find_last_of(L"\\/") + 1);
    logo += L"MenuLogo.png";
    if (pin) {
        if (!checkSelection(command, logo.c_str(), L"Folder")) return 12;
        if (!checkSelection(command, argv[1], L"Folder")) return 13;
        if (!checkSelection(command, nullptr, L"Open")) return 14;
    } else {
        if (!checkSelection(command, logo.c_str(), L"Compress")) return 12;
        if (!checkSelection(command, argv[1], L"Checksum")) return 13;
        if (!checkHidden(command, nullptr)) return 14;
    }
    command->Release();
    if (canUnload() != S_OK) return 11;
    FreeLibrary(dll);
    CoUninitialize();
    return 0;
}

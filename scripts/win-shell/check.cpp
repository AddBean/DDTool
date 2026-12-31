#include <windows.h>
#include <shlobj.h>
#include <cstdio>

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
    if (FAILED(factory->CreateInstance(nullptr, IID_PPV_ARGS(&command)))) return 6;
    factory->Release();
    GUID canonical = {};
    if (FAILED(command->GetCanonicalName(&canonical)) || canonical != id) return 7;
    PWSTR label = nullptr;
    if (FAILED(command->GetTitle(nullptr, &label)) || !label || !*label) return 8;
    CoTaskMemFree(label);
    PWSTR icon = nullptr;
    if (FAILED(command->GetIcon(nullptr, &icon)) || GetFileAttributesW(icon) == INVALID_FILE_ATTRIBUTES) return 9;
    CoTaskMemFree(icon);
    IObjectWithSite* site = nullptr;
    if (FAILED(command->QueryInterface(IID_PPV_ARGS(&site)))) return 10;
    site->Release();
    command->Release();
    if (canUnload() != S_OK) return 11;
    FreeLibrary(dll);
    CoUninitialize();
    return 0;
}

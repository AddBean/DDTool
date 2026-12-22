// UxPlay's dynamically loaded DNS-SD subset, backed by Windows 10+ mDNS.
#include <winsock2.h>
#include <windows.h>
#include <windns.h>
#include <cstdio>
#include <string>
#include <vector>
#include "dns_sd.h"

#define API extern "C" __declspec(dllexport)
API void TXTRecordCreate(TXTRecordRef *r, uint16_t, void *) { r->size = 0; }
API void TXTRecordDeallocate(TXTRecordRef *) {}
API uint16_t TXTRecordGetLength(const TXTRecordRef *r) { return r->size; }
API const void *TXTRecordGetBytesPtr(const TXTRecordRef *r) { return r->bytes; }
API int TXTRecordSetValue(TXTRecordRef *r, const char *key, uint8_t len, const void *value) {
    size_t k = strlen(key), n = k + 1 + len;
    if (n > 255 || r->size + n + 1 > sizeof(r->bytes)) return -1;
    auto p = r->bytes + r->size;
    *p++ = (unsigned char)n;
    memcpy(p, key, k);
    p[k] = '=';
    if (len) memcpy(p + k + 1, value, len);
    r->size += (uint16_t)(n + 1);
    return 0;
}

struct Registration {
    DNS_SERVICE_REGISTER_REQUEST request{};
    HANDLE done = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    DWORD status = ERROR_IO_PENDING;
    ~Registration() {
        if (request.pServiceInstance) DnsServiceFreeInstance(request.pServiceInstance);
        if (done) CloseHandle(done);
    }
};

static void WINAPI complete(DWORD status, void *context, PDNS_SERVICE_INSTANCE instance) {
    auto r = static_cast<Registration *>(context);
    r->status = status;
    if (instance && instance != r->request.pServiceInstance) DnsServiceFreeInstance(instance);
    SetEvent(r->done);
}

static std::wstring wide(const std::string &s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0);
    std::wstring result(n, 0);
    if (n) MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), result.data(), n);
    return result;
}

API int DNSServiceRegister(Registration **out, unsigned, unsigned, const char *name,
        const char *type, const char *, const char *, uint16_t port, uint16_t length,
        const unsigned char *txt, void *, void *) {
    std::vector<std::wstring> fields;
    for (size_t i = 0; i < length;) {
        size_t n = txt[i++];
        if (i + n > length) return -1;
        std::string item((const char *)txt + i, n);
        auto split = item.find('=');
        if (split == std::string::npos) return -1;
        fields.push_back(wide(item.substr(0, split)));
        fields.push_back(wide(item.substr(split + 1)));
        i += n;
    }
    std::vector<PCWSTR> keys, values;
    for (size_t i = 0; i < fields.size(); i += 2) {
        keys.push_back(fields[i].c_str());
        values.push_back(fields[i+1].c_str());
    }
    wchar_t host[256];
    DWORD size = 256;
    if (!GetComputerNameExW(ComputerNameDnsHostname, host, &size)) return -1;
    auto r = new Registration;
    auto &req = r->request;
    req.Version = DNS_QUERY_REQUEST_VERSION1;
    req.pRegisterCompletionCallback = complete;
    req.pQueryContext = r;
    req.pServiceInstance = DnsServiceConstructInstance(
        (wide(name) + L"." + wide(type) + L".local").c_str(),
        (std::wstring(host) + L".local").c_str(), nullptr, nullptr, ntohs(port),
        0, 0, (DWORD)keys.size(), keys.data(), values.data());
    DWORD status = ERROR_INVALID_PARAMETER;
    if (r->done && req.pServiceInstance) {
        status = DnsServiceRegister(&req, nullptr);
        if (status == DNS_REQUEST_PENDING) {
            WaitForSingleObject(r->done, INFINITE);
            status = r->status;
        }
    }
    if (status != ERROR_SUCCESS) {
        fprintf(stderr, "DDTOOL_DNS_ERROR %lu\n", status);
        fflush(stderr);
        delete r;
        return -1;
    }
    if (strcmp(type, "_airplay._tcp") == 0) {
        fprintf(stderr, "DDTOOL_AIRPLAY_READY\n");
        fflush(stderr);
    }
    *out = r;
    return 0;
}

API void DNSServiceRefDeallocate(Registration *r) {
    if (!r) return;
    if (DnsServiceDeRegister(&r->request, nullptr) == DNS_REQUEST_PENDING)
        WaitForSingleObject(r->done, INFINITE);
    delete r;
}

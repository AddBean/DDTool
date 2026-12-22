// Private TXT record layout shared by UxPlay and the Windows DNS adapter.
#pragma once
#include <stdint.h>
typedef struct {
    uint16_t size;
    unsigned char bytes[2048];
} TXTRecordRef;

#pragma once
// Wi-Fi credentials and the shared HTTP key live in wifi_privado.h, which is
// git-ignored. Copy wifi_privado.example.h to wifi_privado.h and fill it in.
#if __has_include("wifi_privado.h")
#include "wifi_privado.h"
#else
#error "Create wifi_privado.h (see wifi_privado.example.h) with WIFI_SSID, WIFI_PASSWORD and WEB_KEY."
#endif

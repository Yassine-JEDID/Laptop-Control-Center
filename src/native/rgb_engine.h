#pragma once

#include <stdint.h>

#ifdef RGB_ENGINE_EXPORTS
#define RGB_API __declspec(dllexport)
#else
#define RGB_API __declspec(dllimport)
#endif

#ifdef __cplusplus
extern "C" {
#endif

RGB_API int  __cdecl rgb_init(const wchar_t* dchu_dll_path);
RGB_API void __cdecl rgb_shutdown(void);
RGB_API void __cdecl rgb_set_effect(const char* effect_name);
RGB_API void __cdecl rgb_set_color(uint8_t r, uint8_t g, uint8_t b, int persist);
RGB_API void __cdecl rgb_set_speed(double speed);
RGB_API void __cdecl rgb_set_brightness(uint8_t brightness, int persist);
RGB_API void __cdecl rgb_set_enabled(int enabled);
RGB_API void __cdecl rgb_get_live_state(uint8_t* out_r, uint8_t* out_g, uint8_t* out_b, double* out_level);

#ifdef __cplusplus
}
#endif

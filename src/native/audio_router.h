#pragma once

#include <stdint.h>

#ifdef AUDIO_ROUTER_EXPORTS
#define AUDIO_API __declspec(dllexport)
#else
#define AUDIO_API __declspec(dllimport)
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct AudioDeviceInfo {
    wchar_t id[128];
    wchar_t name[128];
    float volume;
    int is_default;
} AudioDeviceInfo;

AUDIO_API int  __cdecl audio_init(void);
AUDIO_API void __cdecl audio_shutdown(void);
AUDIO_API int  __cdecl audio_list_outputs(AudioDeviceInfo* out_devices, int max_devices);
AUDIO_API int  __cdecl audio_set_device_volume(const wchar_t* device_id, float volume);
AUDIO_API int  __cdecl audio_set_default_device(const wchar_t* device_id);
AUDIO_API int  __cdecl audio_start_routing(const wchar_t** target_ids, const float* volumes, const int* delays_ms, int count);
AUDIO_API void __cdecl audio_stop_routing(void);
AUDIO_API int  __cdecl audio_update_target(const wchar_t* device_id, float volume, int delay_ms);
AUDIO_API int  __cdecl audio_is_routing(void);
AUDIO_API int  __cdecl audio_consume_device_lost(void);

#ifdef __cplusplus
}
#endif

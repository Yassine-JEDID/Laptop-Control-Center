#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#define AUDIO_ROUTER_EXPORTS

#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <endpointvolume.h>
#include <functiondiscoverykeys_devpkey.h>
#include <avrt.h>
#include <propidl.h>
#include <wchar.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#include "audio_router.h"

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "avrt.lib")

#ifndef AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
#define AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM 0x80000000
#endif
#ifndef AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY
#define AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY 0x08000000
#endif

static const CLSID CLSID_MMDeviceEnumerator_Local = {
    0xbcde0395, 0xe52f, 0x467c, {0x8e, 0x3d, 0xc4, 0x57, 0x92, 0x91, 0x69, 0x2e}
};
static const IID IID_IMMDeviceEnumerator_Local = {
    0xa95664d2, 0x9614, 0x4f35, {0xa7, 0x46, 0xde, 0x8d, 0xb6, 0x36, 0x17, 0xe6}
};
static const IID IID_IAudioClient_Local = {
    0x1cb9ad4c, 0xdbfa, 0x4c32, {0xb1, 0x78, 0xc2, 0xf5, 0x68, 0xa7, 0x03, 0xb2}
};
static const IID IID_IAudioCaptureClient_Local = {
    0xc8adbd64, 0xe71e, 0x48a0, {0xa4, 0xde, 0x18, 0x5c, 0x39, 0x5c, 0xd3, 0x17}
};
static const IID IID_IAudioRenderClient_Local = {
    0xf294acfc, 0x3146, 0x4483, {0xa7, 0xbf, 0xad, 0xdc, 0xa7, 0xc2, 0x60, 0xe2}
};
static const IID IID_IAudioEndpointVolume_Local = {
    0x5cdf2c82, 0x841e, 0x4546, {0x97, 0x22, 0x0c, 0xf7, 0x40, 0x78, 0x22, 0x9a}
};

#define MAX_TARGETS 8
#define MAX_DELAY_MS 500
#define RING_SECONDS 2

typedef struct TargetStream {
    wchar_t id[128];
    volatile float volume;
    volatile int delay_ms;
    IAudioClient* client;
    IAudioRenderClient* render;
    UINT32 buffer_frames;
    float* ring;
    UINT32 ring_frames;
    UINT32 write_pos;
    UINT32 read_pos;
    UINT32 prefill_target;
    int started;
} TargetStream;

static CRITICAL_SECTION g_lock;
static volatile LONG g_initialized = 0;
static volatile LONG g_running = 0;
static volatile LONG g_device_lost = 0;
static HANDLE g_stop_event = NULL;
static HANDLE g_worker_thread = NULL;

static TargetStream g_targets[MAX_TARGETS];
static int g_target_count = 0;
static wchar_t g_pending_ids[MAX_TARGETS][128];
static float g_pending_vols[MAX_TARGETS];
static int g_pending_delays[MAX_TARGETS];
static int g_pending_count = 0;

static float clampf(float v, float lo, float hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

static int clampi(int v, int lo, int hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

static void convert_to_stereo_float(const BYTE* src, UINT32 frames, const WAVEFORMATEX* fmt, float* dst)
{
    WORD ch = fmt->nChannels;
    WORD bits = fmt->wBitsPerSample;
    int is_float = (fmt->wFormatTag == WAVE_FORMAT_IEEE_FLOAT);
    if (fmt->wFormatTag == WAVE_FORMAT_EXTENSIBLE && fmt->cbSize >= 22)
    {
        const WAVEFORMATEXTENSIBLE* ex = (const WAVEFORMATEXTENSIBLE*)fmt;
        static const GUID KSDATAFORMAT_SUBTYPE_IEEE_FLOAT_Local = {
            0x00000003, 0x0000, 0x0010, {0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71}
        };
        if (IsEqualGUID(&ex->SubFormat, &KSDATAFORMAT_SUBTYPE_IEEE_FLOAT_Local))
            is_float = 1;
    }

    for (UINT32 i = 0; i < frames; i++)
    {
        float l = 0.0f, r = 0.0f;
        const BYTE* frame = src + (size_t)i * fmt->nBlockAlign;
        if (is_float && bits == 32)
        {
            const float* f = (const float*)frame;
            l = ch >= 1 ? f[0] : 0.0f;
            r = ch >= 2 ? f[1] : l;
        }
        else if (bits == 16)
        {
            const int16_t* s = (const int16_t*)frame;
            l = ch >= 1 ? (float)s[0] / 32768.0f : 0.0f;
            r = ch >= 2 ? (float)s[1] / 32768.0f : l;
        }
        else if (bits == 32)
        {
            const int32_t* s = (const int32_t*)frame;
            l = ch >= 1 ? (float)((double)s[0] / 2147483648.0) : 0.0f;
            r = ch >= 2 ? (float)((double)s[1] / 2147483648.0) : l;
        }
        dst[i * 2] = l;
        dst[i * 2 + 1] = r;
    }
}

static void cleanup_targets(void)
{
    for (int i = 0; i < g_target_count; i++)
    {
        TargetStream* t = &g_targets[i];
        if (t->client)
        {
            if (t->started) IAudioClient_Stop(t->client);
            if (t->render) IAudioRenderClient_Release(t->render);
            IAudioClient_Release(t->client);
        }
        if (t->ring) free(t->ring);
        memset(t, 0, sizeof(*t));
    }
    g_target_count = 0;
}

static DWORD WINAPI audio_worker_proc(LPVOID param)
{
    (void)param;
    HRESULT hrCom = CoInitializeEx(NULL, COINIT_MULTITHREADED);

    DWORD task_idx = 0;
    HANDLE avrt = AvSetMmThreadCharacteristicsW(L"Pro Audio", &task_idx);

    IMMDeviceEnumerator* enumerator = NULL;
    IMMDevice* src_dev = NULL;
    IAudioClient* cap_client = NULL;
    IAudioCaptureClient* cap_service = NULL;
    WAVEFORMATEX* mix_fmt = NULL;
    float* scratch = NULL;
    UINT32 scratch_frames = 0;

    HRESULT hr = CoCreateInstance(&CLSID_MMDeviceEnumerator_Local, NULL, CLSCTX_ALL,
                                  &IID_IMMDeviceEnumerator_Local, (void**)&enumerator);
    if (FAILED(hr) || !enumerator) goto exit_worker;

    hr = IMMDeviceEnumerator_GetDefaultAudioEndpoint(enumerator, eRender, eMultimedia, &src_dev);
    if (FAILED(hr) || !src_dev) goto exit_worker;

    LPWSTR src_id_raw = NULL;
    wchar_t src_id[128] = {0};
    if (SUCCEEDED(IMMDevice_GetId(src_dev, &src_id_raw)) && src_id_raw)
    {
        wcsncpy_s(src_id, _countof(src_id), src_id_raw, _TRUNCATE);
        CoTaskMemFree(src_id_raw);
    }

    hr = IMMDevice_Activate(src_dev, &IID_IAudioClient_Local, CLSCTX_ALL, NULL, (void**)&cap_client);
    if (FAILED(hr) || !cap_client) goto exit_worker;

    hr = IAudioClient_GetMixFormat(cap_client, &mix_fmt);
    if (FAILED(hr) || !mix_fmt) goto exit_worker;

    REFERENCE_TIME hns_buf = 400000; /* 40 ms */
    hr = IAudioClient_Initialize(cap_client, AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_LOOPBACK,
                                 hns_buf, 0, mix_fmt, NULL);
    if (FAILED(hr)) goto exit_worker;

    hr = IAudioClient_GetService(cap_client, &IID_IAudioCaptureClient_Local, (void**)&cap_service);
    if (FAILED(hr) || !cap_service) goto exit_worker;

    UINT32 sample_rate = mix_fmt->nSamplesPerSec;
    WAVEFORMATEX target_fmt;
    memset(&target_fmt, 0, sizeof(target_fmt));
    target_fmt.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
    target_fmt.nChannels = 2;
    target_fmt.nSamplesPerSec = sample_rate;
    target_fmt.wBitsPerSample = 32;
    target_fmt.nBlockAlign = (target_fmt.nChannels * target_fmt.wBitsPerSample) / 8;
    target_fmt.nAvgBytesPerSec = target_fmt.nSamplesPerSec * target_fmt.nBlockAlign;

    EnterCriticalSection(&g_lock);
    g_target_count = 0;
    for (int i = 0; i < g_pending_count && g_target_count < MAX_TARGETS; i++)
    {
        /* Skip re-rendering to the loopback source device to avoid echo/double audio. */
        if (_wcsicmp(g_pending_ids[i], src_id) == 0)
            continue;

        IMMDevice* dst_dev = NULL;
        if (FAILED(IMMDeviceEnumerator_GetDevice(enumerator, g_pending_ids[i], &dst_dev)) || !dst_dev)
            continue;

        IAudioClient* rclient = NULL;
        if (FAILED(IMMDevice_Activate(dst_dev, &IID_IAudioClient_Local, CLSCTX_ALL, NULL, (void**)&rclient)) || !rclient)
        {
            IMMDevice_Release(dst_dev);
            continue;
        }
        IMMDevice_Release(dst_dev);

        DWORD flags = AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
        hr = IAudioClient_Initialize(rclient, AUDCLNT_SHAREMODE_SHARED, flags, 600000, 0, &target_fmt, NULL);
        if (FAILED(hr))
        {
            IAudioClient_Release(rclient);
            continue;
        }

        IAudioRenderClient* rservice = NULL;
        UINT32 bframes = 0;
        if (FAILED(IAudioClient_GetService(rclient, &IID_IAudioRenderClient_Local, (void**)&rservice)) ||
            FAILED(IAudioClient_GetBufferSize(rclient, &bframes)))
        {
            if (rservice) IAudioRenderClient_Release(rservice);
            IAudioClient_Release(rclient);
            continue;
        }

        TargetStream* t = &g_targets[g_target_count++];
        memset(t, 0, sizeof(*t));
        wcsncpy_s(t->id, _countof(t->id), g_pending_ids[i], _TRUNCATE);
        t->volume = clampf(g_pending_vols[i], 0.0f, 1.0f);
        t->delay_ms = clampi(g_pending_delays[i], 0, MAX_DELAY_MS);
        t->client = rclient;
        t->render = rservice;
        t->buffer_frames = bframes;
        t->ring_frames = sample_rate * RING_SECONDS;
        t->ring = (float*)calloc((size_t)t->ring_frames * 2, sizeof(float));
        t->prefill_target = (UINT32)(((double)t->delay_ms / 1000.0) * sample_rate);
    }
    LeaveCriticalSection(&g_lock);

    if (g_target_count == 0)
        goto exit_worker;

    hr = IAudioClient_Start(cap_client);
    if (FAILED(hr)) goto exit_worker;

    scratch_frames = sample_rate / 10; /* 100 ms scratch */
    scratch = (float*)malloc((size_t)scratch_frames * 2 * sizeof(float));
    if (!scratch) goto exit_worker;

    UINT32 default_check_ticks = 0;
    while (WaitForSingleObject(g_stop_event, 5) == WAIT_TIMEOUT && InterlockedCompareExchange(&g_running, 1, 1) == 1)
    {
        if (++default_check_ticks >= 200)
        {
            default_check_ticks = 0;
            IMMDevice* cur_def = NULL;
            if (SUCCEEDED(IMMDeviceEnumerator_GetDefaultAudioEndpoint(enumerator, eRender, eMultimedia, &cur_def)) && cur_def)
            {
                LPWSTR cur_id = NULL;
                if (SUCCEEDED(IMMDevice_GetId(cur_def, &cur_id)) && cur_id)
                {
                    if (src_id[0] && _wcsicmp(cur_id, src_id) != 0)
                    {
                        CoTaskMemFree(cur_id);
                        IMMDevice_Release(cur_def);
                        InterlockedExchange(&g_device_lost, 1);
                        InterlockedExchange(&g_running, 0);
                        break;
                    }
                    CoTaskMemFree(cur_id);
                }
                IMMDevice_Release(cur_def);
            }
        }
        UINT32 packet_frames = 0;
        while (SUCCEEDED(IAudioCaptureClient_GetNextPacketSize(cap_service, &packet_frames)) && packet_frames > 0)
        {
            BYTE* data = NULL;
            UINT32 num_frames = 0;
            DWORD flags = 0;
            hr = IAudioCaptureClient_GetBuffer(cap_service, &data, &num_frames, &flags, NULL, NULL);
            if (FAILED(hr))
            {
                if (hr == AUDCLNT_E_DEVICE_INVALIDATED || hr == AUDCLNT_E_SERVICE_NOT_RUNNING)
                {
                    InterlockedExchange(&g_device_lost, 1);
                    InterlockedExchange(&g_running, 0);
                }
                break;
            }

            if (num_frames > scratch_frames)
            {
                float* resized = (float*)realloc(scratch, (size_t)num_frames * 2 * sizeof(float));
                if (resized)
                {
                    scratch = resized;
                    scratch_frames = num_frames;
                }
                else
                {
                    num_frames = scratch_frames;
                }
            }

            if (flags & AUDCLNT_BUFFERFLAGS_SILENT)
                memset(scratch, 0, (size_t)num_frames * 2 * sizeof(float));
            else if (data)
                convert_to_stereo_float(data, num_frames, mix_fmt, scratch);

            IAudioCaptureClient_ReleaseBuffer(cap_service, num_frames);

            EnterCriticalSection(&g_lock);
            for (int i = 0; i < g_target_count; i++)
            {
                TargetStream* t = &g_targets[i];
                if (!t->ring) continue;

                UINT32 buffered = (t->write_pos >= t->read_pos)
                    ? (t->write_pos - t->read_pos)
                    : (t->ring_frames - t->read_pos + t->write_pos);
                if (buffered + num_frames >= t->ring_frames)
                {
                    /* Drop oldest samples if buffer overflows */
                    t->read_pos = (t->write_pos + num_frames + 1) % t->ring_frames;
                }

                for (UINT32 f = 0; f < num_frames; f++)
                {
                    UINT32 idx = ((t->write_pos + f) % t->ring_frames) * 2;
                    t->ring[idx] = scratch[f * 2];
                    t->ring[idx + 1] = scratch[f * 2 + 1];
                }
                t->write_pos = (t->write_pos + num_frames) % t->ring_frames;
            }
            LeaveCriticalSection(&g_lock);
        }

        EnterCriticalSection(&g_lock);
        for (int i = 0; i < g_target_count; i++)
        {
            TargetStream* t = &g_targets[i];
            if (!t->ring || !t->client || !t->render) continue;

            UINT32 buffered = (t->write_pos >= t->read_pos)
                ? (t->write_pos - t->read_pos)
                : (t->ring_frames - t->read_pos + t->write_pos);

            UINT32 desired_delay = (UINT32)(((double)t->delay_ms / 1000.0) * sample_rate);
            if (!t->started)
            {
                if (buffered < desired_delay)
                    continue;
                IAudioClient_Start(t->client);
                t->started = 1;
            }

            /* Gently trim excessive drift if delay was lowered */
            UINT32 max_allow = desired_delay + sample_rate / 15; /* +66 ms tolerance */
            if (buffered > max_allow)
            {
                UINT32 skip = buffered - desired_delay;
                t->read_pos = (t->read_pos + skip) % t->ring_frames;
                buffered = desired_delay;
            }

            UINT32 padding = 0;
            hr = IAudioClient_GetCurrentPadding(t->client, &padding);
            if (FAILED(hr))
            {
                InterlockedExchange(&g_device_lost, 1);
                InterlockedExchange(&g_running, 0);
                break;
            }
            UINT32 avail = t->buffer_frames > padding ? (t->buffer_frames - padding) : 0;
            UINT32 to_write = buffered < avail ? buffered : avail;
            if (to_write == 0) continue;

            BYTE* out_buf = NULL;
            hr = IAudioRenderClient_GetBuffer(t->render, to_write, &out_buf);
            if (SUCCEEDED(hr) && out_buf)
            {
                float* out_f = (float*)out_buf;
                float vol = t->volume;
                for (UINT32 f = 0; f < to_write; f++)
                {
                    UINT32 idx = ((t->read_pos + f) % t->ring_frames) * 2;
                    out_f[f * 2] = t->ring[idx] * vol;
                    out_f[f * 2 + 1] = t->ring[idx + 1] * vol;
                }
                t->read_pos = (t->read_pos + to_write) % t->ring_frames;
                IAudioRenderClient_ReleaseBuffer(t->render, to_write, 0);
            }
            else if (FAILED(hr))
            {
                InterlockedExchange(&g_device_lost, 1);
                InterlockedExchange(&g_running, 0);
                break;
            }
        }
        LeaveCriticalSection(&g_lock);
    }

    IAudioClient_Stop(cap_client);

exit_worker:
    EnterCriticalSection(&g_lock);
    cleanup_targets();
    LeaveCriticalSection(&g_lock);

    if (scratch) free(scratch);
    if (mix_fmt) CoTaskMemFree(mix_fmt);
    if (cap_service) IAudioCaptureClient_Release(cap_service);
    if (cap_client) IAudioClient_Release(cap_client);
    if (src_dev) IMMDevice_Release(src_dev);
    if (enumerator) IMMDeviceEnumerator_Release(enumerator);
    if (avrt) AvRevertMmThreadCharacteristics(avrt);
    if (SUCCEEDED(hrCom)) CoUninitialize();
    InterlockedExchange(&g_running, 0);
    return 0;
}

AUDIO_API int __cdecl audio_init(void)
{
    if (InterlockedCompareExchange(&g_initialized, 1, 0) == 0)
    {
        InitializeCriticalSection(&g_lock);
        g_stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    }
    return 1;
}

AUDIO_API void __cdecl audio_shutdown(void)
{
    audio_stop_routing();
    if (InterlockedCompareExchange(&g_initialized, 0, 1) == 1)
    {
        if (g_stop_event)
        {
            CloseHandle(g_stop_event);
            g_stop_event = NULL;
        }
        DeleteCriticalSection(&g_lock);
    }
}

AUDIO_API int __cdecl audio_list_outputs(AudioDeviceInfo* out_devices, int max_devices)
{
    if (!out_devices || max_devices <= 0) return 0;

    HRESULT hrCom = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    IMMDeviceEnumerator* enumerator = NULL;
    IMMDeviceCollection* coll = NULL;
    IMMDevice* def_dev = NULL;
    wchar_t def_id[128] = {0};
    int count = 0;

    if (FAILED(CoCreateInstance(&CLSID_MMDeviceEnumerator_Local, NULL, CLSCTX_ALL,
                                &IID_IMMDeviceEnumerator_Local, (void**)&enumerator)) || !enumerator)
        goto done;

    if (SUCCEEDED(IMMDeviceEnumerator_GetDefaultAudioEndpoint(enumerator, eRender, eMultimedia, &def_dev)) && def_dev)
    {
        LPWSTR raw_id = NULL;
        if (SUCCEEDED(IMMDevice_GetId(def_dev, &raw_id)) && raw_id)
        {
            wcsncpy_s(def_id, _countof(def_id), raw_id, _TRUNCATE);
            CoTaskMemFree(raw_id);
        }
        IMMDevice_Release(def_dev);
    }

    if (FAILED(IMMDeviceEnumerator_EnumAudioEndpoints(enumerator, eRender, DEVICE_STATE_ACTIVE, &coll)) || !coll)
        goto done;

    UINT total = 0;
    IMMDeviceCollection_GetCount(coll, &total);
    for (UINT i = 0; i < total && count < max_devices; i++)
    {
        IMMDevice* dev = NULL;
        if (FAILED(IMMDeviceCollection_Item(coll, i, &dev)) || !dev) continue;

        AudioDeviceInfo info;
        memset(&info, 0, sizeof(info));
        info.volume = 1.0f;

        LPWSTR raw_id = NULL;
        if (SUCCEEDED(IMMDevice_GetId(dev, &raw_id)) && raw_id)
        {
            wcsncpy_s(info.id, _countof(info.id), raw_id, _TRUNCATE);
            info.is_default = (_wcsicmp(info.id, def_id) == 0) ? 1 : 0;
            CoTaskMemFree(raw_id);
        }

        IPropertyStore* props = NULL;
        if (SUCCEEDED(IMMDevice_OpenPropertyStore(dev, STGM_READ, &props)) && props)
        {
            PROPVARIANT var;
            PropVariantInit(&var);
            if (SUCCEEDED(IPropertyStore_GetValue(props, &PKEY_Device_FriendlyName, &var)) && var.vt == VT_LPWSTR && var.pwszVal)
                wcsncpy_s(info.name, _countof(info.name), var.pwszVal, _TRUNCATE);
            PropVariantClear(&var);
            IPropertyStore_Release(props);
        }
        if (info.name[0] == L'\0')
            wcsncpy_s(info.name, _countof(info.name), L"Audio Output", _TRUNCATE);

        IAudioEndpointVolume* ep_vol = NULL;
        if (SUCCEEDED(IMMDevice_Activate(dev, &IID_IAudioEndpointVolume_Local, CLSCTX_ALL, NULL, (void**)&ep_vol)) && ep_vol)
        {
            float lvl = 1.0f;
            if (SUCCEEDED(IAudioEndpointVolume_GetMasterVolumeLevelScalar(ep_vol, &lvl)))
                info.volume = clampf(lvl, 0.0f, 1.0f);
            IAudioEndpointVolume_Release(ep_vol);
        }

        IMMDevice_Release(dev);
        out_devices[count++] = info;
    }

done:
    if (coll) IMMDeviceCollection_Release(coll);
    if (enumerator) IMMDeviceEnumerator_Release(enumerator);
    if (SUCCEEDED(hrCom)) CoUninitialize();
    return count;
}

AUDIO_API int __cdecl audio_set_device_volume(const wchar_t* device_id, float volume)
{
    if (!device_id || !device_id[0]) return 0;
    float vol = clampf(volume, 0.0f, 1.0f);

    HRESULT hrCom = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    IMMDeviceEnumerator* enumerator = NULL;
    IMMDevice* dev = NULL;
    IAudioEndpointVolume* ep_vol = NULL;
    int ok = 0;

    if (SUCCEEDED(CoCreateInstance(&CLSID_MMDeviceEnumerator_Local, NULL, CLSCTX_ALL,
                                   &IID_IMMDeviceEnumerator_Local, (void**)&enumerator)) && enumerator)
    {
        if (SUCCEEDED(IMMDeviceEnumerator_GetDevice(enumerator, device_id, &dev)) && dev)
        {
            if (SUCCEEDED(IMMDevice_Activate(dev, &IID_IAudioEndpointVolume_Local, CLSCTX_ALL, NULL, (void**)&ep_vol)) && ep_vol)
            {
                if (SUCCEEDED(IAudioEndpointVolume_SetMasterVolumeLevelScalar(ep_vol, vol, NULL)))
                    ok = 1;
                IAudioEndpointVolume_Release(ep_vol);
            }
            IMMDevice_Release(dev);
        }
        IMMDeviceEnumerator_Release(enumerator);
    }

    if (SUCCEEDED(hrCom)) CoUninitialize();
    return ok;
}

AUDIO_API int __cdecl audio_set_default_device(const wchar_t* device_id)
{
    if (!device_id || !device_id[0]) return 0;

    static const CLSID CLSID_PolicyConfigClient_Local = {
        0x870af99c, 0x171d, 0x4f9e, {0xaf, 0x0d, 0xe6, 0x3d, 0xf4, 0x0c, 0x2b, 0xc9}
    };
    static const IID IID_IPolicyConfig_Local = {
        0xf8679f50, 0x850a, 0x41cf, {0x9c, 0x72, 0x43, 0x0f, 0x29, 0x02, 0x90, 0xc8}
    };

    typedef struct IPolicyConfigVtbl {
        HRESULT(STDMETHODCALLTYPE* QueryInterface)(void*, REFIID, void**);
        ULONG(STDMETHODCALLTYPE* AddRef)(void*);
        ULONG(STDMETHODCALLTYPE* Release)(void*);
        void* reserved[10];
        HRESULT(STDMETHODCALLTYPE* SetDefaultEndpoint)(void*, LPCWSTR wszDeviceId, ERole role);
    } IPolicyConfigVtbl;

    typedef struct IPolicyConfig {
        IPolicyConfigVtbl* lpVtbl;
    } IPolicyConfig;

    HRESULT hrCom = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    IPolicyConfig* policy = NULL;
    int ok = 0;

    if (SUCCEEDED(CoCreateInstance(&CLSID_PolicyConfigClient_Local, NULL, CLSCTX_ALL,
                                   &IID_IPolicyConfig_Local, (void**)&policy)) && policy)
    {
        HRESULT hr1 = policy->lpVtbl->SetDefaultEndpoint(policy, device_id, eConsole);
        HRESULT hr2 = policy->lpVtbl->SetDefaultEndpoint(policy, device_id, eMultimedia);
        HRESULT hr3 = policy->lpVtbl->SetDefaultEndpoint(policy, device_id, eCommunications);
        if (SUCCEEDED(hr1) || SUCCEEDED(hr2) || SUCCEEDED(hr3))
            ok = 1;
        policy->lpVtbl->Release(policy);
    }

    if (SUCCEEDED(hrCom)) CoUninitialize();
    return ok;
}

AUDIO_API int __cdecl audio_start_routing(const wchar_t** target_ids, const float* volumes, const int* delays_ms, int count)
{
    if (!g_initialized) audio_init();
    audio_stop_routing();

    if (!target_ids || count <= 0) return 0;

    EnterCriticalSection(&g_lock);
    g_pending_count = count > MAX_TARGETS ? MAX_TARGETS : count;
    for (int i = 0; i < g_pending_count; i++)
    {
        wcsncpy_s(g_pending_ids[i], _countof(g_pending_ids[i]), target_ids[i] ? target_ids[i] : L"", _TRUNCATE);
        g_pending_vols[i] = volumes ? clampf(volumes[i], 0.0f, 1.0f) : 1.0f;
        g_pending_delays[i] = delays_ms ? clampi(delays_ms[i], 0, MAX_DELAY_MS) : 0;
    }
    LeaveCriticalSection(&g_lock);

    ResetEvent(g_stop_event);
    InterlockedExchange(&g_device_lost, 0);
    InterlockedExchange(&g_running, 1);
    g_worker_thread = CreateThread(NULL, 0, audio_worker_proc, NULL, 0, NULL);
    if (!g_worker_thread)
    {
        InterlockedExchange(&g_running, 0);
        return 0;
    }
    return 1;
}

AUDIO_API void __cdecl audio_stop_routing(void)
{
    if (!g_initialized) return;
    InterlockedExchange(&g_running, 0);
    if (g_stop_event) SetEvent(g_stop_event);
    if (g_worker_thread)
    {
        WaitForSingleObject(g_worker_thread, 2000);
        CloseHandle(g_worker_thread);
        g_worker_thread = NULL;
    }
}

AUDIO_API int __cdecl audio_update_target(const wchar_t* device_id, float volume, int delay_ms)
{
    if (!g_initialized || !device_id) return 0;
    int updated = 0;
    EnterCriticalSection(&g_lock);
    for (int i = 0; i < g_target_count; i++)
    {
        if (_wcsicmp(g_targets[i].id, device_id) == 0)
        {
            g_targets[i].volume = clampf(volume, 0.0f, 1.0f);
            g_targets[i].delay_ms = clampi(delay_ms, 0, MAX_DELAY_MS);
            updated = 1;
        }
    }
    LeaveCriticalSection(&g_lock);
    return updated;
}

AUDIO_API int __cdecl audio_is_routing(void)
{
    return InterlockedCompareExchange(&g_running, 1, 1) == 1 ? 1 : 0;
}

AUDIO_API int __cdecl audio_consume_device_lost(void)
{
    return InterlockedExchange(&g_device_lost, 0) != 0 ? 1 : 0;
}

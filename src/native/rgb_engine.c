#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#define RGB_ENGINE_EXPORTS
#include "rgb_engine.h"

#include <windows.h>
#include <objbase.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <mmsystem.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "winmm.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "dxguid.lib")

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

#define CAPTURE_GRID_SIZE 16
#define HUE_BUCKETS 24
#define CAPTURE_INTERVAL_SYNC_SEC 0.050
#define CAPTURE_INTERVAL_SWEEP_SEC 0.030
#define CAPTURE_INTERVAL_BACKGROUND_SEC 0.100
#define CAPTURE_FAIL_WHITE_DELAY_SEC 0.50
#define SWEEP_PERIOD_SEC 4.0
#define TICK_INTERVAL_MS 20

typedef int (__stdcall *SetDchuDataFn)(int command, uint8_t* buffer, int length);
typedef int (__stdcall *WriteAppSettingsFn)(int page, int offset, int length, uint8_t* buffer);

typedef enum {
    EFFECT_STATIC = 0,
    EFFECT_BREATHING,
    EFFECT_WAVE_RGB,
    EFFECT_FIRE,
    EFFECT_OCEAN,
    EFFECT_RANDOM_FLASH,
    EFFECT_SCREEN_SYNC,
    EFFECT_SCREEN_SWEEP
} EffectKind;

typedef struct {
    uint8_t r;
    uint8_t g;
    uint8_t b;
} RgbColor;

static const RgbColor RANDOM_PALETTE[24] = {
    {255,   0,   0}, {255,  64,   0}, {255, 128,   0}, {255, 191,   0},
    {255, 255,   0}, {191, 255,   0}, {128, 255,   0}, { 64, 255,   0},
    {  0, 255,   0}, {  0, 255,  64}, {  0, 255, 128}, {  0, 255, 191},
    {  0, 255, 255}, {  0, 191, 255}, {  0, 128, 255}, {  0,  64, 255},
    {  0,   0, 255}, { 64,   0, 255}, {128,   0, 255}, {191,   0, 255},
    {255,   0, 255}, {255,   0, 191}, {255,   0, 128}, {255,   0,  64}
};

static CRITICAL_SECTION g_lock;
static CRITICAL_SECTION g_dchu_lock;
static int g_lock_ready = 0;

static HMODULE g_dchu_mod = NULL;
static SetDchuDataFn g_set_dchu_data = NULL;
static WriteAppSettingsFn g_write_app_settings = NULL;

static HANDLE g_thread = NULL;
static HANDLE g_stop_event = NULL;
static HANDLE g_wake_event = NULL;
static volatile LONG g_running = 0;

/* Shared control state */
static EffectKind g_effect = EFFECT_STATIC;
static uint8_t g_base_r = 255, g_base_g = 60, g_base_b = 180;
static double g_speed = 2.0;
static int g_enabled = 1;
static int g_background_mode = 0;
static int g_needs_mode_init = 1;
static int g_effect_reset = 1;

/* Live output state for UI */
static uint8_t g_live_r = 255, g_live_g = 60, g_live_b = 180;
static double g_live_level = 1.0;

/* Screen capture GDI resources (worker thread only) */
static HDC g_cap_dc = NULL;
static HBITMAP g_cap_bmp = NULL;
static HGDIOBJ g_cap_old_bmp = NULL;
static void* g_cap_bits = NULL;

/* DXGI Desktop Duplication resources (worker thread only) */
static ID3D11Device* g_d3d_device = NULL;
static ID3D11DeviceContext* g_d3d_ctx = NULL;
static IDXGIOutputDuplication* g_dxgi_dup = NULL;
static ID3D11Texture2D* g_dxgi_staging = NULL;
static UINT g_dxgi_width = 0;
static UINT g_dxgi_height = 0;
static int g_dxgi_has_frame = 0;
static int g_dxgi_timeout_count = 0;

/* Animation & filter state (worker thread only) */
static double g_phase = 0.0;
static int g_random_idx = 0;
static double g_last_capture_sec = -1.0;
static double g_capture_fail_since_sec = -1.0;
static int g_has_screen_target = 0;
static RgbColor g_screen_target = {255, 255, 255};
static int g_has_screen_out = 0;
static RgbColor g_last_screen_out = {255, 255, 255};
static double g_lin_r = 1.0, g_lin_g = 1.0, g_lin_b = 1.0;
static uint8_t g_last_sent_r = 0, g_last_sent_g = 0, g_last_sent_b = 0;
static int g_has_sent_rgb = 0;

static double qpc_seconds(LARGE_INTEGER freq) {
    LARGE_INTEGER now;
    QueryPerformanceCounter(&now);
    return (double)now.QuadPart / (double)freq.QuadPart;
}

static uint8_t clamp_u8(double v) {
    if (v <= 0.0) return 0;
    if (v >= 255.0) return 255;
    return (uint8_t)llround(v);
}

static double clamp_d(double v, double lo, double hi) {
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

static void hw_send_rgb(uint8_t r, uint8_t g, uint8_t b, int persist) {
    if (!g_set_dchu_data) return;
    EnterCriticalSection(&g_dchu_lock);
    uint8_t buf[4] = {g, r, b, 240};
    g_set_dchu_data(103, buf, 4);
    if (persist && g_write_app_settings) {
        uint8_t rgb[3] = {r, g, b};
        uint8_t mode = 8;
        g_write_app_settings(2, 81, 3, rgb);
        g_write_app_settings(2, 32, 1, &mode);
    }
    LeaveCriticalSection(&g_dchu_lock);
}

static void push_rgb(uint8_t r, uint8_t g, uint8_t b, int force_persist) {
    EnterCriticalSection(&g_lock);
    g_live_r = r;
    g_live_g = g;
    g_live_b = b;
    int persist = force_persist || g_needs_mode_init;
    g_needs_mode_init = 0;
    LeaveCriticalSection(&g_lock);

    if (!force_persist && g_has_sent_rgb && g_last_sent_r == r && g_last_sent_g == g && g_last_sent_b == b)
        return;

    g_last_sent_r = r;
    g_last_sent_g = g;
    g_last_sent_b = b;
    g_has_sent_rgb = 1;
    hw_send_rgb(r, g, b, persist);
}

static void dispose_dxgi_capture(void) {
    if (g_dxgi_staging) {
        ID3D11Texture2D_Release(g_dxgi_staging);
        g_dxgi_staging = NULL;
    }
    if (g_dxgi_dup) {
        IDXGIOutputDuplication_Release(g_dxgi_dup);
        g_dxgi_dup = NULL;
    }
    if (g_d3d_ctx) {
        ID3D11DeviceContext_Release(g_d3d_ctx);
        g_d3d_ctx = NULL;
    }
    if (g_d3d_device) {
        ID3D11Device_Release(g_d3d_device);
        g_d3d_device = NULL;
    }
    g_dxgi_width = 0;
    g_dxgi_height = 0;
    g_dxgi_has_frame = 0;
    g_dxgi_timeout_count = 0;
}

static void dispose_capture_surface(void) {
    dispose_dxgi_capture();
    if (g_cap_dc && g_cap_old_bmp) {
        SelectObject(g_cap_dc, g_cap_old_bmp);
        g_cap_old_bmp = NULL;
    }
    if (g_cap_bmp) {
        DeleteObject(g_cap_bmp);
        g_cap_bmp = NULL;
    }
    if (g_cap_dc) {
        DeleteDC(g_cap_dc);
        g_cap_dc = NULL;
    }
    g_cap_bits = NULL;
}

static int ensure_capture_surface(HDC screen_dc) {
    if (g_cap_dc && g_cap_bmp && g_cap_bits) return 1;
    dispose_capture_surface();

    g_cap_dc = CreateCompatibleDC(screen_dc);
    if (!g_cap_dc) return 0;

    BITMAPINFO bmi;
    ZeroMemory(&bmi, sizeof(bmi));
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = CAPTURE_GRID_SIZE;
    bmi.bmiHeader.biHeight = -CAPTURE_GRID_SIZE; /* top-down */
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;

    g_cap_bmp = CreateDIBSection(screen_dc, &bmi, DIB_RGB_COLORS, &g_cap_bits, NULL, 0);
    if (!g_cap_bmp || !g_cap_bits) {
        dispose_capture_surface();
        return 0;
    }

    g_cap_old_bmp = SelectObject(g_cap_dc, g_cap_bmp);
    SetStretchBltMode(g_cap_dc, COLORONCOLOR);
    return 1;
}

static int ensure_dxgi_capture(void) {
    if (g_d3d_device && g_d3d_ctx && g_dxgi_dup)
        return 1;
    dispose_dxgi_capture();

    D3D_FEATURE_LEVEL feature_level = D3D_FEATURE_LEVEL_11_0;
    HRESULT hr = D3D11CreateDevice(
        NULL, D3D_DRIVER_TYPE_HARDWARE, NULL, 0,
        NULL, 0, D3D11_SDK_VERSION,
        &g_d3d_device, &feature_level, &g_d3d_ctx);
    if (FAILED(hr) || !g_d3d_device || !g_d3d_ctx) {
        dispose_dxgi_capture();
        return 0;
    }

    IDXGIDevice* dxgi_device = NULL;
    hr = ID3D11Device_QueryInterface(g_d3d_device, &IID_IDXGIDevice, (void**)&dxgi_device);
    if (FAILED(hr) || !dxgi_device) {
        dispose_dxgi_capture();
        return 0;
    }

    IDXGIAdapter* adapter = NULL;
    hr = IDXGIDevice_GetParent(dxgi_device, &IID_IDXGIAdapter, (void**)&adapter);
    IDXGIDevice_Release(dxgi_device);
    if (FAILED(hr) || !adapter) {
        dispose_dxgi_capture();
        return 0;
    }

    IDXGIOutput* output = NULL;
    hr = IDXGIAdapter_EnumOutputs(adapter, 0, &output);
    IDXGIAdapter_Release(adapter);
    if (FAILED(hr) || !output) {
        dispose_dxgi_capture();
        return 0;
    }

    IDXGIOutput1* output1 = NULL;
    hr = IDXGIOutput_QueryInterface(output, &IID_IDXGIOutput1, (void**)&output1);
    IDXGIOutput_Release(output);
    if (FAILED(hr) || !output1) {
        dispose_dxgi_capture();
        return 0;
    }

    hr = IDXGIOutput1_DuplicateOutput(output1, (IUnknown*)g_d3d_device, &g_dxgi_dup);
    IDXGIOutput1_Release(output1);
    if (FAILED(hr) || !g_dxgi_dup) {
        dispose_dxgi_capture();
        return 0;
    }

    return 1;
}

static int ensure_dxgi_staging(ID3D11Texture2D* src) {
    D3D11_TEXTURE2D_DESC desc;
    ID3D11Texture2D_GetDesc(src, &desc);
    if (g_dxgi_staging && g_dxgi_width == desc.Width && g_dxgi_height == desc.Height)
        return 1;

    if (g_dxgi_staging) {
        ID3D11Texture2D_Release(g_dxgi_staging);
        g_dxgi_staging = NULL;
    }

    desc.Usage = D3D11_USAGE_STAGING;
    desc.BindFlags = 0;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    desc.MiscFlags = 0;
    desc.MipLevels = 1;
    desc.ArraySize = 1;
    desc.SampleDesc.Count = 1;
    desc.SampleDesc.Quality = 0;

    if (FAILED(ID3D11Device_CreateTexture2D(g_d3d_device, &desc, NULL, &g_dxgi_staging)) || !g_dxgi_staging) {
        g_dxgi_width = 0;
        g_dxgi_height = 0;
        return 0;
    }

    g_dxgi_width = desc.Width;
    g_dxgi_height = desc.Height;
    return 1;
}

typedef struct {
    int weight;
    int sum_r;
    int sum_g;
    int sum_b;
} HueBucket;

static void compute_capture_aperture(
    int width,
    int height,
    int sweep,
    double phase,
    int* out_left,
    int* out_top,
    int* out_w,
    int* out_h)
{
    int aperture_w = sweep ? (width / 8 > 32 ? width / 8 : 32) : (width / 2);
    int aperture_h = sweep ? ((int)(height * 0.8) > 64 ? (int)(height * 0.8) : 64) : (height / 2);
    int travel = width > aperture_w ? (width - aperture_w) : 0;
    double cycle = fmod(phase, 1.0);
    if (cycle < 0.0) cycle += 1.0;
    double sweep_progress = (cycle <= 0.5) ? (cycle * 2.0) : (2.0 - cycle * 2.0);
    *out_left = sweep ? (int)(travel * sweep_progress) : (width / 4);
    *out_top = (height - aperture_h) / 2;
    *out_w = aperture_w;
    *out_h = aperture_h;
}

static void accumulate_hue_sample(HueBucket* buckets, int* sample_count, int red, int green, int blue) {
    int cmax = red > green ? (red > blue ? red : blue) : (green > blue ? green : blue);
    int cmin = red < green ? (red < blue ? red : blue) : (green < blue ? green : blue);
    int chroma = cmax - cmin;
    if (chroma <= 18 || (cmax >= 240 && chroma <= 30))
        return;

    double h;
    if (cmax == red) {
        h = (double)(green - blue) / (double)chroma;
        if (h < 0.0) h += 6.0;
    } else if (cmax == green) {
        h = 2.0 + (double)(blue - red) / (double)chroma;
    } else {
        h = 4.0 + (double)(red - green) / (double)chroma;
    }

    int sector = (int)(h * (HUE_BUCKETS / 6.0));
    if (sector < 0) sector = 0;
    if (sector >= HUE_BUCKETS) sector = HUE_BUCKETS - 1;

    buckets[sector].weight += chroma;
    buckets[sector].sum_r += red * chroma;
    buckets[sector].sum_g += green * chroma;
    buckets[sector].sum_b += blue * chroma;
    (*sample_count)++;
}

static int finalize_hue_buckets(const HueBucket* buckets, int sample_count, RgbColor* out_color) {
    if (sample_count < 3)
        return 0;

    int best = 0;
    for (int i = 1; i < HUE_BUCKETS; i++) {
        if (buckets[i].weight > buckets[best].weight)
            best = i;
    }
    int weight = buckets[best].weight;
    if (weight <= 0)
        return 0;

    int r = buckets[best].sum_r / weight;
    int g = buckets[best].sum_g / weight;
    int b = buckets[best].sum_b / weight;
    int peak = r > g ? (r > b ? r : b) : (g > b ? g : b);
    if (peak <= 0)
        return 0;

    int sr = r * 255 / peak;
    int sg = g * 255 / peak;
    int sb = b * 255 / peak;
    out_color->r = (uint8_t)(sr > 255 ? 255 : sr);
    out_color->g = (uint8_t)(sg > 255 ? 255 : sg);
    out_color->b = (uint8_t)(sb > 255 ? 255 : sb);
    return 1;
}

static int capture_screen_rgb_dxgi(int sweep, double phase, RgbColor* out_color, int* out_unchanged) {
    *out_unchanged = 0;
    if (!ensure_dxgi_capture())
        return 0;

    DXGI_OUTDUPL_FRAME_INFO frame_info;
    IDXGIResource* desktop_res = NULL;
    HRESULT hr = IDXGIOutputDuplication_AcquireNextFrame(g_dxgi_dup, 0, &frame_info, &desktop_res);
    if (hr == DXGI_ERROR_WAIT_TIMEOUT) {
        g_dxgi_timeout_count++;
        if (!g_dxgi_has_frame || g_dxgi_timeout_count >= 10) {
            if (g_dxgi_timeout_count >= 20)
                dispose_dxgi_capture();
            return 0;
        }
        *out_unchanged = 1;
        return 1;
    }
    if (FAILED(hr) || !desktop_res) {
        dispose_dxgi_capture();
        return 0;
    }
    g_dxgi_has_frame = 1;
    g_dxgi_timeout_count = 0;

    int ok = 0;
    ID3D11Texture2D* desktop_tex = NULL;
    hr = IDXGIResource_QueryInterface(desktop_res, &IID_ID3D11Texture2D, (void**)&desktop_tex);
    IDXGIResource_Release(desktop_res);

    if (SUCCEEDED(hr) && desktop_tex) {
        if (ensure_dxgi_staging(desktop_tex)) {
            ID3D11DeviceContext_CopyResource(g_d3d_ctx, (ID3D11Resource*)g_dxgi_staging, (ID3D11Resource*)desktop_tex);
            D3D11_MAPPED_SUBRESOURCE mapped;
            if (SUCCEEDED(ID3D11DeviceContext_Map(g_d3d_ctx, (ID3D11Resource*)g_dxgi_staging, 0, D3D11_MAP_READ, 0, &mapped))) {
                int width = (int)g_dxgi_width;
                int height = (int)g_dxgi_height;
                if (width > 0 && height > 0) {
                    int left, top, aperture_w, aperture_h;
                    compute_capture_aperture(width, height, sweep, phase, &left, &top, &aperture_w, &aperture_h);

                    HueBucket buckets[HUE_BUCKETS];
                    memset(buckets, 0, sizeof(buckets));
                    int sample_count = 0;
                    const uint8_t* base = (const uint8_t*)mapped.pData;

                    for (int gy = 0; gy < CAPTURE_GRID_SIZE; gy++) {
                        int sy = top + (gy * aperture_h) / CAPTURE_GRID_SIZE;
                        if (sy < 0) sy = 0;
                        if (sy >= height) sy = height - 1;
                        const uint8_t* row = base + (size_t)sy * mapped.RowPitch;
                        for (int gx = 0; gx < CAPTURE_GRID_SIZE; gx++) {
                            int sx = left + (gx * aperture_w) / CAPTURE_GRID_SIZE;
                            if (sx < 0) sx = 0;
                            if (sx >= width) sx = width - 1;
                            const uint8_t* px = row + (size_t)sx * 4;
                            accumulate_hue_sample(buckets, &sample_count, px[2], px[1], px[0]);
                        }
                    }

                    ok = finalize_hue_buckets(buckets, sample_count, out_color);
                }
                ID3D11DeviceContext_Unmap(g_d3d_ctx, (ID3D11Resource*)g_dxgi_staging, 0);
            }
        }
        ID3D11Texture2D_Release(desktop_tex);
    }

    IDXGIOutputDuplication_ReleaseFrame(g_dxgi_dup);
    return ok;
}

static int capture_screen_rgb_gdi(int sweep, double phase, RgbColor* out_color) {
    HDC hdc = GetDC(NULL);
    if (!hdc) return 0;

    int ok = 0;
    if (ensure_capture_surface(hdc)) {
        int width = GetSystemMetrics(SM_CXSCREEN);
        int height = GetSystemMetrics(SM_CYSCREEN);
        if (width > 0 && height > 0) {
            int left, top, aperture_w, aperture_h;
            compute_capture_aperture(width, height, sweep, phase, &left, &top, &aperture_w, &aperture_h);

            if (StretchBlt(g_cap_dc, 0, 0, CAPTURE_GRID_SIZE, CAPTURE_GRID_SIZE,
                           hdc, left, top, aperture_w, aperture_h, SRCCOPY)) {
                GdiFlush();
                const uint8_t* bits = (const uint8_t*)g_cap_bits;
                const size_t total_bytes = (size_t)CAPTURE_GRID_SIZE * CAPTURE_GRID_SIZE * 4;

                HueBucket buckets[HUE_BUCKETS];
                memset(buckets, 0, sizeof(buckets));
                int sample_count = 0;

                for (size_t i = 0; i < total_bytes; i += 4) {
                    accumulate_hue_sample(buckets, &sample_count, bits[i + 2], bits[i + 1], bits[i]);
                }

                ok = finalize_hue_buckets(buckets, sample_count, out_color);
            }
        }
    }

    ReleaseDC(NULL, hdc);
    return ok;
}

static int capture_screen_rgb(int sweep, double phase, RgbColor* out_color, int* out_unchanged) {
    if (capture_screen_rgb_dxgi(sweep, phase, out_color, out_unchanged))
        return 1;
    *out_unchanged = 0;
    return capture_screen_rgb_gdi(sweep, phase, out_color);
}

static double srgb_to_linear(uint8_t c) {
    return pow((double)c / 255.0, 2.2);
}

static uint8_t linear_to_srgb(double v) {
    if (v <= 0.0) return 0;
    if (v >= 1.0) return 255;
    return clamp_u8(pow(v, 1.0 / 2.2) * 255.0);
}

static int step_screen_filter(double dt, EffectKind effect, double effect_speed) {
    if (!g_has_screen_target) return 0;
    RgbColor target = g_screen_target;

    double tr = srgb_to_linear(target.r);
    double tg = srgb_to_linear(target.g);
    double tb = srgb_to_linear(target.b);

    if (!g_has_screen_out) {
        g_lin_r = tr;
        g_lin_g = tg;
        g_lin_b = tb;
        g_last_screen_out = target;
        g_has_screen_out = 1;
        push_rgb(target.r, target.g, target.b, 0);
        return 1;
    }

    double dr = tr - g_lin_r;
    double dg = tg - g_lin_g;
    double db = tb - g_lin_b;

    /* Fast path when already converged on the current target color. */
    if (fabs(dr) < 0.0005 && fabs(dg) < 0.0005 && fabs(db) < 0.0005 &&
        g_last_screen_out.r == target.r &&
        g_last_screen_out.g == target.g &&
        g_last_screen_out.b == target.b) {
        return 0;
    }

    double tau = (effect == EFFECT_SCREEN_SWEEP)
        ? clamp_d(0.055 / (effect_speed > 0.75 ? effect_speed : 0.75), 0.028, 0.075)
        : 0.080;
    double alpha = 1.0 - exp(-dt / tau);

    g_lin_r += dr * alpha;
    g_lin_g += dg * alpha;
    g_lin_b += db * alpha;

    RgbColor smoothed = {
        linear_to_srgb(g_lin_r),
        linear_to_srgb(g_lin_g),
        linear_to_srgb(g_lin_b)
    };

    if (fabs(tr - g_lin_r) < 0.0005 && fabs(tg - g_lin_g) < 0.0005 && fabs(tb - g_lin_b) < 0.0005) {
        g_lin_r = tr;
        g_lin_g = tg;
        g_lin_b = tb;
        smoothed = target;
    }

    if (smoothed.r != g_last_screen_out.r ||
        smoothed.g != g_last_screen_out.g ||
        smoothed.b != g_last_screen_out.b) {
        g_last_screen_out = smoothed;
        push_rgb(smoothed.r, smoothed.g, smoothed.b, 0);
    }
    return 1;
}

static DWORD WINAPI worker_proc(LPVOID param) {
    (void)param;
    HRESULT com_hr = CoInitializeEx(NULL, COINIT_MULTITHREADED);
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    double last_sec = qpc_seconds(freq);
    int timer_active = 0;
    DWORD next_wait_ms = TICK_INTERVAL_MS;
    HANDLE idle_handles[2] = { g_stop_event, g_wake_event };

    while (1) {
        EnterCriticalSection(&g_lock);
        EffectKind effect = g_effect;
        uint8_t br = g_base_r, bg = g_base_g, bb = g_base_b;
        double speed = g_speed;
        int enabled = g_enabled;
        int reset = g_effect_reset;
        g_effect_reset = 0;
        LeaveCriticalSection(&g_lock);

        if (!enabled || effect == EFFECT_STATIC) {
            if (timer_active) {
                timeEndPeriod(1);
                timer_active = 0;
            }
            dispose_capture_surface();
            DWORD wait = WaitForMultipleObjects(2, idle_handles, FALSE, INFINITE);
            if (wait == WAIT_OBJECT_0) break;
            last_sec = qpc_seconds(freq);
            continue;
        }

        if (!timer_active) {
            timeBeginPeriod(1);
            timer_active = 1;
            last_sec = qpc_seconds(freq);
        }

        if (WaitForMultipleObjects(2, idle_handles, FALSE, next_wait_ms) == WAIT_OBJECT_0)
            break;
        next_wait_ms = TICK_INTERVAL_MS;

        double now = qpc_seconds(freq);
        double dt = clamp_d(now - last_sec, 0.001, 0.1);
        last_sec = now;

        EnterCriticalSection(&g_lock);
        effect = g_effect;
        br = g_base_r; bg = g_base_g; bb = g_base_b;
        speed = g_speed;
        enabled = g_enabled;
        int background_mode = g_background_mode;
        if (g_effect_reset) {
            reset = 1;
            g_effect_reset = 0;
        }
        LeaveCriticalSection(&g_lock);

        if (reset) {
            g_phase = 0.0;
            g_last_capture_sec = now - CAPTURE_INTERVAL_SYNC_SEC;
            g_capture_fail_since_sec = -1.0;
            g_has_screen_target = 0;
            g_has_screen_out = 0;
            g_has_sent_rgb = 0;
        }

        if (!enabled || effect == EFFECT_STATIC)
            continue;

        double effect_speed = (speed > 0.1 ? speed : 0.1) / 1.5;

        switch (effect) {
            case EFFECT_BREATHING: {
                g_phase += 0.05 * effect_speed * (dt / 0.020);
                double level = (sin(g_phase) + 1.0) * 0.5;
                EnterCriticalSection(&g_lock);
                g_live_level = level;
                LeaveCriticalSection(&g_lock);
                double factor = 0.25 + level * 0.75;
                push_rgb(clamp_u8(br * factor), clamp_u8(bg * factor), clamp_u8(bb * factor), 0);
                break;
            }
            case EFFECT_WAVE_RGB: {
                g_phase += 0.07 * effect_speed * (dt / 0.020);
                push_rgb(
                    clamp_u8((sin(g_phase) + 1.0) * 127.5),
                    clamp_u8((sin(g_phase + 2.094) + 1.0) * 127.5),
                    clamp_u8((sin(g_phase + 4.189) + 1.0) * 127.5),
                    0);
                break;
            }
            case EFFECT_FIRE: {
                g_phase += 0.08 * effect_speed * (dt / 0.020);
                double flicker = sin(g_phase);
                push_rgb(clamp_u8(200.0 + 55.0 * flicker), clamp_u8(60.0 + 40.0 * flicker), 0, 0);
                break;
            }
            case EFFECT_OCEAN: {
                g_phase += 0.06 * effect_speed * (dt / 0.020);
                push_rgb(0, clamp_u8(120.0 + 80.0 * sin(g_phase)), clamp_u8(200.0 + 55.0 * sin(g_phase * 2.0)), 0);
                break;
            }
            case EFFECT_RANDOM_FLASH: {
                const double cycle = 240.0;
                if (g_phase <= 0.0 || g_phase >= cycle) {
                    g_phase = 0.0;
                    int next = rand() % 23;
                    if (next >= g_random_idx) next++;
                    g_random_idx = next;
                }
                double level = (1.0 - cos(g_phase / cycle * 2.0 * M_PI)) * 0.5;
                EnterCriticalSection(&g_lock);
                g_live_level = level;
                LeaveCriticalSection(&g_lock);
                RgbColor c = RANDOM_PALETTE[g_random_idx];
                push_rgb(clamp_u8(c.r * level), clamp_u8(c.g * level), clamp_u8(c.b * level), 0);
                g_phase += effect_speed * (dt / 0.020);
                break;
            }
            case EFFECT_SCREEN_SYNC:
            case EFFECT_SCREEN_SWEEP: {
                if (effect == EFFECT_SCREEN_SWEEP)
                    g_phase = fmod(g_phase + dt / SWEEP_PERIOD_SEC * effect_speed, 1.0);
                double capture_interval = background_mode
                    ? CAPTURE_INTERVAL_BACKGROUND_SEC
                    : (effect == EFFECT_SCREEN_SWEEP ? CAPTURE_INTERVAL_SWEEP_SEC : CAPTURE_INTERVAL_SYNC_SEC);
                if (now - g_last_capture_sec >= capture_interval) {
                    g_last_capture_sec = now;
                    RgbColor captured;
                    int unchanged = 0;
                    if (capture_screen_rgb(effect == EFFECT_SCREEN_SWEEP, g_phase, &captured, &unchanged)) {
                        g_capture_fail_since_sec = -1.0;
                        if (!unchanged) {
                            g_screen_target = captured;
                            g_has_screen_target = 1;
                        }
                    } else {
                        if (g_capture_fail_since_sec < 0.0)
                            g_capture_fail_since_sec = now;
                        if (now - g_capture_fail_since_sec >= CAPTURE_FAIL_WHITE_DELAY_SEC) {
                            g_screen_target.r = 255;
                            g_screen_target.g = 255;
                            g_screen_target.b = 255;
                            g_has_screen_target = 1;
                        }
                    }
                }
                int animating = step_screen_filter(dt, effect, effect_speed);
                if (!animating && effect == EFFECT_SCREEN_SYNC) {
                    double rem_ms = ceil((capture_interval - (now - g_last_capture_sec)) * 1000.0);
                    next_wait_ms = (DWORD)clamp_d(rem_ms, TICK_INTERVAL_MS, 250.0);
                }
                break;
            }
            default:
                break;
        }
    }

    dispose_capture_surface();
    if (timer_active)
        timeEndPeriod(1);
    if (SUCCEEDED(com_hr))
        CoUninitialize();
    return 0;
}

static EffectKind parse_effect(const char* name) {
    if (!name) return EFFECT_STATIC;
    if (_stricmp(name, "breathing") == 0) return EFFECT_BREATHING;
    if (_stricmp(name, "wave_rgb") == 0) return EFFECT_WAVE_RGB;
    if (_stricmp(name, "fire") == 0) return EFFECT_FIRE;
    if (_stricmp(name, "ocean") == 0) return EFFECT_OCEAN;
    if (_stricmp(name, "random_flash") == 0) return EFFECT_RANDOM_FLASH;
    if (_stricmp(name, "screen_sync") == 0) return EFFECT_SCREEN_SYNC;
    if (_stricmp(name, "screen_sweep") == 0) return EFFECT_SCREEN_SWEEP;
    return EFFECT_STATIC;
}

RGB_API int __cdecl rgb_init(const wchar_t* dchu_dll_path) {
    if (InterlockedCompareExchange(&g_running, 1, 0) != 0)
        return g_set_dchu_data != NULL ? 1 : 0;

    if (!g_lock_ready) {
        InitializeCriticalSection(&g_lock);
        InitializeCriticalSection(&g_dchu_lock);
        g_lock_ready = 1;
    }

    srand(GetTickCount());

    g_dchu_mod = (dchu_dll_path && dchu_dll_path[0])
        ? LoadLibraryW(dchu_dll_path)
        : LoadLibraryW(L"InsydeDCHU.dll");
    if (!g_dchu_mod) {
        InterlockedExchange(&g_running, 0);
        return 0;
    }

    g_set_dchu_data = (SetDchuDataFn)GetProcAddress(g_dchu_mod, "SetDCHU_Data");
    g_write_app_settings = (WriteAppSettingsFn)GetProcAddress(g_dchu_mod, "WriteAppSettings");
    if (!g_set_dchu_data) {
        FreeLibrary(g_dchu_mod);
        g_dchu_mod = NULL;
        InterlockedExchange(&g_running, 0);
        return 0;
    }

    g_stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    g_wake_event = CreateEventW(NULL, FALSE, FALSE, NULL);
    g_thread = CreateThread(NULL, 0, worker_proc, NULL, 0, NULL);
    return g_thread != NULL ? 1 : 0;
}

RGB_API void __cdecl rgb_shutdown(void) {
    if (InterlockedCompareExchange(&g_running, 0, 1) != 1)
        return;

    if (g_stop_event) {
        SetEvent(g_stop_event);
    }
    if (g_thread) {
        WaitForSingleObject(g_thread, 2000);
        CloseHandle(g_thread);
        g_thread = NULL;
    }
    if (g_stop_event) {
        CloseHandle(g_stop_event);
        g_stop_event = NULL;
    }
    if (g_wake_event) {
        CloseHandle(g_wake_event);
        g_wake_event = NULL;
    }
    if (g_dchu_mod) {
        FreeLibrary(g_dchu_mod);
        g_dchu_mod = NULL;
    }
    g_set_dchu_data = NULL;
    g_write_app_settings = NULL;
}

RGB_API void __cdecl rgb_set_effect(const char* effect_name) {
    if (!g_lock_ready) return;
    EffectKind kind = parse_effect(effect_name);
    EnterCriticalSection(&g_lock);
    g_effect = kind;
    g_effect_reset = 1;
    g_needs_mode_init = 1;
    g_live_level = (kind == EFFECT_RANDOM_FLASH) ? 0.0 : 1.0;
    uint8_t r = g_base_r, g = g_base_g, b = g_base_b;
    LeaveCriticalSection(&g_lock);

    if (kind == EFFECT_STATIC)
        hw_send_rgb(r, g, b, 1);
    else if (g_wake_event)
        SetEvent(g_wake_event);
}

RGB_API void __cdecl rgb_set_color(uint8_t r, uint8_t g, uint8_t b, int persist) {
    if (!g_lock_ready) return;
    EnterCriticalSection(&g_lock);
    g_base_r = r;
    g_base_g = g;
    g_base_b = b;
    g_live_r = r;
    g_live_g = g;
    g_live_b = b;
    EffectKind effect = g_effect;
    LeaveCriticalSection(&g_lock);

    if (effect == EFFECT_STATIC || persist)
        hw_send_rgb(r, g, b, persist);
}

RGB_API void __cdecl rgb_set_speed(double speed) {
    if (!g_lock_ready) return;
    EnterCriticalSection(&g_lock);
    g_speed = clamp_d(speed, 0.1, 3.0);
    LeaveCriticalSection(&g_lock);
}

RGB_API void __cdecl rgb_set_brightness(uint8_t brightness, int persist) {
    if (!g_set_dchu_data || !g_lock_ready) return;
    EnterCriticalSection(&g_dchu_lock);
    uint8_t buf[4] = {brightness, 0, 0, 244};
    g_set_dchu_data(103, buf, 4);
    if (persist && g_write_app_settings) {
        g_write_app_settings(2, 35, 1, &brightness);
    }
    LeaveCriticalSection(&g_dchu_lock);
}

RGB_API void __cdecl rgb_set_enabled(int enabled) {
    if (!g_lock_ready) return;
    EnterCriticalSection(&g_lock);
    g_enabled = enabled ? 1 : 0;
    LeaveCriticalSection(&g_lock);

    if (enabled && g_wake_event)
        SetEvent(g_wake_event);

    if (g_set_dchu_data) {
        EnterCriticalSection(&g_dchu_lock);
        uint8_t flag = enabled ? 0 : 1;
        uint8_t buf[4] = {flag, 0, 0, 243};
        g_set_dchu_data(103, buf, 4);
        if (g_write_app_settings) {
            g_write_app_settings(2, 34, 1, &flag);
        }
        LeaveCriticalSection(&g_dchu_lock);
    }
}

RGB_API void __cdecl rgb_set_background_mode(int background) {
    if (!g_lock_ready) return;
    EnterCriticalSection(&g_lock);
    g_background_mode = background ? 1 : 0;
    LeaveCriticalSection(&g_lock);
    if (!background && g_wake_event)
        SetEvent(g_wake_event);
}

RGB_API void __cdecl rgb_get_live_state(uint8_t* out_r, uint8_t* out_g, uint8_t* out_b, double* out_level) {
    if (!g_lock_ready) return;
    EnterCriticalSection(&g_lock);
    if (out_r) *out_r = g_live_r;
    if (out_g) *out_g = g_live_g;
    if (out_b) *out_b = g_live_b;
    if (out_level) *out_level = g_live_level;
    LeaveCriticalSection(&g_lock);
}

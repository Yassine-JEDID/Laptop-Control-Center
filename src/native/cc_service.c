#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wtsapi32.h>
#include <userenv.h>
#include <tlhelp32.h>
#include <sddl.h>
#include <wchar.h>
#include <stdio.h>
#include <string.h>

#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "wtsapi32.lib")
#pragma comment(lib, "userenv.lib")

#define SERVICE_NAME L"ControlCenter"
#define APP_EXE_NAME L"ControlCenter.App.exe"
#define SVC_PIPE_NAME L"\\\\.\\pipe\\ControlCenter_Svc"
#define WATCHDOG_INTERVAL_MS 5000

static SERVICE_STATUS g_svc_status;
static SERVICE_STATUS_HANDLE g_svc_status_handle = NULL;
static HANDLE g_stop_event = NULL;
static HANDLE g_pipe_thread = NULL;
static wchar_t g_install_dir[MAX_PATH] = {0};

static void init_install_dir(void) {
    DWORD len = GetModuleFileNameW(NULL, g_install_dir, MAX_PATH);
    if (len == 0 || len >= MAX_PATH) {
        g_install_dir[0] = L'\0';
        return;
    }
    wchar_t* slash = wcsrchr(g_install_dir, L'\\');
    if (slash) *slash = L'\0';
}

static int is_app_running(void) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap == INVALID_HANDLE_VALUE) return 0;

    PROCESSENTRY32W pe;
    pe.dwSize = sizeof(pe);
    int found = 0;
    if (Process32FirstW(snap, &pe)) {
        do {
            if (_wcsicmp(pe.szExeFile, APP_EXE_NAME) == 0) {
                found = 1;
                break;
            }
        } while (Process32NextW(snap, &pe));
    }
    CloseHandle(snap);
    return found;
}

static void launch_app_in_active_session(void) {
    if (g_install_dir[0] == L'\0') return;

    wchar_t exe_path[MAX_PATH];
    _snwprintf_s(exe_path, MAX_PATH, _TRUNCATE, L"%s\\%s", g_install_dir, APP_EXE_NAME);
    if (GetFileAttributesW(exe_path) == INVALID_FILE_ATTRIBUTES)
        return;

    DWORD session_id = WTSGetActiveConsoleSessionId();
    if (session_id == 0xFFFFFFFF)
        return;

    HANDLE user_token = NULL;
    if (!WTSQueryUserToken(session_id, &user_token))
        return;

    HANDLE primary_token = NULL;
    if (!DuplicateTokenEx(user_token, TOKEN_ALL_ACCESS, NULL, SecurityIdentification, TokenPrimary, &primary_token)) {
        CloseHandle(user_token);
        return;
    }

    LPVOID env = NULL;
    CreateEnvironmentBlock(&env, primary_token, FALSE);

    wchar_t cmd_line[MAX_PATH + 32];
    _snwprintf_s(cmd_line, MAX_PATH + 32, _TRUNCATE, L"\"%s\" --tray", exe_path);

    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.lpDesktop = L"winsta0\\default";

    PROCESS_INFORMATION pi;
    ZeroMemory(&pi, sizeof(pi));

    DWORD flags = CREATE_UNICODE_ENVIRONMENT | NORMAL_PRIORITY_CLASS;
    if (CreateProcessAsUserW(
            primary_token,
            exe_path,
            cmd_line,
            NULL,
            NULL,
            FALSE,
            flags,
            env,
            g_install_dir,
            &si,
            &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }

    if (env) DestroyEnvironmentBlock(env);
    CloseHandle(primary_token);
    CloseHandle(user_token);
}

static int run_hidden_system_cmd(const wchar_t* exe_name, const wchar_t* args) {
    wchar_t sys_dir[MAX_PATH];
    if (!GetSystemDirectoryW(sys_dir, MAX_PATH)) return -1;

    wchar_t cmd[1536];
    _snwprintf_s(cmd, 1536, _TRUNCATE, L"\"%s\\%s\" %s", sys_dir, exe_name, args);

    STARTUPINFOW si;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    si.dwFlags = STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;

    PROCESS_INFORMATION pi;
    ZeroMemory(&pi, sizeof(pi));
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi))
        return -1;

    WaitForSingleObject(pi.hProcess, 20000);
    DWORD exit_code = 1;
    GetExitCodeProcess(pi.hProcess, &exit_code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)exit_code;
}

static int run_pnputil_restart(const wchar_t* pnp_id) {
    if (!pnp_id || !pnp_id[0]) return -1;
    wchar_t args[1024];
    _snwprintf_s(args, 1024, _TRUNCATE, L"/restart-device \"%s\"", pnp_id);
    return run_hidden_system_cmd(L"pnputil.exe", args);
}

static int should_auto_launch_app(void) {
    HKEY hKey = NULL;
    if (RegOpenKeyExW(HKEY_LOCAL_MACHINE, L"SOFTWARE\\ControlCenter", 0, KEY_READ, &hKey) != ERROR_SUCCESS)
        return 1;
    DWORD val = 1;
    DWORD size = sizeof(val);
    DWORD type = 0;
    if (RegQueryValueExW(hKey, L"StartAppOnBoot", NULL, &type, (LPBYTE)&val, &size) != ERROR_SUCCESS || type != REG_DWORD)
        val = 1;
    RegCloseKey(hKey);
    return val != 0 ? 1 : 0;
}

static int set_startup_enabled(int enabled) {
    HKEY hKey = NULL;
    if (RegCreateKeyExW(HKEY_LOCAL_MACHINE, L"SOFTWARE\\ControlCenter", 0, NULL, 0, KEY_WRITE, NULL, &hKey, NULL) == ERROR_SUCCESS) {
        DWORD val = enabled ? 1 : 0;
        RegSetValueExW(hKey, L"StartAppOnBoot", 0, REG_DWORD, (const BYTE*)&val, sizeof(val));
        RegCloseKey(hKey);
    }

    run_hidden_system_cmd(L"sc.exe", L"config ControlCenter start= auto");
    if (enabled) {
        wchar_t args[1024];
        _snwprintf_s(
            args,
            1024,
            _TRUNCATE,
            L"/Create /TN \"ControlCenterStartup\" /SC ONLOGON /RL HIGHEST /F /TR \"\\\"%s\\ControlCenter.App.exe\\\" --tray\"",
            g_install_dir);
        return run_hidden_system_cmd(L"schtasks.exe", args);
    } else {
        run_hidden_system_cmd(L"schtasks.exe", L"/Delete /TN \"ControlCenterStartup\" /F");
        return 0;
    }
}

static DWORD WINAPI pipe_server_proc(LPVOID param) {
    (void)param;

    SECURITY_ATTRIBUTES sa;
    ZeroMemory(&sa, sizeof(sa));
    sa.nLength = sizeof(sa);
    sa.bInheritHandle = FALSE;
    ConvertStringSecurityDescriptorToSecurityDescriptorW(
        L"D:(A;;GA;;;AU)(A;;GA;;;BA)(A;;GA;;;SY)",
        SDDL_REVISION_1,
        &sa.lpSecurityDescriptor,
        NULL);

    while (WaitForSingleObject(g_stop_event, 0) == WAIT_TIMEOUT) {
        HANDLE pipe = CreateNamedPipeW(
            SVC_PIPE_NAME,
            PIPE_ACCESS_DUPLEX,
            PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
            4,
            1024,
            1024,
            1000,
            sa.lpSecurityDescriptor ? &sa : NULL);
        if (pipe == INVALID_HANDLE_VALUE) {
            Sleep(500);
            continue;
        }

        BOOL connected = ConnectNamedPipe(pipe, NULL) ? TRUE : (GetLastError() == ERROR_PIPE_CONNECTED);
        if (connected && WaitForSingleObject(g_stop_event, 0) == WAIT_TIMEOUT) {
            char buf[1024];
            DWORD read_bytes = 0;
            if (ReadFile(pipe, buf, sizeof(buf) - 1, &read_bytes, NULL) && read_bytes > 0) {
                buf[read_bytes] = '\0';
                const char* reply = "ERR\n";
                if (strncmp(buf, "PING", 4) == 0) {
                    reply = "OK\n";
                } else if (strncmp(buf, "RESET_WIFI:", 11) == 0) {
                    wchar_t pnp_id[512];
                    int n = MultiByteToWideChar(CP_UTF8, 0, buf + 11, -1, pnp_id, 512);
                    if (n > 0) {
                        for (int i = 0; pnp_id[i]; i++) {
                            if (pnp_id[i] == L'\r' || pnp_id[i] == L'\n') {
                                pnp_id[i] = L'\0';
                                break;
                            }
                        }
                        if (run_pnputil_restart(pnp_id) == 0)
                            reply = "OK\n";
                    }
                } else if (strncmp(buf, "SET_STARTUP:", 12) == 0) {
                    int enabled = (buf[12] == '1') ? 1 : 0;
                    if (set_startup_enabled(enabled) == 0)
                        reply = "OK\n";
                }
                DWORD written = 0;
                WriteFile(pipe, reply, (DWORD)strlen(reply), &written, NULL);
                FlushFileBuffers(pipe);
            }
            DisconnectNamedPipe(pipe);
        }
        CloseHandle(pipe);
    }

    if (sa.lpSecurityDescriptor)
        LocalFree(sa.lpSecurityDescriptor);
    return 0;
}

static void report_status(DWORD state, DWORD exit_code, DWORD wait_hint) {
    static DWORD check_point = 1;
    g_svc_status.dwCurrentState = state;
    g_svc_status.dwWin32ExitCode = exit_code;
    g_svc_status.dwWaitHint = wait_hint;
    g_svc_status.dwControlsAccepted = (state == SERVICE_START_PENDING)
        ? 0
        : (SERVICE_ACCEPT_STOP | SERVICE_ACCEPT_SHUTDOWN);
    g_svc_status.dwCheckPoint = (state == SERVICE_RUNNING || state == SERVICE_STOPPED) ? 0 : check_point++;
    if (g_svc_status_handle)
        SetServiceStatus(g_svc_status_handle, &g_svc_status);
}

static DWORD WINAPI svc_ctrl_handler(DWORD ctrl, DWORD event_type, LPVOID event_data, LPVOID context) {
    (void)event_type;
    (void)event_data;
    (void)context;
    if (ctrl == SERVICE_CONTROL_STOP || ctrl == SERVICE_CONTROL_SHUTDOWN) {
        report_status(SERVICE_STOP_PENDING, NO_ERROR, 3000);
        if (g_stop_event) SetEvent(g_stop_event);
        return NO_ERROR;
    }
    return ERROR_CALL_NOT_IMPLEMENTED;
}

static void run_service_loop(void) {
    g_pipe_thread = CreateThread(NULL, 0, pipe_server_proc, NULL, 0, NULL);

    while (1) {
        if (should_auto_launch_app() && !is_app_running())
            launch_app_in_active_session();

        if (WaitForSingleObject(g_stop_event, WATCHDOG_INTERVAL_MS) == WAIT_OBJECT_0)
            break;
    }

    if (g_pipe_thread) {
        /* Wake blocking ConnectNamedPipe if waiting */
        HANDLE h = CreateFileW(SVC_PIPE_NAME, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);
        if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
        WaitForSingleObject(g_pipe_thread, 2000);
        CloseHandle(g_pipe_thread);
        g_pipe_thread = NULL;
    }
}

static void WINAPI svc_main(DWORD argc, LPWSTR* argv) {
    (void)argc;
    (void)argv;
    g_svc_status_handle = RegisterServiceCtrlHandlerExW(SERVICE_NAME, svc_ctrl_handler, NULL);
    if (!g_svc_status_handle) return;

    ZeroMemory(&g_svc_status, sizeof(g_svc_status));
    g_svc_status.dwServiceType = SERVICE_WIN32_OWN_PROCESS;
    report_status(SERVICE_START_PENDING, NO_ERROR, 3000);

    g_stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
    if (!g_stop_event) {
        report_status(SERVICE_STOPPED, GetLastError(), 0);
        return;
    }

    report_status(SERVICE_RUNNING, NO_ERROR, 0);
    run_service_loop();
    CloseHandle(g_stop_event);
    g_stop_event = NULL;
    report_status(SERVICE_STOPPED, NO_ERROR, 0);
}

int wmain(int argc, wchar_t** argv) {
    init_install_dir();
    if (argc > 1 && _wcsicmp(argv[1], L"--console") == 0) {
        g_stop_event = CreateEventW(NULL, TRUE, FALSE, NULL);
        run_service_loop();
        CloseHandle(g_stop_event);
        return 0;
    }

    SERVICE_TABLE_ENTRYW table[] = {
        { (LPWSTR)SERVICE_NAME, svc_main },
        { NULL, NULL }
    };
    StartServiceCtrlDispatcherW(table);
    return 0;
}

#include <Python.h>

#include <windows.h>
#include <process.h>

#include <array>
#include <atomic>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>

#ifndef _M_X64
#error CollectionAccess requires the x64 MSVC target.
#endif

static_assert(PY_MAJOR_VERSION == 3 && PY_MINOR_VERSION == 12, "Use CPython 3.12 headers.");

namespace {

using std::filesystem::path;

std::atomic<bool> workerStarted{false};

void WriteLog(const path& file, const char* message) noexcept
{
    SYSTEMTIME time{};
    GetSystemTime(&time);

    char line[2048];
    const auto length = std::snprintf(
        line, sizeof(line), "%04d-%02d-%02d %02d:%02d:%02dZ [ASI] %.1900s\r\n",
        time.wYear, time.wMonth, time.wDay, time.wHour, time.wMinute, time.wSecond, message);

    const auto log = file.empty() ? INVALID_HANDLE_VALUE : CreateFileW(
        file.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (log == INVALID_HANDLE_VALUE) {
        OutputDebugStringA(line);
        return;
    }

    DWORD written = 0;
    WriteFile(log, line, static_cast<DWORD>(length), &written, nullptr);
    CloseHandle(log);
}

template <typename Function>
Function ResolveExport(HMODULE library, const char* name) noexcept
{
#pragma warning(suppress : 4191)
    return reinterpret_cast<Function>(GetProcAddress(library, name));
}

struct PythonApi {
    explicit PythonApi(HMODULE library) noexcept
        : initIsolated(ResolveExport<decltype(initIsolated)>(library, "PyConfig_InitIsolatedConfig"))
        , clearConfig(ResolveExport<decltype(clearConfig)>(library, "PyConfig_Clear"))
        , setString(ResolveExport<decltype(setString)>(library, "PyConfig_SetString"))
        , appendString(ResolveExport<decltype(appendString)>(library, "PyWideStringList_Append"))
        , statusException(ResolveExport<decltype(statusException)>(library, "PyStatus_Exception"))
        , isInitialized(ResolveExport<decltype(isInitialized)>(library, "Py_IsInitialized"))
        , initialize(ResolveExport<decltype(initialize)>(library, "Py_InitializeFromConfig"))
        , runString(ResolveExport<decltype(runString)>(library, "PyRun_SimpleStringFlags"))
        , finalize(ResolveExport<decltype(finalize)>(library, "Py_FinalizeEx"))
    {
    }

    bool IsComplete() const noexcept
    {
        return initIsolated && clearConfig && setString && appendString && statusException
            && isInitialized && initialize && runString && finalize;
    }

    decltype(&PyConfig_InitIsolatedConfig) initIsolated;
    decltype(&PyConfig_Clear) clearConfig;
    decltype(&PyConfig_SetString) setString;
    decltype(&PyWideStringList_Append) appendString;
    decltype(&PyStatus_Exception) statusException;
    decltype(&Py_IsInitialized) isInitialized;
    decltype(&Py_InitializeFromConfig) initialize;
    decltype(&PyRun_SimpleStringFlags) runString;
    decltype(&Py_FinalizeEx) finalize;
};

PyStatus InitializePython(const PythonApi& api, const path& executable, const path& runtime)
{
    const auto standardLibrary = runtime / L"python312.zip";
    PyConfig config;
    api.initIsolated(&config);
    config.module_search_paths_set = 1;
    config.site_import = 0;
    config.write_bytecode = 0;
    // PyRun_SimpleStringFlags must return to the game even if entry code raises SystemExit.
    config.inspect = 1;

    const auto initialize = [&]() -> PyStatus {
        const std::pair<wchar_t**, const wchar_t*> pathFields[] = {
            {&config.home, runtime.c_str()},
            {&config.program_name, executable.c_str()},
            {&config.executable, executable.c_str()},
            {&config.base_executable, executable.c_str()},
            {&config.prefix, runtime.c_str()},
            {&config.exec_prefix, runtime.c_str()},
            {&config.base_prefix, runtime.c_str()},
            {&config.base_exec_prefix, runtime.c_str()},
        };

        for (const auto& [field, value] : pathFields) {
            const auto status = api.setString(&config, field, value);
            if (api.statusException(status)) {
                return status;
            }
        }

        // The embeddable package stores the .pyd extensions beside the stdlib archive.
        for (const auto* directory : {standardLibrary.c_str(), runtime.c_str()}) {
            const auto status = api.appendString(&config.module_search_paths, directory);
            if (api.statusException(status)) {
                return status;
            }
        }
        return api.initialize(&config);
    };

    const auto status = initialize();
    api.clearConfig(&config);
    return status;
}

constexpr char entry[] = R"python(
try:
    from mvcfc_access.native_host import run
    run()
except BaseException:
    import sys
    import traceback
    from pathlib import Path

    with (Path(sys.prefix) / "native-access.log").open("a", encoding="utf-8") as log:
        log.write("[ASI] Python entry traceback\n")
        traceback.print_exc(file=log)
    raise
)python";

unsigned __stdcall RunWorker(void*) noexcept
{
    path logFile;
    try {
        std::array<wchar_t, 32768> imageName{};
        const auto length = GetModuleFileNameW(nullptr, imageName.data(), static_cast<DWORD>(imageName.size()));
        if (length == 0 || length >= imageName.size()) {
            WriteLog(logFile, "Could not resolve the game executable path.");
            return 1;
        }

        const path executable(imageName.data());
        const auto runtime = executable.parent_path() / L"CollectionAccess";
        logFile = runtime / L"native-access.log";
        WriteLog(logFile, "Starting bundled Python 3.12 worker.");

        const auto dll = runtime / L"python312.dll";
        const auto previous = GetModuleHandleW(L"python312.dll");
        // Keep the bundled runtime mapped for the process lifetime once initialized.
        const auto library = LoadLibraryExW(
            dll.c_str(), nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!library) {
            const auto error = GetLastError();
            const auto message = "Could not load bundled python312.dll (Win32 error " + std::to_string(error) + ").";
            WriteLog(logFile, message.c_str());
            return 1;
        }
        if (previous && previous != library) {
            FreeLibrary(library);
            WriteLog(logFile, "A different python312.dll is already loaded in this process.");
            return 1;
        }

        const PythonApi api(library);
        if (!api.IsComplete() || api.isInitialized()) {
            FreeLibrary(library);
            WriteLog(logFile, "Bundled CPython exports are unavailable or this interpreter is already running.");
            return 1;
        }

        const auto status = InitializePython(api, executable, runtime);
        if (api.statusException(status)) {
            WriteLog(logFile, "Could not initialize bundled Python.");
            if (status.err_msg) {
                WriteLog(logFile, status.err_msg);
            }
            return 1;
        }

        const auto result = api.runString(entry, nullptr);
        const auto finalization = api.finalize();
        if (result != 0) {
            WriteLog(logFile, "Python entry failed.");
            return 1;
        }
        if (finalization != 0) {
            WriteLog(logFile, "Python finalization failed.");
            return 1;
        }

        WriteLog(logFile, "Worker finished.");
        return 0;
    } catch (const std::exception& error) {
        WriteLog(logFile, error.what());
    } catch (...) {
        WriteLog(logFile, "Unexpected bootstrap failure.");
    }
    return 1;
}

} // namespace

// Ultimate ASI Loader invokes this after loading the plugin.
extern "C" __declspec(dllexport) void InitializeASI() noexcept
{
    if (workerStarted.exchange(true, std::memory_order_relaxed)) {
        return;
    }

    HMODULE self = nullptr;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            reinterpret_cast<LPCWSTR>(&workerStarted), &self)) {
        OutputDebugStringA("[ASI] Could not pin CollectionAccess.asi.");
        return;
    }

    const auto worker = _beginthreadex(nullptr, 0, RunWorker, nullptr, 0, nullptr);
    if (worker == 0) {
        OutputDebugStringA("[ASI] Could not start the CollectionAccess worker.");
        return;
    }
    CloseHandle(reinterpret_cast<HANDLE>(worker));
}

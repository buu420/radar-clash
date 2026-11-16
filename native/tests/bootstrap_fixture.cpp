#define DIRECTINPUT_VERSION 0x0800
#include <windows.h>
#include <dinput.h>

#include <array>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <thread>

int main(int argc, char** argv)
{
    if (argc != 2) {
        std::cerr << "Pass the expected final bootstrap log message.\n";
        return 1;
    }

    std::array<wchar_t, 32768> executable{};
    const auto length = GetModuleFileNameW(nullptr, executable.data(), static_cast<DWORD>(executable.size()));
    if (length == 0 || length == executable.size()) {
        std::cerr << "Could not locate fixture executable.\n";
        return 2;
    }
    const auto runtime = std::filesystem::path(executable.data()).parent_path() / L"CollectionAccess";

    IDirectInput8W* directInput = nullptr;
    const auto inputStatus = DirectInput8Create(
        GetModuleHandleW(nullptr),
        DIRECTINPUT_VERSION,
        IID_IDirectInput8W,
        reinterpret_cast<void**>(&directInput),
        nullptr);
    if (FAILED(inputStatus)) {
        std::cerr << "DirectInput8Create failed: " << std::hex << inputStatus << '\n';
        return 3;
    }
    directInput->Release();

    const auto loader = GetModuleHandleW(L"dinput8.dll");
    if (!loader || !GetProcAddress(loader, "IsUltimateASILoader")) {
        std::cerr << "The local DirectInput proxy did not load.\n";
        return 4;
    }
    if (!GetModuleHandleW(L"CollectionAccess.asi")) {
        std::cerr << "The proxy did not load scripts\\CollectionAccess.asi.\n";
        return 5;
    }

    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(10);
    do {
        std::ifstream log(runtime / L"native-access.log");
        const std::string messages{std::istreambuf_iterator<char>(log), {}};
        if (messages.find(argv[1]) != std::string::npos) {
            std::cout << GetCurrentProcessId() << ' ' << GetCurrentThreadId() << '\n';
            return 0;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(25));
    } while (std::chrono::steady_clock::now() < deadline);

    std::cerr << "Bootstrap did not report: " << argv[1] << '\n';
    return 6;
}

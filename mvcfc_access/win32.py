"""Windows interfaces for read-only game state and accessibility output."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import logging
import os
import time
import winsound

EXE = "MarvelVsCapcomFightingCollection.exe"
IMAGE_HASH = "876463fce562b61634ea6b9ff1f778a4a6b33f505c093f20ce58f6a98d1df0d5"

k = c.WinDLL("kernel32", use_last_error=True)
u = c.WinDLL("user32", use_last_error=True)


k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k.OpenProcess.restype = w.HANDLE
k.CloseHandle.argtypes = [w.HANDLE]
k.GetModuleHandleW.argtypes = [w.LPCWSTR]
k.GetModuleHandleW.restype = w.HMODULE
k.GetModuleFileNameW.argtypes = [w.HMODULE, w.LPWSTR, w.DWORD]
k.GetModuleFileNameW.restype = w.DWORD
k.ReadProcessMemory.argtypes = [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t)]
k.ReadProcessMemory.restype = w.BOOL
u.GetForegroundWindow.restype = w.HWND
u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
u.GetAsyncKeyState.argtypes = [c.c_int]
u.GetAsyncKeyState.restype = c.c_short


def key_down(vk: int) -> bool:
    return bool(u.GetAsyncKeyState(vk) & 0x8000)


def current_executable() -> Path:
    name = c.create_unicode_buffer(32768)
    size = k.GetModuleFileNameW(None, name, len(name))
    if size == 0 or size >= len(name):
        raise c.WinError(c.get_last_error())
    return Path(name.value)


class ReadOnlyProcess:
    def __init__(self, handle: int, pid: int, module_base: int):
        self.handle = handle
        self.pid = pid
        self.module_base = module_base

    @classmethod
    def current(cls):
        """Open the executable that loaded the mod, without searching other processes."""
        module_base = k.GetModuleHandleW(None)
        if not module_base:
            raise c.WinError(c.get_last_error())
        pid = os.getpid()
        handle = k.OpenProcess(0x0410, False, pid)
        if not handle:
            raise c.WinError(c.get_last_error())
        return cls(handle, pid, module_base)

    def close(self) -> None:
        if self.handle:
            k.CloseHandle(self.handle)
            self.handle = None

    def is_foreground(self) -> bool:
        hwnd = u.GetForegroundWindow()
        pid = w.DWORD()
        return bool(hwnd and u.GetWindowThreadProcessId(hwnd, c.byref(pid))) and pid.value == self.pid

    def read(self, address: int, length: int) -> bytes:
        data = c.create_string_buffer(length)
        count = c.c_size_t()
        ok = k.ReadProcessMemory(self.handle, address, data, length, c.byref(count))
        return data.raw if ok and count.value == length else b""


# Prism's backend ids for its Wine bridges, in Prism's own priority order (include/prism.h).
LINUX_BRIDGES = (
    0x10AA1FC05A17F96C,  # PRISM_BACKEND_ORCA
    0xE3D6F895D949EBFE,  # PRISM_BACKEND_SPEECH_DISPATCHER
    0x478B44F14AD3D89C,  # PRISM_BACKEND_SPIEL
)
PRISM_BACKEND_IS_SUPPORTED_AT_RUNTIME = 1
PRISM_OK, PRISM_ERROR_ALREADY_INITIALIZED = 0, 15


def running_under_wine() -> bool:
    """Wine and Proton export wine_get_version from ntdll; Windows does not."""
    try:
        return hasattr(c.WinDLL("ntdll"), "wine_get_version")
    except OSError:
        return False


class Speech:
    def __init__(self, library: Path, wine: bool | None = None):
        self.dll = c.CDLL(str(library.resolve()), winmode=0x00001100)
        signatures = {
            "prism_init": ([c.c_void_p], c.c_void_p),
            "prism_registry_create_best": ([c.c_void_p], c.c_void_p),
            "prism_backend_output": ([c.c_void_p, c.c_char_p, c.c_bool], c.c_int),
            "prism_backend_stop": ([c.c_void_p], c.c_int),
            "prism_backend_name": ([c.c_void_p], c.c_char_p),
            "prism_backend_free": ([c.c_void_p], None),
            "prism_shutdown": ([c.c_void_p], None),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.dll, name)
            function.argtypes = args
            function.restype = result
        # Under Wine without Orca, Prism's best choice is a Windows voice that Wine provides. It
        # accepts text no Linux user hears, so only Prism's Linux bridges are used there.
        self.wine = running_under_wine() if wine is None else wine
        self.bridge_reported = False
        if self.wine:
            bridge_api = {
                "prism_registry_create": ([c.c_void_p, c.c_uint64], c.c_void_p),
                "prism_backend_get_features": ([c.c_void_p], c.c_uint64),
                "prism_backend_initialize": ([c.c_void_p], c.c_int),
            }
            for name, (args, result) in bridge_api.items():
                function = getattr(self.dll, name)
                function.argtypes = args
                function.restype = result
        self.context = self.dll.prism_init(None)
        self.backend = None
        self.open_backend()
        if self.wine and not self.backend:
            logging.getLogger("mvcfc").info(
                "Wine detected: no Prism Linux bridge (Orca, Speech Dispatcher, Spiel) is available yet; retrying.")

    def open_backend(self) -> bool:
        if self.context and not self.backend:
            if self.wine:
                self.backend = self.open_linux_bridge()
            else:
                self.backend = self.dll.prism_registry_create_best(self.context)
        return bool(self.backend)

    def open_linux_bridge(self):
        """Return the first Prism Linux bridge that starts, or None. Never Prism's best choice."""
        for backend_id in LINUX_BRIDGES:
            backend = self.dll.prism_registry_create(self.context, backend_id)
            if not backend:
                continue
            # Unlike create_best, a backend created by id must be initialized here.
            if (self.dll.prism_backend_get_features(backend) & PRISM_BACKEND_IS_SUPPORTED_AT_RUNTIME
                    and self.dll.prism_backend_initialize(backend) in (PRISM_OK, PRISM_ERROR_ALREADY_INITIALIZED)):
                if not self.bridge_reported:
                    self.bridge_reported = True
                    name = (self.dll.prism_backend_name(backend) or b"").decode("utf-8", "replace")
                    logging.getLogger("mvcfc").info("Wine detected: speech uses Prism's Linux bridge %s.", name)
                return backend
            self.dll.prism_backend_free(backend)
        return None

    @property
    def backend_name(self) -> str:
        return ((self.dll.prism_backend_name(self.backend) or b"").decode("utf-8", "replace")
                if self.backend else "")

    def say(self, text: str, interrupt: bool = True) -> bool:
        if not text or not self.open_backend():
            return False
        if self.dll.prism_backend_output(self.backend, text.encode("utf-8"), interrupt) == 0:
            return True
        self.dll.prism_backend_free(self.backend)
        self.backend = None
        return False

    def stop(self) -> None:
        if self.backend:
            self.dll.prism_backend_stop(self.backend)

    def close(self) -> None:
        if self.backend:
            self.dll.prism_backend_free(self.backend)
            self.backend = None
        if self.context:
            self.dll.prism_shutdown(self.context)
            self.context = None


class Beacon:
    def __init__(self, wav: Path):
        self.wav = str(wav)
        self.playing = False
        self.retry_after = 0.0
        self.failed = False

    def pulse(self) -> None:
        now = time.monotonic()
        if now < self.retry_after:
            return
        try:
            winsound.PlaySound(self.wav, winsound.SND_ASYNC | winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            self.playing = True
            self.failed = False
        except RuntimeError:
            if not self.failed:
                logging.getLogger("mvcfc").info("Distance audio is unavailable.")
            self.failed = True
            self.retry_after = now + 2.0

    def stop(self) -> None:
        if self.playing:
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
            self.playing = False

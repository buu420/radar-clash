"""Prism backend selection on Windows and under Wine (Proton), with prism.dll faked.

The Windows modules are replaced by fakes, so these tests also run on Linux.
"""
import ctypes
import importlib.util
import logging
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

ORCA, SPEECH_DISPATCHER, SPIEL = 0x10AA1FC05A17F96C, 0xE3D6F895D949EBFE, 0x478B44F14AD3D89C
NAMES = {ORCA: b"Orca", SPEECH_DISPATCHER: b"Speech Dispatcher", SPIEL: b"Spiel"}


class FakeLibrary:
    """Accepts the argtypes and restype assignments win32.py makes."""

    def __getattr__(self, name):
        function = mock.Mock(name=name)
        setattr(self, name, function)
        return function


def load_win32():
    """Import a private copy of mvcfc_access.win32 with the Windows-only modules faked."""
    path = Path(__file__).resolve().parents[1] / "mvcfc_access" / "win32.py"
    spec = importlib.util.spec_from_file_location("radar_clash_win32_under_test", path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(ctypes, "WinDLL", lambda *args, **kwargs: FakeLibrary(), create=True), \
            mock.patch.dict(sys.modules, {"winsound": types.ModuleType("winsound")}):
        spec.loader.exec_module(module)
    return module


class FakePrism:
    """Stands in for prism.dll. Bridges in `working` start; the others are unsupported."""

    def __init__(self, working=(), best=True):
        self.working = set(working)
        self.best = best
        self.created, self.initialized, self.freed = [], [], []
        self.best_calls = 0
        self.handles = {}

    def bind(self):
        """Wrap each export in a plain function, which accepts the argtypes and restype ctypes sets."""
        library = types.SimpleNamespace()
        for name in ("prism_init", "prism_registry_create_best", "prism_registry_create",
                     "prism_backend_get_features", "prism_backend_initialize", "prism_backend_output",
                     "prism_backend_stop", "prism_backend_name", "prism_backend_free", "prism_shutdown"):
            setattr(library, name, lambda *args, _export=getattr(self, name): _export(*args))
        return library

    def prism_init(self, config):
        return 1

    def prism_shutdown(self, context):
        pass

    def prism_registry_create_best(self, context):
        self.best_calls += 1
        return 100 if self.best else None

    def prism_registry_create(self, context, backend_id):
        self.created.append(backend_id)
        if backend_id not in NAMES:
            return None
        handle = 200 + len(self.created)
        self.handles[handle] = backend_id
        return handle

    def prism_backend_get_features(self, backend):
        return 1 if self.handles.get(backend) in self.working else 0

    def prism_backend_initialize(self, backend):
        self.initialized.append(self.handles[backend])
        return 0

    def prism_backend_name(self, backend):
        return NAMES.get(self.handles.get(backend), b"SAPI 5")

    def prism_backend_output(self, backend, text, interrupt):
        return 0

    def prism_backend_stop(self, backend):
        return 0

    def prism_backend_free(self, backend):
        self.freed.append(self.handles.get(backend, backend))


class SpeechSelectionTests(unittest.TestCase):
    def setUp(self):
        self.win32 = load_win32()

    def speech(self, prism, wine):
        with mock.patch.object(self.win32.c, "CDLL", lambda *args, **kwargs: prism.bind()):
            return self.win32.Speech(Path("prism.dll"), wine=wine)

    def test_windows_keeps_prisms_own_choice(self):
        prism = FakePrism(working=(ORCA,))
        speech = self.speech(prism, wine=False)
        self.assertEqual(prism.best_calls, 1)
        self.assertEqual(prism.created, [])
        self.assertTrue(speech.say("Main Menu"))

    def test_wine_uses_the_orca_bridge_and_never_the_best_choice(self):
        prism = FakePrism(working=(ORCA, SPEECH_DISPATCHER))
        with self.assertLogs("mvcfc", logging.INFO) as logs:
            speech = self.speech(prism, wine=True)
        self.assertEqual(speech.backend_name, "Orca")
        self.assertEqual(prism.created, [ORCA])
        self.assertEqual(prism.initialized, [ORCA])
        self.assertEqual(prism.best_calls, 0)
        self.assertEqual(logs.output, ["INFO:mvcfc:Wine detected: speech uses Prism's Linux bridge Orca."])

    def test_wine_skips_an_unavailable_bridge_in_prisms_order(self):
        prism = FakePrism(working=(SPEECH_DISPATCHER,))
        speech = self.speech(prism, wine=True)
        self.assertEqual(speech.backend_name, "Speech Dispatcher")
        self.assertEqual(prism.created, [ORCA, SPEECH_DISPATCHER])
        self.assertEqual(prism.freed, [ORCA])
        self.assertEqual(prism.best_calls, 0)

    def test_wine_without_a_bridge_stays_silent_and_retries(self):
        prism = FakePrism(working=())
        with self.assertLogs("mvcfc", logging.INFO) as logs:
            speech = self.speech(prism, wine=True)
        self.assertIn("no Prism Linux bridge", logs.output[0])
        self.assertEqual(speech.backend_name, "")
        self.assertFalse(speech.say("Main Menu"))
        self.assertEqual(prism.best_calls, 0)
        self.assertEqual(prism.freed, [ORCA, SPEECH_DISPATCHER, SPIEL] * 2)
        prism.working.add(SPIEL)
        self.assertTrue(speech.say("Main Menu"))
        self.assertEqual(speech.backend_name, "Spiel")
        self.assertEqual(prism.best_calls, 0)

    def test_wine_is_detected_from_ntdll(self):
        wine_ntdll = types.SimpleNamespace(wine_get_version=object())
        with mock.patch.object(self.win32.c, "WinDLL", lambda *args, **kwargs: wine_ntdll, create=True):
            self.assertTrue(self.win32.running_under_wine())
        with mock.patch.object(self.win32.c, "WinDLL", lambda *args, **kwargs: types.SimpleNamespace(),
                               create=True):
            self.assertFalse(self.win32.running_under_wine())


if __name__ == "__main__":
    unittest.main()

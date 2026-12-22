# Radar Clash ASI bootstrap

Build from the source root with Visual Studio 2022 Build Tools, CMake, and CPython 3.12 headers.

~~~powershell
$pythonHeaders = py -3.12 -c "import sysconfig; print(sysconfig.get_path('include'))"
cmake -S native -B build/native -G "Visual Studio 17 2022" -A x64 "-DPYTHON312_INCLUDE_DIR=$pythonHeaders"
cmake --build build/native --config Release --target CollectionAccess
~~~

The x64 plug-in is at build/native/Release/CollectionAccess.asi. Install it under scripts next to the game's CollectionAccess folder. The x64 Ultimate ASI Loader's dinput8.dll belongs next to the game executable.

Use `build-native.ps1` from the project root to assemble the Windows payload. Pass the unpacked [Python 3.12.10 Windows x64 embeddable package](https://www.python.org/downloads/release/python-31210/) as `-EmbeddedPython`. Pass the x64 `dynamic/release/bin/prism.dll` from [Prism 0.18.3](https://github.com/ethindp/prism/releases/tag/v0.18.3), the x64 `dinput8.dll` from [Ultimate ASI Loader 9.7.4](https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/tag/v9.7.4), and their license files. Run the Python checks with `py -3.12 -m unittest discover -s tests`.

For the release ZIPs, use `LICENSES/prism/mpl-2.0.txt` from the Prism archive for `-PrismLicense`. Copy its `NOTICE` file and `LICENSES` directory into `CollectionAccess/licenses/Prism/` in the staged package. Use the same files for both the manual ZIP and the Amethyst package. Accessibility Mod Manager for Linux supplies the matching Proton bridges.

The bootstrap resolves its runtime from the game executable's directory. The files from the Python 3.12 x64 embeddable distribution go directly in CollectionAccess alongside the mvcfc_access package and mod assets. Include python312.zip and the runtime DLLs and PYD files. The bootstrap configures Python's search paths directly. It calls mvcfc_access.native_host.run on a worker thread and logs startup diagnostics in CollectionAccess/native-access.log.

## Smoke test

Build the fixture and pass it the unpacked Python 3.12 x64 embeddable distribution and the x64 dinput8.dll from Ultimate ASI Loader 9.7.4.

~~~powershell
cmake -S native -B build/native -DCOLLECTIONACCESS_BUILD_BOOTSTRAP_FIXTURE=ON
cmake --build build/native --config Release
.\native\tests\verify-bootstrap.ps1 `
    -Fixture .\build\native\Release\BootstrapFixture.exe `
    -Asi .\build\native\Release\CollectionAccess.asi `
    -Loader $loaderDll -Runtime $embeddableRuntime
~~~

The fixture uses the regular DirectInput import to load the proxy. It checks that Python starts in the same process on a worker thread, uses only the packaged paths, and leaves the host running when the entry point or runtime fails. The script reports the temporary test directory for reviewing the logs.

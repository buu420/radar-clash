cmake_minimum_required(VERSION 3.20)
project(CollectionAccessNative LANGUAGES CXX)

if(NOT WIN32 OR NOT MSVC OR NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "CollectionAccess requires an x64 Windows build with MSVC.")
endif()

set(PYTHON312_INCLUDE_DIR "" CACHE PATH "Directory containing the CPython 3.12 Python.h")
if(NOT EXISTS "${PYTHON312_INCLUDE_DIR}/Python.h")
    message(FATAL_ERROR "Set PYTHON312_INCLUDE_DIR to the CPython 3.12 include directory.")
endif()

add_library(CollectionAccess MODULE bootstrap.cpp)
set_target_properties(CollectionAccess PROPERTIES
    PREFIX ""
    SUFFIX ".asi"
    MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>"
)
target_compile_features(CollectionAccess PRIVATE cxx_std_17)
target_compile_definitions(CollectionAccess PRIVATE MS_NO_COREDLL WIN32_LEAN_AND_MEAN NOMINMAX)
target_compile_options(CollectionAccess PRIVATE /W4 /permissive-)
target_include_directories(CollectionAccess SYSTEM PRIVATE "${PYTHON312_INCLUDE_DIR}")

option(COLLECTIONACCESS_BUILD_BOOTSTRAP_FIXTURE "Build the DirectInput bootstrap fixture" OFF)
if(COLLECTIONACCESS_BUILD_BOOTSTRAP_FIXTURE)
    add_executable(BootstrapFixture tests/bootstrap_fixture.cpp)
    target_compile_features(BootstrapFixture PRIVATE cxx_std_17)
    target_compile_options(BootstrapFixture PRIVATE /W4 /permissive-)
    target_link_libraries(BootstrapFixture PRIVATE dinput8 dxguid)
endif()

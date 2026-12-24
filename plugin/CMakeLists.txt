# DAW Commit as a VST3 plug-in: audio passes through untouched; its
# window shows the app (dcm serve's page, ?view=plugin) in the system's web
# view. The engine (dcm, frozen by scripts/build_engine.py) goes inside the
# bundle, and the plug-in starts it when nothing answers on 127.0.0.1:8765.
#
#   uv run python scripts/build_engine.py
#   cmake -S plugin -B build/plugin -G Ninja -DCMAKE_BUILD_TYPE=Release
#   cmake --build build/plugin
#   ctest --test-dir build/plugin --output-on-failure    # unit tests + the SDK's validator

cmake_minimum_required(VERSION 3.25)

# Universal: Live on an Intel Mac (or under Rosetta) loads the x86_64 half.
# (-DCMAKE_OSX_ARCHITECTURES=arm64 for a quicker one-chip build.)
set(CMAKE_OSX_ARCHITECTURES "arm64;x86_64" CACHE STRING "macOS architectures")
if(NOT DEFINED ENV{MACOSX_DEPLOYMENT_TARGET})
    set(CMAKE_OSX_DEPLOYMENT_TARGET "11.0" CACHE STRING "macOS deployment target")
endif()

# The version, from the one place it is written (src/dawcommit/__init__.py).
file(STRINGS "${CMAKE_CURRENT_LIST_DIR}/../src/dawcommit/__init__.py" _dcm_version_line
     REGEX "^__version__ = \"[0-9.]+\"")
string(REGEX REPLACE "^__version__ = \"([0-9.]+)\".*" "\\1" DCM_VERSION_FROM_PY "${_dcm_version_line}")
if(NOT DCM_VERSION_FROM_PY)
    message(FATAL_ERROR "no __version__ in src/dawcommit/__init__.py")
endif()

project(DAWCommitPlugin VERSION ${DCM_VERSION_FROM_PY} LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(APPLE)
    enable_language(OBJCXX)
endif()

include(FetchContent)

# The SDK asks xcodebuild for Xcode's version, which a Mac with only the
# Command Line Tools doesn't have: their compiler is the same, so say so.
if(APPLE AND NOT DEFINED ENV{XCODE_VERSION})
    execute_process(COMMAND xcodebuild -version RESULT_VARIABLE _dcm_xcode OUTPUT_QUIET ERROR_QUIET)
    if(NOT _dcm_xcode EQUAL 0)
        set(ENV{XCODE_VERSION} 16.0)
        set(XCODE_VERSION 16.0 CACHE STRING "Xcode version (Command Line Tools)" FORCE)
    endif()
endif()

# The VST3 SDK (MIT since 3.8), only what a plug-in needs: no VSTGUI, no
# examples, and never a link into the system's plug-in folders (installing
# is the installer's job). The hosting examples give us the validator.
set(SMTG_ENABLE_VST3_PLUGIN_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SMTG_ENABLE_VST3_HOSTING_EXAMPLES ON CACHE BOOL "" FORCE)
set(SMTG_ENABLE_VSTGUI_SUPPORT OFF CACHE BOOL "" FORCE)
set(SMTG_CREATE_PLUGIN_LINK OFF CACHE BOOL "" FORCE)
set(SMTG_RUN_VST_VALIDATOR OFF CACHE BOOL "" FORCE)  # (ctest runs it)
FetchContent_Declare(vst3sdk
    GIT_REPOSITORY https://github.com/steinbergmedia/vst3sdk.git
    GIT_TAG v3.8.1_build_84
    GIT_SHALLOW TRUE
    GIT_SUBMODULES base cmake pluginterfaces public.sdk
)
# CHOC (ISC): the web view. Headers only.
FetchContent_Declare(choc
    GIT_REPOSITORY https://github.com/Tracktion/choc.git
    GIT_TAG 80dac825ed75fc0d44dfe5cf79439f7b5344cbb4
    SOURCE_SUBDIR none
)
# doctest (MIT): the unit tests.
FetchContent_Declare(doctest
    GIT_REPOSITORY https://github.com/doctest/doctest.git
    GIT_TAG v2.4.11
    GIT_SHALLOW TRUE
    SOURCE_SUBDIR none
)
FetchContent_MakeAvailable(vst3sdk choc doctest)
smtg_enable_vst3_sdk()

# The frozen engines to put in the bundle (scripts/build_engine.py makes
# them): on a Mac build/engine/arm64/dcm and build/engine/x86_64/dcm, on
# Windows build/engine/dcm.
set(DCM_ENGINES "${CMAKE_CURRENT_SOURCE_DIR}/../build/engine" CACHE PATH "the frozen dcm engines")

# --- the logic the tests cover, without the SDK's plug-in parts ---
add_library(dcm_core STATIC
    src/engine.cpp
    src/finder.cpp
    src/state.cpp
)
target_include_directories(dcm_core PUBLIC src ${choc_SOURCE_DIR})
if(WIN32)
    target_link_libraries(dcm_core PUBLIC ws2_32 shell32 bcrypt)
    target_compile_definitions(dcm_core PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN UNICODE _UNICODE)
endif()

# --- the plug-in ---
set(target DAWCommit)
set(plugin_sources
    src/entry.cpp
    src/processor.cpp
    src/controller.cpp
    src/editor.cpp
)
if(APPLE)
    list(APPEND plugin_sources src/platform_mac.mm)
elseif(WIN32)
    list(APPEND plugin_sources src/platform_win.cpp)
endif()

smtg_add_vst3plugin(${target} PACKAGE_NAME "DAW Commit" SOURCES_LIST ${plugin_sources})
target_link_libraries(${target} PRIVATE sdk dcm_core)
target_compile_definitions(${target} PRIVATE DCM_VERSION="${PROJECT_VERSION}")
if(APPLE)
    target_link_libraries(${target} PRIVATE "-framework WebKit" "-framework Cocoa")
    smtg_target_set_bundle(${target}
        BUNDLE_IDENTIFIER com.creekynanerlings.dawcommit.vst3
        COMPANY_NAME "Creeky Nanerlings Productions")
    # The SDK fills the bundle's Info.plist in only for Xcode builds: with
    # Ninja or Make its identifier and version were left empty. Set them
    # (and the template, a plug-in bundle rather than an app) for every
    # generator.
    string(TIMESTAMP DCM_YEAR "%Y")
    set_target_properties(${target} PROPERTIES
        MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/mac/Info.plist.in"
        MACOSX_BUNDLE_GUI_IDENTIFIER com.creekynanerlings.dawcommit.vst3
        MACOSX_BUNDLE_BUNDLE_NAME "DAW Commit"
        MACOSX_BUNDLE_BUNDLE_VERSION "${PROJECT_VERSION}"
        MACOSX_BUNDLE_SHORT_VERSION_STRING "${PROJECT_VERSION}"
        MACOSX_BUNDLE_LONG_VERSION_STRING "${PROJECT_VERSION}"
        MACOSX_BUNDLE_INFO_STRING "DAW Commit ${PROJECT_VERSION}"
        MACOSX_BUNDLE_COPYRIGHT "© ${DCM_YEAR} Creeky Nanerlings Productions")
elseif(WIN32)
    target_link_libraries(${target} PRIVATE ole32 shell32 user32 uuid)
endif()

# The engines go in the bundle's Resources/engine (on a Mac one folder per
# chip, engine/arm64 and engine/x86_64); then the bundle is signed
# again (ad hoc) so macOS takes it as one. A target of its own that runs on
# every build: as a post-build step it only ran when the plug-in relinked, so
# a rebuilt engine didn't reach the bundle.
get_target_property(DCM_PACKAGE ${target} SMTG_PLUGIN_PACKAGE_PATH)
set(DCM_BUNDLE_STEPS COMMAND ${CMAKE_COMMAND} -E rm -rf "${DCM_PACKAGE}/Contents/Resources/engine")
if(APPLE)
    foreach(arch arm64 x86_64)
        if(EXISTS "${DCM_ENGINES}/${arch}/dcm")
            list(APPEND DCM_BUNDLE_STEPS COMMAND ${CMAKE_COMMAND} -E copy_directory
                 "${DCM_ENGINES}/${arch}/dcm" "${DCM_PACKAGE}/Contents/Resources/engine/${arch}")
        else()
            message(WARNING "No ${arch} engine at ${DCM_ENGINES}/${arch}/dcm: run scripts/build_engine.py --arch ${arch} first (Macs with that chip then look for dcm elsewhere)")
        endif()
    endforeach()
elseif(EXISTS "${DCM_ENGINES}/dcm")
    list(APPEND DCM_BUNDLE_STEPS COMMAND ${CMAKE_COMMAND} -E copy_directory
         "${DCM_ENGINES}/dcm" "${DCM_PACKAGE}/Contents/Resources/engine")
else()
    message(WARNING "No engine at ${DCM_ENGINES}/dcm: run scripts/build_engine.py first (the plug-in then looks for dcm on its own)")
endif()
if(APPLE)
    list(APPEND DCM_BUNDLE_STEPS COMMAND codesign --force --deep --sign - "${DCM_PACKAGE}")
endif()
if(DCM_BUNDLE_STEPS)
    add_custom_target(dcm_bundle ALL ${DCM_BUNDLE_STEPS}
        DEPENDS ${target}
        COMMENT "Putting the engine in the bundle and signing it")
endif()

# --- tests ---
enable_testing()
add_executable(dcm_tests tests/tests.cpp tests/processor_tests.cpp src/processor.cpp
    ${vst3sdk_SOURCE_DIR}/public.sdk/source/common/memorystream.cpp)
target_include_directories(dcm_tests PRIVATE ${doctest_SOURCE_DIR}/doctest)
target_link_libraries(dcm_tests PRIVATE dcm_core sdk sdk_hosting)
if(APPLE)
    target_link_libraries(dcm_tests PRIVATE "-framework CoreFoundation")
endif()
add_test(NAME unit COMMAND dcm_tests)
if(TARGET validator)
    add_test(NAME validator COMMAND validator "${DCM_PACKAGE}")
endif()

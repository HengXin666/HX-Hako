# hx-hako: the Qt Quick GUI for HX-Hako. It runs `hako <cmd> --json` (docs/cli-json.md) and shows the result.
cmake_minimum_required(VERSION 3.21)
project(hx-hako-gui VERSION 0.2.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_AUTOMOC ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()

find_package(Qt6 6.8 REQUIRED COMPONENTS Core Gui Qml Quick QuickControls2)
qt_standard_project_setup(REQUIRES 6.8)

# HX-UI-Qt lives next to HX-Hako under the same GitHub owner: derive its URL from this repo's origin,
# so no owner name is written here. CI passes -DHXUI_GIT. Local checkout: -DFETCHCONTENT_SOURCE_DIR_HXUIQT=...
set(_hxui_default "")
find_package(Git QUIET)
if(GIT_FOUND)
    execute_process(COMMAND ${GIT_EXECUTABLE} remote get-url origin
        WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}/..
        OUTPUT_VARIABLE _origin OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET RESULT_VARIABLE _rc)
    if(_rc EQUAL 0 AND _origin MATCHES "HX-Hako")
        string(REPLACE "HX-Hako" "HX-UI-Qt" _hxui_default "${_origin}")
    endif()
endif()
set(HXUI_GIT "${_hxui_default}" CACHE STRING "git URL of HX-UI-Qt (default: origin with HX-Hako -> HX-UI-Qt)")
if(HXUI_GIT STREQUAL "" AND NOT FETCHCONTENT_SOURCE_DIR_HXUIQT)
    message(FATAL_ERROR "cannot derive the HX-UI-Qt URL from git origin; pass -DHXUI_GIT=<url>")
endif()

# GitHub owner for the self-updater, from the same URL; empty hides the updater
set(_owner "")
if(HXUI_GIT MATCHES "[:/]([^/:]+)/HX-UI-Qt(\\.git)?$")
    set(_owner "${CMAKE_MATCH_1}")
endif()
set(HAKO_GH_OWNER "${_owner}" CACHE STRING "GitHub owner of HX-Hako releases (updater)")

include(FetchContent)
# TODO(pin): HX-UI-Qt 0.25.0 (modern UI, HX-UI-Qt#60) is not tagged yet: pinned to the feat/modern-ui commit;
# bump to the release tag (and GIT_SHALLOW TRUE) before merge.
FetchContent_Declare(HxUiQt
    GIT_REPOSITORY ${HXUI_GIT}
    GIT_TAG        f9fa25518d250596bcd6c1f93836908fa0960f3a
    GIT_SHALLOW    FALSE)
FetchContent_MakeAvailable(HxUiQt)

configure_file(src/hako_version.h.in ${CMAKE_CURRENT_BINARY_DIR}/generated/hako_version.h @ONLY)

# The CLI client, without QML engine: the app and the tests link it.
add_library(hako_client STATIC src/hakoclient.cpp src/hakoclient.h)
target_include_directories(hako_client PUBLIC src)
target_link_libraries(hako_client PUBLIC Qt6::Core)
target_compile_options(hako_client PRIVATE -Wall -Wextra)
# dev builds fall back to the source tree's python package
target_compile_definitions(hako_client PRIVATE HAKO_SOURCE_PY="${CMAKE_CURRENT_SOURCE_DIR}/..")

qt_add_executable(hx-hako src/main.cpp src/shooter.cpp src/shooter.h)
target_include_directories(hx-hako PRIVATE ${CMAKE_CURRENT_BINARY_DIR}/generated)
target_compile_options(hx-hako PRIVATE -Wall -Wextra)

file(GLOB HAKO_QML CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/qml/*.qml ${CMAKE_CURRENT_SOURCE_DIR}/qml/*.js)
list(SORT HAKO_QML)
foreach(f ${HAKO_QML})
    get_filename_component(n ${f} NAME)
    set_source_files_properties(${f} PROPERTIES QT_RESOURCE_ALIAS ${n})
endforeach()
qt_add_qml_module(hx-hako
    URI HxHako
    VERSION 1.0
    QML_FILES ${HAKO_QML}
)
target_link_libraries(hx-hako PRIVATE hako_client Qt6::Quick Qt6::QuickControls2)
hxui_link(hx-hako)
qt_add_resources(hx-hako "app_icons" PREFIX "/icons" BASE assets FILES assets/hx-hako.png)

install(TARGETS hx-hako RUNTIME DESTINATION bin)
install(FILES packaging/hx-hako.desktop DESTINATION share/applications)
install(FILES assets/hx-hako.png DESTINATION share/icons/hicolor/256x256/apps)

option(HAKO_GUI_TESTS "build unit tests (ctest)" ON)
if(HAKO_GUI_TESTS)
    find_package(Qt6 6.8 REQUIRED COMPONENTS Test)
    enable_testing()
    add_executable(test_hakoclient tests/test_hakoclient.cpp)
    target_link_libraries(test_hakoclient PRIVATE hako_client Qt6::Test)
    target_compile_definitions(test_hakoclient PRIVATE HAKO_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures")
    add_test(NAME hakoclient COMMAND test_hakoclient)
    set_tests_properties(hakoclient PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen")
endif()

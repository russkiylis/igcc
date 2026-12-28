# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.22)
project(QmlControlsProbe LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 6.8.2 EXACT REQUIRED COMPONENTS Core Gui Qml Quick)
qt_policy(SET QTP0001 NEW)
file(GLOB inputs RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}" "*.qml")
list(SORT inputs)
qt_add_executable(probe probe.cpp)
qt_add_qml_module(probe
    URI Igcc.Controls
    VERSION 1.0
    RESOURCE_PREFIX /qt/qml
    NO_LINT
    QML_FILES ${inputs})
target_link_libraries(probe PRIVATE Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick)

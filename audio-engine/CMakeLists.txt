cmake_minimum_required(VERSION 3.22)
project(voicer_audio VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

enable_testing()

# Third-party compilation units (isolated warning flags)
add_library(voicer_third_party STATIC
    src/miniaudio_impl.cpp
    third_party/rubberband/single/RubberBandSingle.cpp
)
target_include_directories(voicer_third_party PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/third_party/miniaudio
    ${CMAKE_CURRENT_SOURCE_DIR}/third_party/rubberband
    ${CMAKE_CURRENT_SOURCE_DIR}/third_party/json/single_include
)
target_compile_definitions(voicer_third_party PUBLIC NOMINMAX _USE_MATH_DEFINES WIN32_LEAN_AND_MEAN)
if(MSVC)
    target_compile_options(voicer_third_party PRIVATE /W0 /EHsc)
endif()

# Core DSP, analysis, calibration, and transport library
add_library(voicer_core STATIC
    src/input_analyzer.cpp
    src/calibration.cpp
    src/dsp_rack.cpp
    src/host.cpp
)
target_include_directories(voicer_core PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/src
)
target_link_libraries(voicer_core PUBLIC voicer_third_party ws2_32 mf mfplat mfreadwrite mfuuid ole32)
if(MSVC)
    target_compile_options(voicer_core PRIVATE /W4 /EHsc)
endif()

# Standalone native audio & DSP host executable
add_executable(voicer-audio src/main.cpp)
target_link_libraries(voicer-audio PRIVATE voicer_core)
if(MSVC)
    target_compile_options(voicer-audio PRIVATE /W4 /EHsc)
endif()

# C++ Unit Tests
add_executable(voicer_audio_tests tests/test_main.cpp)
target_link_libraries(voicer_audio_tests PRIVATE voicer_core)
get_filename_component(VOICER_ROOT_ABS "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
target_compile_definitions(voicer_audio_tests PRIVATE VOICER_ROOT_DIR="${VOICER_ROOT_ABS}")
if(MSVC)
    target_compile_options(voicer_audio_tests PRIVATE /W4 /EHsc)
endif()
add_test(NAME voicer_audio_tests COMMAND voicer_audio_tests)

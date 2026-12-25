cmake_minimum_required(VERSION 3.12)
include(pico_sdk_import.cmake)
project($Jetson_RP2040)

include_directories(${PROJECT_SOURCE_DIR}/inc)

pico_sdk_init()

set(SRC_LIST main.c src/management.c src/transfer.c vendor/sha256.c src/jetson.c src/startup_clocks.c src/ram_entry.c)
add_executable(Jetson_RP2040 ${SRC_LIST})
target_include_directories(Jetson_RP2040 PRIVATE vendor)
target_compile_options(Jetson_RP2040 PRIVATE -fstack-usage)

# Run the application from SRAM and allow about 4 ms for the 12 MHz crystal.
pico_set_binary_type(Jetson_RP2040 copy_to_ram)
target_compile_definitions(Jetson_RP2040 PRIVATE PICO_XOSC_STARTUP_DELAY_MULTIPLIER=4)
target_link_libraries(Jetson_RP2040 "-Wl,--wrap=clocks_init")

# CRT0 supplies a weak runtime_init, so --wrap cannot redirect this call.
set_source_files_properties("${PICO_SDK_PATH}/src/rp2_common/pico_runtime/runtime.c"
    PROPERTIES COMPILE_DEFINITIONS "runtime_init=j401_sdk_runtime_init")

# Use the uncached, non-allocating RP2040 alias for startup copies.
set(J401_LINKER_SCRIPT "${CMAKE_CURRENT_BINARY_DIR}/j401.ld")
file(WRITE "${J401_LINKER_SCRIPT}"
    "INCLUDE \"${PICO_SDK_PATH}/src/rp2_common/pico_standard_link/memmap_copy_to_ram.ld\"\n"
    "__ram_text_source__ = LOADADDR(.text) + 0x03000000;\n"
    "__etext = LOADADDR(.data) + 0x03000000;\n"
    "__scratch_x_source__ = LOADADDR(.scratch_x) + 0x03000000;\n")
pico_set_linker_script(Jetson_RP2040 "${J401_LINKER_SCRIPT}")

target_link_libraries(Jetson_RP2040
		pico_stdlib
		hardware_adc
        hardware_i2c
	)

add_definitions(-DPICO_DEFAULT_UART=1
				-DPICO_DEFAULT_UART_RX_PIN=5
				-DPICO_DEFAULT_UART_TX_PIN=4)

pico_add_extra_outputs(Jetson_RP2040)

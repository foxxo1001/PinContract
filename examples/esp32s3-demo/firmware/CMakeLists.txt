cmake_minimum_required(VERSION 3.16)

# 本样板目标芯片固定为 ESP32-S3（idf.py build / set-target 由此决定）。
set(IDF_TARGET esp32s3)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(esp32s3_demo)

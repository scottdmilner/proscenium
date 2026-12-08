# A stand-in for a compiled module's CMake project, for tests/bpy_free/test_native_build.py, which copies it into
# tmp_path and writes its two sources, part_a.cpp and part_b.cpp. It needs no compiler: each source "compiles" to its
# own object, a copy, and the objects "link" into the module _demo.so, their concatenation. Ninja decides what to
# rerun by modification time, as it does for a C++ module, so a test can see which objects a build remade.
cmake_minimum_required(VERSION 3.20)
project(demo NONE)

set(concat ${CMAKE_CURRENT_SOURCE_DIR}/concat.cmake)
set(objects "")
foreach(part IN ITEMS part_a part_b)
  set(source ${CMAKE_CURRENT_SOURCE_DIR}/${part}.cpp)
  set(object ${CMAKE_CURRENT_BINARY_DIR}/${part}.o)
  add_custom_command(
    OUTPUT ${object}
    COMMAND ${CMAKE_COMMAND} -DOUTPUT=${object} -DINPUTS=${source} -P ${concat}
    DEPENDS ${source} ${concat}
    VERBATIM
  )
  list(APPEND objects ${object})
endforeach()

set(module ${CMAKE_CURRENT_BINARY_DIR}/_demo.so)
list(JOIN objects "," inputs)
add_custom_command(
  OUTPUT ${module}
  COMMAND ${CMAKE_COMMAND} -DOUTPUT=${module} -DINPUTS=${inputs} -P ${concat}
  DEPENDS ${objects} ${concat}
  VERBATIM
)
add_custom_target(demo ALL DEPENDS ${module})
install(FILES ${module} DESTINATION .)

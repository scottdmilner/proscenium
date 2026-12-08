# The demo project's compiler and linker (CMakeLists.txt): writes OUTPUT afresh, so that it's newer than its inputs, as
# the concatenation of the files INPUTS names, separated by commas.
string(REPLACE "," ";" inputs "${INPUTS}")
file(WRITE "${OUTPUT}" "")
foreach(input IN LISTS inputs)
  file(READ "${input}" content)
  file(APPEND "${OUTPUT}" "${content}")
endforeach()

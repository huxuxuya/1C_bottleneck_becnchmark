set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR AMD64)
set(CMAKE_TRY_COMPILE_CONFIGURATION Release)

set(CMAKE_C_COMPILER clang-19)
set(CMAKE_CXX_COMPILER clang++-19)
set(CMAKE_LINKER lld-link-19)
set(CMAKE_AR llvm-ar-19)
set(CMAKE_RC_COMPILER llvm-rc-19)

set(XWIN_DIR "/opt/xwin")
set(XWIN_INCLUDES "-isystem ${XWIN_DIR}/crt/include -isystem ${XWIN_DIR}/sdk/include/ucrt -isystem ${XWIN_DIR}/sdk/include/um -isystem ${XWIN_DIR}/sdk/include/shared")
set(XWIN_LIBS "-fuse-ld=lld-link -Wl,/libpath:${XWIN_DIR}/crt/lib/x86_64 -Wl,/libpath:${XWIN_DIR}/sdk/lib/ucrt/x86_64 -Wl,/libpath:${XWIN_DIR}/sdk/lib/um/x86_64")

set(CMAKE_C_FLAGS_INIT "--target=x86_64-pc-windows-msvc -DNOMINMAX -D_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH ${XWIN_INCLUDES}")
set(CMAKE_CXX_FLAGS_INIT "--target=x86_64-pc-windows-msvc -DNOMINMAX -D_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH ${XWIN_INCLUDES}")
set(CMAKE_EXE_LINKER_FLAGS_INIT "${XWIN_LIBS}")
set(CMAKE_SHARED_LINKER_FLAGS_INIT "${XWIN_LIBS}")

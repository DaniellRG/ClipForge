"""Environment for programs the packaged Linux app starts (FFmpeg, ffprobe, the installer…).

PyInstaller's bootloader prepends the bundle's folder to LD_LIBRARY_PATH so the app finds its own libraries,
and every child process inherits it. The distro's ffprobe then loaded libraries built on Ubuntu instead of its
own and failed on Arch ("libxml2.so.2: cannot open shared object file"). The dynamic loader of this process
read LD_LIBRARY_PATH when it started, so putting the original value back only changes what children see.
"""
import os
import sys


def restore_system_library_path(env=os.environ, frozen=getattr(sys, "frozen", False), linux=sys.platform.startswith("linux")):
    if not (frozen and linux):
        return
    original = env.pop("LD_LIBRARY_PATH_ORIG", None)
    if original:
        env["LD_LIBRARY_PATH"] = original
    else:
        env.pop("LD_LIBRARY_PATH", None)

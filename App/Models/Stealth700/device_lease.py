# SPDX-License-Identifier: GPL-3.0-only
"""Windows named mutex: released by the OS on process exit, no stale lock file."""
import ctypes as C
from ctypes import wintypes as W
class DeviceLease:
    NAME=r'Local\TurtleBeach.Stealth700Gen3.VoiceStudio.Device'
    def __init__(self):
        self.handle=None
        api=C.WinDLL('kernel32',use_last_error=True)
        api.CreateMutexW.argtypes=[C.c_void_p,W.BOOL,W.LPCWSTR];api.CreateMutexW.restype=W.HANDLE
        api.CloseHandle.argtypes=[W.HANDLE];api.CloseHandle.restype=W.BOOL
        self.api=api
        handle=api.CreateMutexW(None,False,self.NAME)
        if not handle:raise C.WinError(C.get_last_error())
        if C.get_last_error()==183:
            api.CloseHandle(handle)
            raise RuntimeError('Another Voice Studio operation is running. Wait for it to finish.')
        self.handle=handle
    def close(self):
        if self.handle:self.api.CloseHandle(self.handle);self.handle=None
class LibraryLease(DeviceLease):
    NAME=r'Local\TurtleBeach.Stealth700Gen3.VoiceStudio.Library'

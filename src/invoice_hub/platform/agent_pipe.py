"""Windows current-user-only pipes, with an explicit protected SID DACL.

Imported only on Windows. No TCP or permissive named-pipe fallback exists.
"""
from __future__ import annotations

import ctypes
import hashlib
import threading
from ctypes import wintypes as W
from pathlib import Path


def _api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    adv.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, ctypes.POINTER(W.HANDLE)]
    adv.GetTokenInformation.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD)]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.LPWSTR)]
    adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [W.LPCWSTR, W.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    return kernel, adv


def _process_sid(process) -> str:
    kernel, adv = _api()
    token, size = W.HANDLE(), W.DWORD()
    if not adv.OpenProcessToken(process, 8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        adv.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if not adv.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        text = W.LPWSTR()
        if not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return text.value
        finally:
            kernel.LocalFree(text)
    finally:
        kernel.CloseHandle(token)


def current_sid() -> str:
    kernel, _ = _api()
    return _process_sid(kernel.GetCurrentProcess())


def verify_peer(connection, *, server: bool) -> None:
    kernel, _ = _api()
    function = kernel.GetNamedPipeServerProcessId if server else kernel.GetNamedPipeClientProcessId
    function.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
    pid = W.DWORD()
    if not function(connection.fileno(), ctypes.byref(pid)):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    kernel.OpenProcess.restype = W.HANDLE
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if _process_sid(process) != current_sid():
            raise OSError("pipe peer SID mismatch")
    finally:
        kernel.CloseHandle(process)


def _descriptor():
    _, adv = _api()
    descriptor = ctypes.c_void_p()
    # Protected DACL: no inherited Everyone/Users ACEs, only this user's SID.
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"D:P(A;;GA;;;{current_sid()})", 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return descriptor


def restrict_path(path: Path) -> None:
    kernel, adv = _api()
    adv.SetFileSecurityW.argtypes = [W.LPCWSTR, W.DWORD, ctypes.c_void_p]
    descriptor = _descriptor()
    try:
        if not adv.SetFileSecurityW(str(path), 0x80000004, descriptor):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree(descriptor)


def address(root: Path) -> str:
    identity = hashlib.sha256((current_sid() + str(root)).encode()).hexdigest()[:32]
    return "\\\\.\\pipe\\InvoiceHub.agent." + identity


def cancel_io(handle: int) -> None:
    """Cancel pending overlapped I/O on a Windows handle from any thread."""
    kernel, _ = _api()
    kernel.CancelIoEx.argtypes = [W.HANDLE, ctypes.c_void_p]
    kernel.CancelIoEx.restype = W.BOOL
    kernel.CancelIoEx(handle, None)


class PipeListener:
    def __init__(self, root: Path):
        import _winapi

        self.address = address(root)
        self.closed = False
        self.first = True
        self._active_accept = False
        self.guard = threading.Lock()
        # Manual-reset close event avoids the CancelIoEx race before ConnectNamedPipe
        # and wakes WaitForMultipleObjects immediately during AgentGateway.close().
        self._close_event = _winapi.CreateEvent(None, True, False, None)
        self._handles: list[int] = []
        try:
            # Reserve the first protected instance before startup is reported ready.
            self._handles.append(self._create())
        except BaseException:
            _winapi.CloseHandle(self._close_event)
            self._close_event = None
            raise

    def _create(self):
        class Attributes(ctypes.Structure):
            _fields_ = [("nLength", W.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", W.BOOL)]

        kernel, _ = _api()
        kernel.CreateNamedPipeW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, W.DWORD, ctypes.POINTER(Attributes)]
        kernel.CreateNamedPipeW.restype = W.HANDLE
        descriptor = _descriptor()
        try:
            attrs = Attributes(ctypes.sizeof(Attributes), descriptor, False)
            # Duplex + overlapped; first instance rejects a pre-existing pipe, and
            # PIPE_REJECT_REMOTE_CLIENTS prevents network access even with a token.
            handle = kernel.CreateNamedPipeW(self.address, 3 | 0x40000000 | (0x80000 if self.first else 0),
                                             4 | 2 | 8, 16, 65536, 65536, 1000, ctypes.byref(attrs))
            if handle == W.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.LocalFree(descriptor)
        self.first = False
        return handle

    def accept(self):
        import _winapi
        from multiprocessing.connection import PipeConnection

        with self.guard:
            if self.closed or self._close_event is None:
                raise OSError("closed")
            handle = self._handles.pop(0) if self._handles else self._create()
            close_event = self._close_event
            self._active_accept = True
        try:
            try:
                overlap = _winapi.ConnectNamedPipe(handle, overlapped=True)
            except OSError as exc:
                if exc.winerror != _winapi.ERROR_NO_DATA:
                    raise
                overlap = None
            if overlap is not None:
                res = _winapi.WaitForMultipleObjects(
                    [overlap.event, close_event],
                    False,
                    _winapi.INFINITE,
                )
                if res != _winapi.WAIT_OBJECT_0:
                    overlap.cancel()
                    try:
                        overlap.GetOverlappedResult(True)
                    except OSError:
                        pass
                    raise OSError("closed")
                # Overlapped.GetOverlappedResult returns (bytes, err) without raising
                # on ERROR_OPERATION_ABORTED; never wrap an aborted handle as connected.
                _, err = overlap.GetOverlappedResult(True)
                if err != 0:
                    raise OSError(f"pipe accept failed with winerror {err}")
            with self.guard:
                if self.closed:
                    raise OSError("closed")
                if not self._handles:
                    try:
                        self._handles.append(self._create())
                    except OSError:
                        pass
            return PipeConnection(handle)
        except BaseException:
            _winapi.CloseHandle(handle)
            raise
        finally:
            event_to_close = None
            with self.guard:
                self._active_accept = False
                if self.closed and self._close_event is not None:
                    event_to_close = self._close_event
                    self._close_event = None
            if event_to_close is not None:
                _winapi.CloseHandle(event_to_close)

    def close(self):
        import _winapi

        handles_to_close: list[int] = []
        event_to_close = None
        with self.guard:
            self.closed = True
            handles_to_close = self._handles[:]
            self._handles.clear()
            if self._close_event is not None:
                _winapi.SetEvent(self._close_event)
                if not self._active_accept:
                    event_to_close = self._close_event
                    self._close_event = None
        for handle in handles_to_close:
            _winapi.CloseHandle(handle)
        if event_to_close is not None:
            _winapi.CloseHandle(event_to_close)

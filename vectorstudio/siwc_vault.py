"""Windows user-bound DPAPI vault for an opt-in personal SIWC registration.

No plaintext fallback. Only the current Windows user can normally decrypt
the stored blob. The runtime must serialize all credential mutation.
"""
import ctypes
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from ctypes import wintypes

MAX_BYTES=256*1024

class Blob(ctypes.Structure):
    _fields_=[("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_ubyte))]

def crypt(data,*,decrypt=False):
    if os.name!="nt":raise RuntimeError("Persistent sign-in is currently Windows only")
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES:raise ValueError("Invalid credential size")
    dll=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    src=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
    func=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    func.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    func.restype=wintypes.BOOL
    try:
        if not func(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)):
            raise RuntimeError("Windows credential protection failed")
        if not 0<out.cbData<=MAX_BYTES:raise ValueError("Protected credential exceeds size limit")
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.memset(buf,0,len(data))
        if out.pbData:
            ctypes.memset(out.pbData,0,out.cbData)
            kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))

class Vault:
    def __init__(self,registration,*,protect=crypt):
        self.path=Path(registration).with_suffix(".dpapi")
        self.lock_path=self.path.with_suffix(".lock")
        self.protect=protect
    @contextmanager
    def locked(self):
        # Windows native file lock; never block indefinitely or race a refresh.
        if os.name!="nt":raise RuntimeError("Persistent sign-in is currently Windows only")
        import msvcrt
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.lock_path.open("a+b") as stream:
            stream.seek(0,2)
            if stream.tell()==0:stream.write(b"\0");stream.flush()
            stream.seek(0)
            try:msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:raise RuntimeError("Another VectorStudio session is managing sign-in") from exc
            try:yield
            finally:
                stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
    def read(self):
        if not self.path.exists():return None
        if self.path.is_symlink() or self.path.stat().st_size>MAX_BYTES:raise ValueError("Invalid protected credential file")
        data=self.protect(self.path.read_bytes(),decrypt=True)
        record=json.loads(data)
        if not isinstance(record,dict):raise ValueError("Invalid protected credential record")
        return record
    def write(self,record):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        raw=json.dumps(record,ensure_ascii=True,allow_nan=False).encode("utf-8")
        data=self.protect(raw,decrypt=False)
        if len(data)>MAX_BYTES:raise ValueError("Protected credential exceeds limit")
        with tempfile.TemporaryDirectory(dir=self.path.parent,prefix=".vs-vault-") as folder:
            p=Path(folder)/"vault.bin";p.write_bytes(data)
            os.chmod(p,stat.S_IRUSR|stat.S_IWUSR)
            os.replace(p,self.path)
    def clear(self):
        self.path.unlink(missing_ok=True)

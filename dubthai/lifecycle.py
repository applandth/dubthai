"""Nothing of DubThai keeps running after it closes.

* Job objects: every process DubThai starts (dubbing engine, voice / voice-removal helpers, the translator,
  the Chrome window it opened) belongs to a Windows "job" that Windows itself kills when its owner ends -
  even if the owner crashes or is killed from Task Manager.
* Leftovers from an earlier session (e.g. after a power cut) are found by their exact command line (our own
  folder, our own scripts / Chrome profile) and closed by PID when the app starts. Nothing else is touched."""
import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes

NO_WINDOW = 0x08000000
_jobs = []  # keep the handles open for the life of the process (closing one = killing its processes)

if sys.platform == "win32":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class _IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class _Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("Basic", _Basic), ("Io", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]


def new_job():
    """A job whose processes all die when the last handle to it closes (= when this process ends)."""
    if sys.platform != "win32":
        return None
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _Extended()
    info.Basic.LimitFlags = 0x2000 | 0x800  # KILL_ON_JOB_CLOSE | BREAKAWAY_OK
    if not _k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        _k32.CloseHandle(job)
        return None
    _jobs.append(job)
    return job


def assign(job, pid):
    """Put a process (and everything it starts from now on) into the job."""
    if not job:
        return False
    h = _k32.OpenProcess(0x0100 | 0x0001, False, int(pid))  # SET_QUOTA | TERMINATE
    if not h:
        return False
    try:
        return bool(_k32.AssignProcessToJobObject(job, h))
    finally:
        _k32.CloseHandle(h)


def children_die_with_me():
    """Everything this process starts from now on ends when it ends (crash and Task Manager included)."""
    job = new_job()
    if job:
        assign(job, os.getpid())
    return job


def pid_alive(pid):
    if not pid or sys.platform != "win32":
        return False
    h = _k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
    finally:
        _k32.CloseHandle(h)


def kill_tree(pid):
    """End one process we started (exact PID) and its children."""
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)


def leftovers(root):
    """DubThai processes still running from an earlier session: our engine / helpers / Chrome profile."""
    root = os.path.normcase(os.path.abspath(root))
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine } | "
          "Select-Object ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=20,
                             creationflags=NO_WINDOW).stdout
        procs = json.loads(out.decode("utf-8", errors="replace") or "[]")
    except Exception:
        return []
    if isinstance(procs, dict):
        procs = [procs]
    mine = {os.getpid(), os.getppid()}
    markers = [os.path.join(root, "run.py"), os.path.join(root, "dubthai", "helpers"),
               os.path.join(root, "browser_profile", "chrome")]
    found = []
    for p in procs:
        cmd = os.path.normcase(p.get("CommandLine") or "")
        if p.get("ProcessId") in mine:
            continue
        if any(m in cmd for m in markers) or (root in cmd and "multiprocessing" in cmd):
            found.append(p)
    # only the top of each tree (killing it with /T takes its children)
    pids = {p["ProcessId"] for p in found}
    return [p for p in found if p.get("ParentProcessId") not in pids]


def exit_with_parent(on_exit=None):
    """End this helper as soon as the DubThai process that started it is gone (crash / killed included)."""
    import ctypes
    import threading
    import time

    pid = int(os.environ.get("DUBTHAI_PARENT_PID") or 0)
    if not pid or sys.platform != "win32":
        return
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        return

    def watch():
        k32.WaitForSingleObject(h, 0xFFFFFFFF)
        time.sleep(0.2)
        if on_exit is not None:
            try:
                on_exit()  # e.g. close the Chrome window we opened
            except Exception:
                pass
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def clean_leftovers(root, log=print):
    found = leftovers(root)
    for p in found:
        kill_tree(p["ProcessId"])
    if found:
        log(f"[cleanup] ปิดโปรแกรมที่ค้างจากครั้งก่อน {len(found)} ตัว")
    return len(found)

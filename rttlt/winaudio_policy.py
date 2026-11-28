"""Per-app audio output device via the (undocumented) Windows AudioPolicyConfig WinRT factory.
Same mechanism Windows Settings > Volume mixer and EarTrumpet use. Passing device_id=None resets to "Default"."""
import ctypes
from ctypes import wintypes

IID_FACTORY_21H2 = "{ab3d4648-e242-459f-b02f-541c70306324}"  # Windows 10 21H2+ / Windows 11
IID_FACTORY_OLD = "{2a59116d-6c4f-45e0-a74f-707e3fef9258}"
CLASS = "Windows.Media.Internal.AudioPolicyConfig"
SET_PERSISTED_INDEX = 25  # 6 IInspectable slots + 19 methods before SetPersistedDefaultAudioEndpoint
GET_PERSISTED_INDEX = 26
MMDEVAPI_TOKEN = r"\\?\SWD#MMDEVAPI#"
RENDER_GUID = "#{e6327cad-dcec-4949-ae8a-991e976a79d2}"

combase = ctypes.windll.combase
combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
combase.WindowsGetStringRawBuffer.restype = wintypes.LPCWSTR
combase.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.UINT)]


class GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


def _guid(s):
    g = GUID()
    ctypes.oledll.ole32.CLSIDFromString(s, ctypes.byref(g))
    return g


def _hstring(s):
    h = ctypes.c_void_p()
    if s:
        combase.WindowsCreateString(s, len(s), ctypes.byref(h))
    return h


_factory = None


def _get_factory():
    global _factory
    if _factory is not None:
        return _factory
    combase.RoInitialize(1)  # multithreaded; harmless if already initialized
    cls = _hstring(CLASS)
    ptr = ctypes.c_void_p()
    for iid in (IID_FACTORY_21H2, IID_FACTORY_OLD):
        hr = combase.RoGetActivationFactory(cls, ctypes.byref(_guid(iid)), ctypes.byref(ptr))
        if hr == 0 and ptr.value:
            _factory = ptr
            return ptr
    raise OSError(f"AudioPolicyConfig factory not available (hr=0x{hr & 0xFFFFFFFF:08x})")


def _method(index, *argtypes):
    f = _get_factory()
    vtbl = ctypes.cast(f, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index]), f


def endpoint_id_to_policy(mmdevice_id):
    """'{0.0.0.00000000}.{guid}' -> the form the policy API expects."""
    return f"{MMDEVAPI_TOKEN}{mmdevice_id}{RENDER_GUID}"


def set_app_output(pid, mmdevice_id=None):
    """Route process `pid` (and future runs of the same exe) to mmdevice_id; None = back to Default."""
    fn, f = _method(SET_PERSISTED_INDEX, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
    h = _hstring(endpoint_id_to_policy(mmdevice_id) if mmdevice_id else None)
    try:
        for role in (0, 1):  # eConsole, eMultimedia (flow 0 = eRender)
            hr = fn(f, pid, 0, role, h)
            if hr != 0:
                raise OSError(f"SetPersistedDefaultAudioEndpoint failed hr=0x{hr & 0xFFFFFFFF:08x}")
    finally:
        if h.value:
            combase.WindowsDeleteString(h)


def get_app_output(pid):
    fn, f = _method(GET_PERSISTED_INDEX, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))
    h = ctypes.c_void_p()
    hr = fn(f, pid, 0, 1, ctypes.byref(h))
    if hr != 0 or not h.value:
        return None
    s = combase.WindowsGetStringRawBuffer(h, None)
    combase.WindowsDeleteString(h)
    return s


def find_render_device_id(name_part):
    """MMDevice id ('{0.0.0.00000000}.{guid}') of an active output device whose name contains name_part
    (matched against 'Description (Interface)', e.g. 'Speakers (Steam Streaming Speakers)')."""
    import winreg

    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
    desc_key, iface_key = "{a45c254e-df1c-4efd-8020-67d146a850e0},2", "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
        i = 0
        while True:
            try:
                guid = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, guid) as dev:
                    if winreg.QueryValueEx(dev, "DeviceState")[0] != 1:  # 1 = active
                        continue
                with winreg.OpenKey(root, guid + r"\Properties") as props:
                    name = f"{winreg.QueryValueEx(props, desc_key)[0]} ({winreg.QueryValueEx(props, iface_key)[0]})"
            except OSError:
                continue
            if name_part.lower() in name.lower():
                return "{0.0.0.00000000}." + guid.lower()
    return None

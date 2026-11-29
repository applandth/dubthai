"""DubThai - the app window. Modern UI in HTML (ui/), logic in dubthai/controller.py.
Falls back to the classic window (dubthai/app_classic.py) if the web view can't start on this PC."""
import ctypes
import os
import runpy
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def single_instance():
    """Only one DubThai window at a time (two would fight over the browser and the sound device)."""
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "DUBTHAI_app_single_instance")
    return handle if ctypes.windll.kernel32.GetLastError() != 183 else None  # 183 = already exists


class Api:
    """Everything the page may call (window.pywebview.api.*)."""

    def __init__(self, ctl):
        self._ctl = ctl
        self._window = None
        self._fs = False

    def init(self):
        from dubthai.controller import PRESETS

        return {"presets": [{k: v for k, v in p.items() if k != "run"} for p in PRESETS],
                "settings": self._ctl.settings(), "profiles": self._ctl.profiles()}

    def state(self, log_from=0):
        return self._ctl.snapshot(int(log_from or 0))

    def update(self, changes):
        return self._ctl.update(changes or {})

    def voices(self, preset=None):
        return self._ctl.voices(preset)

    def start(self):
        return self._ctl.start("app")

    def stop(self):
        self._ctl.stop()

    def pause(self):
        self._ctl.pause()

    def new_title(self):
        self._ctl.new_title()

    def toggle_browser(self):
        self._ctl.toggle_browser()

    def viewport(self, x, y, w, h):
        self._ctl.set_viewport(x, y, w, h)

    def fullscreen(self, on):
        if bool(on) != self._fs and self._window is not None:
            self._fs = bool(on)
            self._window.toggle_fullscreen()

    def fix(self, action):
        self._ctl.fix(action)

    def fix_audio(self):
        return self._ctl.fix_audio()

    def install_extension(self):
        return self._ctl.install_extension()

    def open_folder(self, what):
        self._ctl.open_folder(what)

    def optimize(self):
        return self._ctl.optimize()

    def save_profile(self, name):
        return self._ctl.save_profile(name)

    def load_profile(self, name):
        return self._ctl.load_profile(name)

    def delete_profile(self, name):
        return self._ctl.delete_profile(name)


def run_modern():
    import webview

    from dubthai.controller import Controller

    ctl = Controller()
    api = Api(ctl)
    window = webview.create_window("DubThai - พากย์ไทยอัตโนมัติ", os.path.join(HERE, "ui", "index.html"),
                                   js_api=api, width=1360, height=860, min_size=(1040, 700),
                                   background_color="#0a0c12")
    api._window = window

    def on_shown():
        try:  # the movie (a native window from the engine) is placed inside this window
            ctl.embed_hwnd = int(window.native.Handle.ToInt64())
        except Exception:
            ctl.embed_hwnd = None
        from dubthai.appicon import set_window_icon

        set_window_icon(ctl.embed_hwnd)

    def on_movie_fullscreen(on):  # double-click / Esc inside the movie
        try:
            window.evaluate_js(f"setFullscreen({'true' if on else 'false'})")
        except Exception:
            pass

    def on_closing():
        threading.Thread(target=ctl.shutdown, daemon=True).start()

    def on_exit_all():  # the user closed Chrome or the movie screen: the app closes with them
        try:
            window.destroy()
        except Exception:
            pass

    ctl.on_fullscreen = on_movie_fullscreen
    ctl.on_exit_all = on_exit_all
    if os.environ.get("DUBTHAI_SELFTEST"):  # developer check: open, report, close
        def selftest():
            import time

            time.sleep(6)
            print("embed hwnd:", ctl.embed_hwnd, "| page title:", window.evaluate_js("document.title"),
                  "| presets shown:", window.evaluate_js("document.querySelectorAll('.pick').length"), flush=True)
            window.destroy()

        threading.Thread(target=selftest, daemon=True).start()
    window.events.shown += on_shown
    window.events.closing += on_closing
    webview.start(gui="edgechromium", debug=False, private_mode=False,
                  storage_path=os.path.join(HERE, "browser_profile", "ui"))
    ctl.shutdown()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    from dubthai.appicon import set_app_id

    set_app_id()
    if single_instance() is None:
        ctypes.windll.user32.MessageBoxW(0, "DubThai เปิดอยู่แล้ว ดูที่แถบ taskbar", "DubThai", 0x40)
        return
    try:
        import webview  # noqa: F401
    except Exception:
        os.environ["DUBTHAI_MUTEX_HELD"] = "1"
        runpy.run_path(os.path.join(HERE, "dubthai", "app_classic.py"), run_name="__main__")
        return
    run_modern()


if __name__ == "__main__":
    main()

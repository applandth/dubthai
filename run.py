"""DubThai - Real-Time Thai/English dubbing for TV / browser streaming.

Examples
  # browser (Netflix/YouTube/Disney+) -> listen to English speech -> Thai voice
  python run.py --mode window --window Chrome --route-browser chrome --source asr --in-lang en --out-lang th
  # read English subtitles on screen -> Thai voice
  python run.py --mode window --window Chrome --route-browser chrome --source ocr --in-lang en --out-lang th
  # read Thai subtitles -> Thai voice (no translation)
  python run.py --mode window --window Chrome --route-browser chrome --source ocr --in-lang th --out-lang th
  # test with a video file
  python run.py --mode file --input samples/test.mp4
"""
import argparse
import os
import collections
import sys
import threading
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # xet downloads stalled here; plain HTTP is reliable

from dubthai.asr import add_cuda_dlls  # noqa: E402

add_cuda_dlls()

from dubthai.buffers import AudioRing, VideoBuffer  # noqa: E402
from dubthai.delay import DelayController  # noqa: E402
from dubthai.mixer import Mixer  # noqa: E402
from dubthai.pipeline import DubPipeline  # noqa: E402
from dubthai import sources  # noqa: E402

SR = 48000
VOICES = {"th": "th-TH-NiwatNeural", "en": "en-US-JennyNeural"}
VIRTUAL_DEVICE = "Steam Streaming Speakers"


def parse():
    ap = argparse.ArgumentParser(description="Real-time dubbing (Thai/English)")
    ap.add_argument("--mode", choices=["window", "screen", "capture", "file"], default="window")
    ap.add_argument("--input", help="video file for --mode file")
    ap.add_argument("--launch", metavar="URL",
                    help="open URL in a dedicated capture-ready browser window, capture it and route its sound")
    ap.add_argument("--browser", choices=["chrome", "edge", "brave"], default="chrome", help="browser for --launch")
    ap.add_argument("--gpu", action="store_true",
                    help="keep browser GPU acceleration (smoother, but Netflix/Disney+ capture turns black)")
    ap.add_argument("--browser-arg", action="append", default=[], help="extra browser command-line flag")
    ap.add_argument("--keep-browser", action="store_true", help="don't close the launched browser on exit")
    ap.add_argument("--show-browser", action="store_true", help="don't hide the browser once playback starts")
    ap.add_argument("--fullscreen", action="store_true", help="open the buffer screen full screen")
    ap.add_argument("--thai-subs", type=int, default=1, help="1 = show the yellow translated subtitle, 0 = hide")
    ap.add_argument("--hide-web-subs", action="store_true",
                    help="hide the site's own subtitles in the picture (still read for translation)")
    ap.add_argument("--extension-mode", action="store_true",
                    help="driven by the DubThai Chrome extension: dub the tab you're watching in your own Chrome")
    ap.add_argument("--embed", type=int, default=0,
                    help="window handle to show the player inside (the app's all-in-one screen)")
    ap.add_argument("--buffer", type=float, default=0,
                    help="fixed buffer in seconds (e.g. 120): the dubbed movie starts this long after you press play")
    ap.add_argument("--max-width", type=int, default=3840,
                    help="largest captured width in pixels (default 3840 = keep the real resolution)")
    ap.add_argument("--cdp-port", type=int, default=9335,
                    help="local DevTools port of the launched browser (finds the video + reads page subtitles)")
    ap.add_argument("--window", default="Chrome", help="part of the window title to capture (mode window)")
    ap.add_argument("--monitor", type=int, default=1, help="monitor number (mode screen)")
    ap.add_argument("--region", help="x,y,w,h screen region (mode screen)")
    ap.add_argument("--video-device", type=int, default=0, help="capture card index (mode capture)")
    ap.add_argument("--audio-in", default="Steam Streaming Speakers",
                    help="audio device to capture (name substring). window/screen: loopback of this output device")
    ap.add_argument("--no-loopback", action="store_true", help="audio-in is a recording device, not loopback")
    ap.add_argument("--route-browser", choices=["chrome", "edge", "brave", "firefox"],
                    help="send this browser's sound to the virtual device so the original isn't heard live")
    ap.add_argument("--route-device", default=VIRTUAL_DEVICE,
                    help="virtual output device the browser plays into (we capture its loopback)")
    ap.add_argument("--source", choices=["asr", "ocr"], default="asr", help="asr = listen to speech, ocr = read subtitles")
    ap.add_argument("--in-lang", choices=["en", "th"], default="en", help="language of the speech / subtitles")
    ap.add_argument("--out-lang", choices=["th", "en"], default="th", help="language of the dubbed voice")
    ap.add_argument("--voice", help="AI voice (default th-TH-NiwatNeural / en-US-JennyNeural)")
    ap.add_argument("--voice-match", choices=["tune", "timbre", "off"], default="tune",
                    help="tune = auto-tune each line to the film voice's tone (default), "
                         "timbre = also copy the actor's timbre (OpenVoice), off = plain AI voice")
    ap.add_argument("--tune-strength", type=float, default=100,
                    help="0-100 %%: how strongly the AI voice follows the film voice's pitch & expression")
    ap.add_argument("--tune-shift", type=float, default=0, help="extra semitones up (+) / down (-)")
    ap.add_argument("--tune-dynamics", type=float, default=70,
                    help="0-100 %%: how much the dub follows the actor's loud/soft moments")
    ap.add_argument("--tune-smooth", type=float, default=50,
                    help="0-100 %%: how calmly the dub's pitch follows the actor (higher = smoother, fewer jumps)")
    ap.add_argument("--control-stdin", action="store_true",
                    help="accept live commands on stdin (used by the app window): quit | set <name> <value>")
    ap.add_argument("--voice-tau", type=float, default=0.3, help="OpenVoice softness for --voice-match timbre")
    ap.add_argument("--whisper", default="large-v3-turbo")
    ap.add_argument("--translator", choices=["llm", "nllb"],
                    help="llm = Typhoon Translate (understands idioms/context, default), nllb = faster (default with --fast)")
    ap.add_argument("--llm", default="scb10x/typhoon-translate1.5-4b", help="local LLM translation model")
    ap.add_argument("--nllb", help="NLLB model (default: 1.3B, or 600M with --fast)")
    ap.add_argument("--fast", action="store_true",
                    help="lowest delay: speak captions as soon as they appear, smaller translator, shorter speech chunks")
    ap.add_argument("--crop", help="x,y,w,h as fractions 0-1 of the captured frame (or press C in the window)")
    ap.add_argument("--ocr-roi", default="0.65,1.0", help="subtitle band top,bottom as fraction of (cropped) frame")
    ap.add_argument("--ocr-fps", type=float, default=3.0)
    ap.add_argument("--delay", type=float, help="initial delay seconds (default: asr 5.0, ocr 2.5)")
    ap.add_argument("--no-auto", action="store_true", help="keep delay fixed (adjust with +/-)")
    ap.add_argument("--min-delay", type=float, default=1.5)
    ap.add_argument("--max-delay", type=float, default=30.0,
                    help="auto delay never goes above this (raise it if the PC is busy, e.g. a game is running)")
    ap.add_argument("--features", default="",
                    help="helpers on/off, e.g. 'pause_marks=1,pronounce=1,eq=1,speakers=1,best_of=1,align=1,lookahead=1'")
    ap.add_argument("--f5-model", choices=["v1", "v2"], default="v1",
                    help="F5 voice: v1 = most natural, v2 = reads from phonemes (fewer misreadings)")
    ap.add_argument("--auto-gender", action="store_true",
                    help="Microsoft voices: a man's or woman's voice to match each character")
    ap.add_argument("--actor-voice", action="store_true",
                    help="F5 voice: copy voice + emotion from each actor line (needs an f5: voice)")
    ap.add_argument("--remove-voice", action="store_true",
                    help="AI removes the actors' voices from the film audio (keeps music + effects)")
    ap.add_argument("--duck", type=float, default=0.2, help="original audio volume while the dub speaks (0-1)")
    ap.add_argument("--output-device", help="sounddevice output name/index, or 'none'")
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--save-audio", help="write the mixed output to this wav")
    ap.add_argument("--duration", type=float, help="stop after N seconds")
    ap.add_argument("--snapshot-dir", help="save what the player shows every 15 s (for checking)")
    ap.add_argument("--max-seg", type=float,
                    help="cut long speech after N seconds (default 10, or 6 with --fast)")
    ap.add_argument("--list-devices", action="store_true")
    return ap.parse_args()


class View:
    """Crop (fractions of the full captured frame) shared by player and OCR."""

    def __init__(self, crop=None):
        self.crop = crop
        self.video_ok = None  # browser mode: False = no playing video found -> don't OCR the web page
        self.ocr_allowed = None  # browser mode: False = site shows subtitles as page text, read those instead
        self.playing = None  # browser mode: page video is playing
        self.play_start = None  # browser mode: when the user first pressed play (buffering starts)
        self.drm_black = False  # captured video stays pure black while playing -> hardware DRM protection
        self.extension = False  # dubbing the user's own Chrome (GPU on) through the extension
        self._black_since = None
        self._last_check = 0.0

    def check_black(self, ts, frame):
        """Once a second: is the (cropped) video pure black although the page says it is playing?"""
        if ts - self._last_check < 1.0 or self.playing is None:
            return
        self._last_check = ts
        v = self.apply(frame)
        v = v[: max(1, int(v.shape[0] * 0.8))]  # ignore the player controls at the bottom
        if v.size == 0:
            return
        # "black" = almost every pixel black; captions / player buttons drawn on top of the video don't count
        black = self.playing and float((v[::4, ::4].max(axis=2) < 12).mean()) > 0.9
        if not black:
            self._black_since, self.drm_black = None, False
            return
        self._black_since = self._black_since or ts
        if ts - self._black_since > 8 and not self.drm_black:
            self.drm_black = True
            if self.extension:
                print("[error] gpu_black ภาพวิดีโอจับได้เป็นสีดำ เพราะ Chrome ใช้การ์ดจอวาดวิดีโอ\n"
                      "       วิธีแก้: Chrome > การตั้งค่า > ระบบ > ปิด 'ใช้การเร่งกราฟิกเมื่อพร้อมใช้งาน' > เปิดใหม่"
                      " (เสียงพากย์ยังทำงานตามปกติ)", flush=True)
                return
            print("[warn] ภาพวิดีโอที่จับได้เป็นสีดำทั้งที่วิดีโอกำลังเล่น = เว็บใช้ DRM ระดับฮาร์ดแวร์ที่ Windows ห้ามจับภาพ\n"
                  "       วิธีแก้: เปิดผ่านโปรแกรม DubThai (Chrome แบบปิด GPU) และอย่าใส่ --gpu / อย่าใช้ Edge"
                  " / ถ้ายังดำ ใช้โหมดฟังเสียง (2) แทน - เสียงพากย์ยังทำงานได้แม้ภาพดำ", flush=True)

    def apply(self, frame, crop=None):
        crop = crop or self.crop
        if not crop:
            return frame
        h, w = frame.shape[:2]
        x, y, cw, ch = crop
        x0, y0 = min(max(0, int(x * w)), w - 2), min(max(0, int(y * h)), h - 2)
        x1, y1 = min(w, max(x0 + 2, int((x + cw) * w))), min(h, max(y0 + 2, int((y + ch) * h)))
        out = frame[y0:y1, x0:x1]
        return out if out.size else frame  # a bad crop must never blank or break the picture


def main():
    # many worker threads share one interpreter: switch between them every 1 ms (default 5 ms) so the
    # video capture / display threads are never kept waiting long by busy workers
    sys.setswitchinterval(0.001)
    try:  # real pixels everywhere (capture, player, docking over Chrome, embedding in the app window)
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    args = parse()
    if args.list_devices:
        sources.list_devices()
        return
    from dubthai import lifecycle

    lifecycle.children_die_with_me()  # helpers / translator / our Chrome never outlive the engine
    res = {"played": 0}  # everything that must be undone on exit, whatever happens
    lifecycle.exit_with_parent(on_exit=lambda: cleanup(res))  # the app window died -> undo + close everything
    os.environ["DUBTHAI_PARENT_PID"] = str(os.getpid())  # our helpers watch this process in turn
    try:
        run_app(args, res)
    except KeyboardInterrupt:
        pass
    except Exception as e:  # report it in words the app window can show, then still clean up
        import traceback

        traceback.print_exc()
        print(f"[error] crash {type(e).__name__}: {e}", flush=True)
    finally:
        cleanup(res)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


def cleanup(res):
    """Undo everything the run changed on the PC: browser sound routing, the browser window, the LLM process."""
    try:
        if res.get("tts") is not None:
            res["tts"].close()
    except Exception:
        pass
    for step in ("src", "mixer", "separator"):
        try:
            if res.get(step) is not None:
                res[step].stop()
        except Exception:
            pass
    try:
        if res.get("routed"):
            from dubthai.audio_route import restore_app

            restore_app(res["routed"])
    except Exception:
        pass
    try:
        for r in res.get("pid_routers", []):  # extension mode: the user's own Chrome gets its sound back
            r.restore()
        if res.get("browser_win") is not None and res["browser_win"].hidden:
            res["browser_win"].show()  # never leave the user's own Chrome window off-screen
        if res.get("watcher") is not None and hasattr(res["watcher"], "server"):
            res["watcher"].stop()
    except Exception:
        pass
    try:
        if res.get("pid_router") is not None:
            res["pid_router"].restore()
        if res.get("launched_pid") and not res.get("keep_browser"):
            from dubthai.audio_route import close_browser

            close_browser(res["launched_pid"])
            from dubthai.lifecycle import kill_tree, pid_alive

            t0 = time.monotonic()
            while pid_alive(res["launched_pid"]) and time.monotonic() - t0 < 4:
                time.sleep(0.1)
            if pid_alive(res["launched_pid"]):  # a "leave this page?" dialog etc.: close it for sure
                kill_tree(res["launched_pid"])
    except Exception:
        pass
    tr = res.get("translator")
    if tr is not None and hasattr(tr, "proc"):  # don't leave the LLM process holding the GPU
        try:
            tr.close()
            tr.proc.join(timeout=3)
            if tr.proc.is_alive():
                tr.proc.terminate()
        except Exception:
            pass
    played = res["mixer"].played if res.get("mixer") is not None else 0
    print(f"[done] เล่นเสียงพากย์ไป {played} ประโยค", flush=True)


def run_app(args, res):
    # quality (default): more thinking time -> bigger delay, which the player absorbs, so sync stays exact
    args.translator = args.translator or ("nllb" if args.fast else "llm")
    args.nllb = args.nllb or "facebook/nllb-200-distilled-600M"  # fast mode / fallback; the LLM is the main translator
    args.max_seg = args.max_seg or (6.0 if args.fast else 10.0)
    if args.delay is None:  # start near the real processing time so the first lines are already in sync
        if args.fast:
            args.delay = 5.0 if args.source == "asr" else 2.5
        else:
            args.delay = (11.0 if args.source == "asr" else 9.5) if args.translator == "llm" else \
                (9.0 if args.source == "asr" else 7.0)
    if args.buffer:  # fixed big buffer (e.g. 120 s): all processing finishes long before it is shown
        args.delay = float(args.buffer)
        args.no_auto = True
        args.max_delay = max(args.max_delay, args.buffer + 90)  # room to wait when the dub falls behind
    delay = DelayController(initial=args.delay, auto=not args.no_auto, min_delay=args.min_delay, max_delay=args.max_delay)
    delay.rebuffer = bool(args.buffer)
    ring = AudioRing(SR, 2, max_seconds=args.max_delay + 10)
    vbuf = VideoBuffer(max_seconds=args.max_delay + 5)
    view = View(tuple(float(v) for v in args.crop.split(",")) if args.crop else None)
    latest = {"frame": None}

    # ---- preflight: find problems before loading anything heavy, and say what to do about them ----
    if args.launch or args.route_browser or args.extension_mode:
        from dubthai.audio_route import find_virtual_device

        if args.route_device == VIRTUAL_DEVICE and args.audio_in == VIRTUAL_DEVICE:
            found = find_virtual_device()
            if not found:
                print("[error] no_virtual_device ไม่พบอุปกรณ์เสียงเสมือน (Steam Streaming Speakers หรือ VB-Cable) "
                      "- ติดตั้ง Steam หรือ VB-Cable ฟรีจาก vb-audio.com แล้วเปิดโปรแกรมใหม่", flush=True)
                return
            args.route_device = args.audio_in = found
        print(f"[init] อุปกรณ์เสียงเสมือน: {args.route_device}")

    print("[init] step 1/4 โหลดตัวแปลภาษา...")
    translator = None
    if args.in_lang != args.out_lang:
        if args.translator == "llm":
            from dubthai.translate import LLMTranslator, TranslatorProcess

            try:  # in its own process: the LLM's busy Python loop must not steal time from video capture/display
                if os.environ.get("DUBTHAI_LLM_INPROC") == "1":
                    translator = LLMTranslator(args.in_lang, args.out_lang, model=args.llm)
                    print(f"[init] ตัวแปล: LLM {args.llm} (process เดียวกัน)")
                else:
                    translator = TranslatorProcess(args.in_lang, args.out_lang, model=args.llm)
                    print(f"[init] ตัวแปล: LLM {args.llm} (process แยก)")
            except Exception as e:  # e.g. not enough GPU memory (needs ~8 GB)
                print(f"[init] โหลด LLM ไม่ได้ ({type(e).__name__}: {str(e)[:120]}) -> ใช้ NLLB แทน")
                import torch

                torch.cuda.empty_cache()
                args.translator = "nllb"
        if args.translator != "llm":
            from dubthai.translate import Translator

            translator = Translator(args.in_lang, args.out_lang, model=args.nllb)
            print(f"[init] ตัวแปล: {args.nllb}")
        print(f"[init] ทดสอบแปล: Hello, how are you? -> {translator('Hello, how are you?')}" if args.in_lang == "en"
              else f"[init] ทดสอบแปล: สวัสดีครับ -> {translator('สวัสดีครับ')}")
        if hasattr(translator, "history"):
            translator.history.clear()  # the test line is not part of the movie's context
    res["translator"] = translator

    from dubthai.tts import EdgeTTS

    print("[init] step 2/4 ตรวจเสียงพากย์ AI...")
    if args.voice and args.voice.startswith("f5:") and args.out_lang == "th":
        from dubthai.tts import F5TTS

        print("[init] step 2/4 โหลดเสียงพากย์ธรรมชาติ (F5-TTS) ครั้งแรกอาจใช้ 1 นาที...", flush=True)
        try:
            tts = F5TTS(args.voice[3:], SR, fallback=EdgeTTS(VOICES["th"], SR, lang="th"), model=args.f5_model)
            res["tts"] = tts
        except Exception as e:
            print(f"[warn] เปิดเสียง F5 ไม่ได้ ({e}) - ใช้เสียง Edge แทน", flush=True)
            tts = EdgeTTS(VOICES["th"], SR, lang="th")
    else:
        tts = EdgeTTS(args.voice if args.voice and not args.voice.startswith("f5:") else VOICES[args.out_lang],
                      SR, lang=args.out_lang)
    probe = tts.synth("ทดสอบ" if args.out_lang == "th" else "test")
    if not len(probe):
        print("[error] no_internet สร้างเสียงพากย์ไม่ได้ - เสียง AI ต้องใช้อินเทอร์เน็ต ตรวจการเชื่อมต่อแล้วลองใหม่",
              flush=True)
        return
    print(f"[init] TTS {tts.voice}: OK")

    matcher = None
    if args.voice_match != "off":
        from dubthai.voice_match import VoiceMatcher

        matcher = VoiceMatcher(ring, args.out_lang, mode=args.voice_match, tau=args.voice_tau,
                               strength=max(0, min(100, args.tune_strength)) / 100, shift_st=args.tune_shift)
        matcher.dynamics = max(0, min(100, args.tune_dynamics)) / 100
        matcher.smooth = max(0, min(100, args.tune_smooth)) / 100
        print(f"[init] จูนเสียง AI ตามเสียงในหนัง: ความเข้ม {args.tune_strength:.0f}%, โทน {args.tune_shift:+.0f}"
              "  (ปรับสดได้: [ ] โทน, , . ความเข้ม)")

    print("[init] step 3/4 เตรียมระบบจูนเสียงและอ่านซับ...")
    mixer = Mixer(ring, delay, SR, duck=args.duck, device=args.output_device, save_path=args.save_audio)
    mixer.renderer = matcher
    mixer.view = view  # 'change title': the mixer stays silent until the next movie starts
    from dubthai import voice_remove

    # voice remover runs whenever installed (it's light), so it can be switched on/off live
    mixer.use_separator = bool(args.remove_voice)
    if voice_remove.available():
        sep = voice_remove.VoiceRemover(ring, lambda: mixer.p)
        mixer.separator = sep
        res["separator"] = sep
        sep.start()
    elif args.remove_voice:
        print("[warn] ยังไม่ได้ติดตั้งตัวตัดเสียงพูด - ใช้วิธีลดเสียงต้นฉบับแทน", flush=True)
    pipeline = DubPipeline(translator, tts, mixer, delay, matcher=matcher)
    pipeline.ring, pipeline.separator = ring, mixer.separator
    from dubthai.speakers import SpeakerBook

    # who is talking: each character keeps their own voice; a clear change of voice switches at once
    pipeline.speakers = SpeakerBook(lambda x: matcher.speaker_embedding(x) if matcher is not None else None, SR)
    res["speakers"] = pipeline.speakers

    def set_feature(name, on):
        """Switch one helper on/off (at start and live from the app)."""
        on = bool(on)
        if name == "pause_marks":
            pipeline.pause_marks = on
        elif name == "pronounce":
            pipeline.reading_mode = "full" if on else "off"  # step 4: F5 gets the line spelled as it is said
        elif name == "eq":
            pipeline.eq_match = on
        elif name == "speakers":
            pipeline.use_speakers = on
            if not on and pipeline.gender_voices is not None:
                pass  # gender voices need speakers; they simply stop switching
        elif name == "best_of":
            pipeline.use_best_of = on
        elif name == "align":
            pipeline.use_align = on
        elif name == "lookahead":
            pipeline.use_lookahead = on

    res["set_feature"] = set_feature
    for item in filter(None, args.features.split(",")):
        k, _, v = item.partition("=")
        set_feature(k.strip(), v.strip() not in ("0", "false", ""))
    if args.auto_gender and not hasattr(tts, "synth_actor"):
        pipeline.gender_voices = {"th": {"male": "th-TH-NiwatNeural", "female": "th-TH-PremwadeeNeural"},
                                  "en": {"male": "en-US-GuyNeural", "female": "en-US-JennyNeural"}}[args.out_lang]
    if args.buffer and not args.fast:  # time to spare: each line waits up to 4 s for the next one (context)
        pipeline.lookahead = 4.0
    pipeline.actor_voice = bool(args.actor_voice) and hasattr(tts, "synth_actor")
    if pipeline.actor_voice and args.source == "ocr":
        from dubthai.judge import VoiceJudge

        # subtitles may be in another language than the audio (Thai subs on a Korean film) or shortened:
        # the voice copier gets the words actually spoken, heard by Whisper
        pipeline.transcriber = VoiceJudge(lang=args.out_lang)
    if pipeline.actor_voice and args.buffer and not args.fast:
        from dubthai.judge import VoiceJudge

        pipeline.best_of = 3  # buffer = time to spare: 3 takes per line, keep the clearest
        pipeline.judge = pipeline.transcriber or VoiceJudge(lang=args.out_lang)  # one Whisper for both
    if pipeline.actor_voice:
        print("[init] เสียงพากย์ตามอารมณ์นักแสดง: เปิด (F5 ใช้เสียงนักแสดงแต่ละประโยคเป็นต้นแบบ)", flush=True)
    if args.source == "ocr":  # subtitles: put each line where the character really speaks
        from dubthai.align import SpeechAligner

        pipeline.aligner = SpeechAligner(ring)

    from dubthai import diag

    diag.report_loop()
    if hasattr(tts, "synth_actor"):  # F5: load the reading model now (first use downloads ~10 MB)
        from dubthai.thai_reading import warm_up

        threading.Thread(target=warm_up, daemon=True).start()

    def gpu_report():  # every 30 s while dubbing: how busy the graphics card is and with what (logs/last_run.log)
        from dubthai import gpu

        while True:
            time.sleep(30)
            line = gpu.report()
            if line:
                print(f"[gpu] {line}", flush=True)

    threading.Thread(target=gpu_report, daemon=True).start()

    # Frames are compressed in a worker thread, cut down to just the video first (smaller = faster, and the
    # capture thread never waits). The player shows them as they are ("cropped").
    enc_q, enc_evt = collections.deque(maxlen=8), threading.Event()

    def encoder():
        while not state_stop.is_set():
            try:
                ts, frame = enc_q.popleft()
            except IndexError:  # empty (the other worker took the last frame)
                enc_evt.wait(0.05)
                enc_evt.clear()
                continue
            try:
                view.check_black(ts, frame)
                if view.crop:
                    vbuf.push(ts, view.apply(frame), "cropped")
                else:
                    vbuf.push(ts, frame, None)
            except Exception as e:
                print(f"[video] encode error (ignored): {e!r}", flush=True)

    state_stop = threading.Event()
    res["encoder_stop"] = state_stop
    for _ in range(2):  # two workers: 60 fps at full resolution needs more than one core
        threading.Thread(target=encoder, daemon=True).start()

    def on_video(ts, frame):
        diag.cap(ts)
        enc_q.append((ts, frame))
        enc_evt.set()
        latest["frame"] = (ts, frame)

    if args.source == "asr":
        from dubthai.asr import SpeechRecognizer

        asr = SpeechRecognizer(pipeline.submit, model=args.whisper, language=args.in_lang, max_seg=args.max_seg)
        asr.warmup()
        if pipeline.judge is not None:  # the AI listener reuses the loaded Whisper (no extra card memory)
            pipeline.judge.model = asr.model
        recognizer = asr

        def on_audio(ts, pcm):
            ring.write(ts, pcm)
            asr.feed(ts, pcm)
    else:
        from dubthai.ocr import SubtitleReader

        roi = tuple(float(v) for v in args.ocr_roi.split(","))

        def get_frame():
            item = latest["frame"]
            if item is None or view.video_ok is False or view.ocr_allowed is False:
                return None
            return item[0], view.apply(item[1])

        recognizer = SubtitleReader(pipeline.submit, get_frame, lang=args.in_lang, fps=args.ocr_fps, roi=roi)
        recognizer.wait_end = not args.fast  # wait for each caption to finish -> exact line length
        asr = None
        on_audio = ring.write
    print(f"[init] {'Whisper ' + args.whisper if asr else 'EasyOCR'} พร้อม")

    routed, launched_pid, watcher, browser_win = None, None, None, None
    if args.launch:
        from dubthai.audio_route import PidRouter, launch_browser

        args.mode = "window"
        from dubthai.browser_watch import BrowserWatcher

        print("[init] step 4/4 เปิดเบราว์เซอร์...")
        launched_pid = launch_browser(args.browser, args.launch, gpu=args.gpu,
                                      extra=[f"--remote-debugging-port={args.cdp_port}", *args.browser_arg],
                                      size=sources.screen_size())
        res["launched_pid"], res["keep_browser"] = launched_pid, args.keep_browser
        pid_router = PidRouter(launched_pid, args.route_device)
        res["pid_router"] = pid_router
        browser_win = sources.BrowserWindow(launched_pid)
        view.video_ok = False  # until the watcher finds the playing video
        watcher = BrowserWatcher(args.cdp_port, view,
                                 on_caption=recognizer.push_dom if args.source == "ocr" else None)
        watcher.hide_web_subs = args.hide_web_subs
        if not args.show_browser:
            def on_first_play():
                browser_win.hide()
                print("[browser] เริ่มเล่นแล้ว - ซ่อนหน้าต่างเบราว์เซอร์ (กด B ในจอ buffer เพื่อเรียกกลับ)", flush=True)

            watcher.on_first_play = on_first_play
        watcher.start()
    elif args.extension_mode:
        # the DubThai Chrome extension drives the tab in the user's own Chrome (no DevTools port needed)
        from dubthai.audio_route import PidRouter, main_pids
        from dubthai.ext_bridge import ExtBridge

        args.mode = "window"
        view.extension = True
        watcher = ExtBridge(view, on_caption=recognizer.push_dom if args.source == "ocr" else None)
        watcher.hide_web_subs = args.hide_web_subs
        view.video_ok = False
        routers = [PidRouter(pid, args.route_device) for pid in main_pids("chrome.exe")]
        res["pid_routers"] = routers
        args.window = lambda: watcher.title  # capture the Chrome window showing that tab

        def status():
            now = time.monotonic()
            left = 0.0 if view.play_start is None else max(0.0, view.play_start - (now - delay.current))
            return {"delay": round(delay.current, 1), "played": mixer.played if res.get("mixer") else 0,
                    "started": view.play_start is not None, "buffer_left": round(left), "paused": delay.paused,
                    "video": bool(view.video_ok), "drm_black": view.drm_black}

        watcher.status = status
        # Chrome is NOT hidden in extension mode: the player docks over the page area (Player dock=...),
        # so the DubThai side panel with all settings stays visible right next to the movie.
        watcher.start()
        res["watcher"] = watcher
    elif args.route_browser:
        from dubthai.audio_route import BROWSER_EXE, route_app

        routed = BROWSER_EXE[args.route_browser]
        res["routed"] = routed
        route_app(routed, args.route_device)

    loopback = not args.no_loopback
    if args.mode == "file":
        src = sources.FileSource(args.input, on_video, on_audio)
    elif args.mode == "window":
        src = sources.WindowSource(on_video, on_audio, window=args.window, audio_device=args.audio_in,
                                   loopback=loopback, pid=launched_pid, max_width=args.max_width)
    elif args.mode == "screen":
        region = tuple(int(v) for v in args.region.split(",")) if args.region else None
        src = sources.ScreenSource(on_video, on_audio, monitor=args.monitor, region=region,
                                   audio_device=args.audio_in, loopback=loopback)
    else:
        src = sources.CaptureSource(on_video, on_audio, index=args.video_device,
                                    audio_device=None if args.audio_in == "Steam Streaming Speakers" else args.audio_in)

    res["src"], res["mixer"] = src, mixer
    mixer.start()
    recognizer.start()
    src.start()
    print("[ready] พร้อมแล้ว - เลือกเรื่องในหน้าต่าง Chrome แล้วกดเล่น", flush=True)
    t_start = time.monotonic()
    print("[run] เริ่มทำงาน  (ในหน้าต่าง: +/- ปรับดีเลย์, A auto, C เลือกกรอบวิดีโอ, S ซับ, F เต็มจอ, Q ออก)")

    state = {"end": None, "quit": False}

    def page_pause(paused, now):
        """The page video stopped (paused / loading in Chrome itself) or went on. The recording of that time is a
        still picture: skip it when playback gets there (the player's own pause already does this)."""
        with delay.lock:
            if delay.paused:
                res.pop("page_pause_src", None)
                return
            if paused:
                res["page_pause_src"] = now
            else:
                start = res.pop("page_pause_src", None)
                if start is not None and now - start > 0.3:
                    delay.gaps.append((start, now))
                    print(f"[browser] หนังหยุดในหน้าเว็บ {now - start:.1f} วิ - จะข้ามช่วงนั้นให้", flush=True)

    if watcher is not None:
        watcher.on_page_pause = page_pause

    def new_title():
        """'Change title': drop what's buffered from this movie, bring the browser back, and start a fresh
        buffer as soon as the user plays the next one."""
        view.play_start = None
        if res.get("speakers") is not None:
            res["speakers"].reset()  # new movie, new characters
        mixer.hold()  # silent, and nothing from before the next movie's start is played
        with delay.lock:
            delay.paused, delay._pause_src = False, None
            delay.gaps.clear()
        res.pop("page_pause_src", None)
        if hasattr(translator, "history"):  # the next movie is a different context
            threading.Thread(target=translator.history.clear, daemon=True).start()
        pipeline.reset_context()
        if browser_win is not None:
            browser_win.show()
        print("[ui] newtitle - เลือกเรื่องใหม่ใน Chrome แล้วกดเล่น", flush=True)

    res["new_title"] = new_title

    def control_loop():
        """Live commands from the app window: 'quit', 'set strength 0.8', 'set shift 2', 'set dynamics 0.5',
        'set timbre 1', 'set delay 9.5', 'set auto 1', 'set duck 0.2'."""
        for line in sys.stdin:
            parts = line.strip().split()
            if not parts:
                continue
            try:
                if parts[0] == "quit":
                    state["quit"] = True
                    return
                if parts[0] == "viewport" and len(parts) == 5:  # where the movie goes inside the app window
                    res["viewport"] = tuple(int(float(v)) for v in parts[1:])
                    continue
                if parts[0] == "feature" and len(parts) == 3 and res.get("set_feature"):
                    res["set_feature"](parts[1], parts[2] not in ("0", "false"))
                    print(f"[control] feature {parts[1]} = {parts[2]}", flush=True)
                    continue
                if parts[0] == "newtitle":
                    new_title()
                    continue
                if parts[0] == "pause":  # pause / resume from the app window (same as SPACE in the buffer screen)
                    now = time.monotonic()
                    if delay.paused:
                        if watcher:
                            watcher.control("play")
                        delay.resume(now)
                    else:
                        delay.pause(now)
                        if watcher:
                            watcher.control("pause")
                    print(f"[control] paused = {int(delay.paused)}", flush=True)
                    continue
                if parts[0] == "browser" and browser_win is not None:
                    browser_win.toggle()
                    continue
                if parts[0] == "set" and len(parts) == 3:
                    name, val = parts[1], float(parts[2])
                    if matcher is not None and name == "strength":
                        matcher.strength = max(0.0, min(1.0, val))
                    elif matcher is not None and name == "shift":
                        matcher.shift_st = max(-12.0, min(12.0, val))
                    elif matcher is not None and name == "dynamics":
                        matcher.dynamics = max(0.0, min(1.0, val))
                    elif matcher is not None and name == "smooth":
                        matcher.smooth = max(0.0, min(1.0, val))
                    elif matcher is not None and name == "timbre":
                        matcher.timbre_on = bool(val) and matcher.model is not None
                    elif name == "delay":
                        delay.auto = False
                        delay.target = max(delay.min_delay, min(delay.max_delay, val))
                    elif name == "auto":
                        if bool(val) != delay.auto:
                            delay.toggle_auto()
                    elif name == "duck":
                        mixer.duck = max(0.0, min(1.0, val))
                    elif name == "removevoice":
                        mixer.use_separator = bool(val)
                    elif name == "thaisubs":
                        if res.get("player") is not None:
                            res["player"].show_subs = bool(val)
                        res["thai_subs"] = bool(val)
                    elif name == "websubs":  # 1 = show the site's own subtitles, 0 = hide them
                        if watcher is not None:
                            watcher.hide_web_subs = not bool(val)
                    elif name == "actorvoice":
                        pipeline.actor_voice = bool(val) and hasattr(tts, "synth_actor")
                    if name in ("strength", "shift", "dynamics", "smooth"):
                        mixer.retune()  # hear the change right away, on the line playing now
                    print(f"[control] {name} = {val}", flush=True)
            except Exception as e:
                print(f"[control] error: {e!r}", flush=True)
        state["quit"] = True  # the app window went away -> shut down cleanly

    def status_loop():
        while not state["quit"]:
            lat = delay.last_latency
            now = time.monotonic()
            left = 0.0 if view.play_start is None else max(0.0, view.play_start - (now - delay.current))
            print(f"[status] delay={delay.current:.1f} target={delay.target:.1f} auto={int(delay.auto)} "
                  f"latency={lat if lat is None else round(lat, 1)} played={mixer.played} "
                  f"ready={mixer.played + len(mixer.pending)} started={int(view.play_start is not None)} "
                  f"buffer_left={left:.0f} paused={int(delay.paused)} waiting={int(delay.waiting)} "
                  f"video={int(bool(view.video_ok))} drm_black={int(view.drm_black)}", flush=True)
            time.sleep(2)

    def catch_up_watch():
        """Fixed buffer: a line still being voiced that would be heard late -> the picture waits for it."""
        last_note = 0.0
        while not state["quit"]:
            time.sleep(0.5)
            start = pipeline.oldest_start()
            if start is None or (view.play_start is None and args.mode != "file"):
                continue
            age = time.monotonic() - start
            before = delay.target
            delay.need(age)
            if delay.target > before + 1 and time.monotonic() - last_note > 10:
                last_note = time.monotonic()
                print(f"[wait] เสียงพากย์ช้ากว่าภาพ - รอให้ทัน (ดีเลย์ {before:.0f} -> {delay.target:.0f} วิ)",
                      flush=True)

    if delay.rebuffer:
        threading.Thread(target=catch_up_watch, daemon=True).start()

    def end_all(reason):
        """The user closed one part (Chrome / the movie screen): close everything, the app window too."""
        if not state["quit"]:
            print(f"[ui] exit-all {reason}", flush=True)
            state["quit"] = True

    def watchdog():
        """Chrome closed -> stop at once (don't keep playing the buffered rest in the background)."""
        import ctypes

        gone = 0
        while not state["quit"]:
            time.sleep(0.5)
            hwnd = getattr(res.get("src"), "hwnd", None)
            closed = (launched_pid and not lifecycle.pid_alive(launched_pid)) or                 (hwnd and not ctypes.windll.user32.IsWindow(hwnd))
            gone = gone + 1 if closed else 0
            if gone >= 3:
                end_all("browser")
                return

    from dubthai import lifecycle

    if args.mode == "window" and (launched_pid or args.extension_mode):
        threading.Thread(target=watchdog, daemon=True).start()

    if args.control_stdin:
        threading.Thread(target=control_loop, daemon=True).start()
        threading.Thread(target=status_loop, daemon=True).start()

    def should_exit():
        if state["quit"]:
            return True
        if args.duration and time.monotonic() - t_start > args.duration:
            return True
        if src.finished.is_set():
            if state["end"] is None:
                if asr:
                    asr.flush()
                state["end"] = time.monotonic()
            idle = pipeline.inflight == 0 and not mixer.busy()
            return idle and time.monotonic() > state["end"] + delay.current + 1.5
        return False

    if args.no_window:
        while not should_exit():
            time.sleep(0.2)
    else:
        from dubthai.player import Player

        if args.snapshot_dir:
            os.makedirs(args.snapshot_dir, exist_ok=True)
        player = Player(vbuf, delay, mixer, pipeline, view=view, browser=watcher, matcher=matcher,
               show_subs=res.get("thai_subs", bool(args.thai_subs)),
               browser_win=browser_win, buffer_mode=bool(args.buffer), fullscreen=args.fullscreen,
               dock=watcher.dock if args.extension_mode else None,
               dock_owner=(lambda: getattr(res.get("src"), "hwnd", None)) if args.extension_mode else None,
               embed_parent=args.embed, on_new_title=new_title,
               embed_rect=lambda: res.get("viewport"))
        res["player"] = player
        player.run(should_exit, args.snapshot_dir)
        if not args.duration and not src.finished.is_set():
            end_all("player")  # closed the movie screen (Q Q / X)


if __name__ == "__main__":
    main()

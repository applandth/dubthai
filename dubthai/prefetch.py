"""Check / download every AI model the program uses, with progress lines the app window can show.
usage: python -m dubthai.prefetch [--check]"""
import os
import sys

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # xet downloads stalled on this kind of setup; plain HTTP is reliable
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")

# (name shown to the user, kind, id, approx size)
MODELS = [
    ("ตัวแปลภาษา AI (Typhoon Translate)", "hf", "scb10x/typhoon-translate1.5-4b", "8 GB"),
    ("ตัวถอดเสียงพูด (Whisper)", "whisper", "large-v3-turbo", "1.6 GB"),
    ("ตัวแปลสำรอง (NLLB)", "hf", "facebook/nllb-200-distilled-600M", "2.5 GB"),
    ("ตัวก๊อปเนื้อเสียง (OpenVoice)", "hf_files", "myshell-ai/OpenVoiceV2:converter/config.json,converter/checkpoint.pth",
     "0.1 GB"),
    ("ตัวอ่านซับจากภาพ (EasyOCR)", "easyocr", "en,th", "0.1 GB"),
    ("ตัวเขียนคำอ่านภาษาไทย (PyThaiNLP)", "pythainlp", "thai_w2p_npz", "0.01 GB"),
]


def is_ready(kind, ident):
    try:
        if kind == "hf":
            from huggingface_hub import snapshot_download

            snapshot_download(ident, local_files_only=True)
        elif kind == "hf_files":
            from huggingface_hub import hf_hub_download

            repo, files = ident.split(":")
            for f in files.split(","):
                hf_hub_download(repo, f, local_files_only=True)
        elif kind == "whisper":
            from faster_whisper.utils import download_model

            download_model(ident, local_files_only=True)
        elif kind == "easyocr":
            base = os.path.join(os.path.expanduser("~"), ".EasyOCR", "model")
            need = ["craft_mlt_25k.pth", "english_g2.pth", "thai.pth"]
            return all(os.path.exists(os.path.join(base, n)) for n in need)
        elif kind == "pythainlp":
            from pythainlp.corpus import get_corpus_path

            return bool(get_corpus_path(ident))
        return True
    except Exception:
        return False


def download(kind, ident):
    if kind == "hf":
        from huggingface_hub import snapshot_download

        snapshot_download(ident)
    elif kind == "hf_files":
        from huggingface_hub import hf_hub_download

        repo, files = ident.split(":")
        for f in files.split(","):
            hf_hub_download(repo, f)
    elif kind == "whisper":
        from faster_whisper.utils import download_model

        download_model(ident)
    elif kind == "easyocr":
        import easyocr

        easyocr.Reader(["en"], gpu=False, verbose=False)
        easyocr.Reader(["th", "en"], gpu=False, verbose=False)
    elif kind == "pythainlp":
        from pythainlp.corpus import download as corpus_download

        corpus_download(ident)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    check_only = "--check" in sys.argv
    missing = 0
    for i, (name, kind, ident, size) in enumerate(MODELS, 1):
        ok = is_ready(kind, ident)
        print(f"[model] {i}/{len(MODELS)} {'ok' if ok else 'missing'} {size} {name}", flush=True)
        if ok or check_only:
            missing += not ok
            continue
        print(f"[download] {i}/{len(MODELS)} กำลังดาวน์โหลด {name} ({size})...", flush=True)
        try:
            download(kind, ident)
            print(f"[download] {i}/{len(MODELS)} เสร็จ {name}", flush=True)
        except Exception as e:
            missing += 1
            print(f"[error] download ดาวน์โหลด {name} ไม่สำเร็จ: {e}", flush=True)
    print(f"[models] {'ready' if missing == 0 else f'missing {missing}'}", flush=True)


if __name__ == "__main__":
    main()

"""Auto-tune the dub to the actor, line by line.

For each line we grab the actor's ORIGINAL audio of that moment and:
  1. measure its pitch -> male or female TTS voice
  2. WORLD vocoder re-pitches the dub: same pitch LEVEL and same pitch RANGE (flat vs. expressive)
     as the actor. The dub's own pitch shape is kept, because Thai tones live in it
     (copying the English melody onto Thai would change the words).
  3. match loudness (a whisper stays soft, a shout stays loud)
Optional (--voice-match timbre): OpenVoice V2 (MIT, MyShell.ai) also copies the actor's timbre."""
import json
import os
import sys
import threading
import time

import numpy as np
from scipy.signal import medfilt, resample_poly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "third_party"))

FEMALE_F0 = 165.0  # Hz: actor above -> female TTS voice
VOICES = {
    "th": {"m": ["th-TH-NiwatNeural", "en-US-AndrewMultilingualNeural"],
           "f": ["th-TH-PremwadeeNeural", "en-US-AvaMultilingualNeural"]},
    "en": {"m": ["en-US-GuyNeural", "en-US-AndrewNeural"], "f": ["en-US-JennyNeural", "en-US-AvaNeural"]},
}
WORLD_SR = 24000
FRAME_MS = 5.0


def _resample(x, sr_in, sr_out):
    if sr_in == sr_out:
        return x.astype(np.float32)
    g = np.gcd(int(sr_in), int(sr_out))
    return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def pitch_track(x, sr):
    """Voiced F0 values (Hz) of the loud parts of x, using WORLD's DIO+StoneMask."""
    import pyworld as pw

    y = _resample(x, sr, 16000).astype(np.float64)
    if len(y) < 16000 * 0.3:
        return np.zeros(0)
    f0, t = pw.dio(y, 16000, f0_floor=65, f0_ceil=450, frame_period=FRAME_MS)
    f0 = pw.stonemask(y, f0, t, 16000)
    rms = frame_rms(y, 16000, len(f0))
    loud = rms > max(0.005, 0.25 * np.percentile(rms, 95))
    return f0[(f0 > 0) & loud]


def pitch_stats(x, sr):
    """(median Hz, spread in semitones) of the speaking pitch, or (None, None)."""
    f = pitch_track(x, sr)
    if len(f) < 10:
        return None, None
    st = 12 * np.log2(f)
    return float(np.median(f)), float(np.std(st))


def speech_rms(x):
    if len(x) == 0:
        return 0.0
    frames = x[: len(x) // 480 * 480].reshape(-1, 480)
    if len(frames) < 5:
        return float(np.sqrt(np.mean(x ** 2)))
    r = np.sqrt((frames ** 2).mean(axis=1))
    return float(np.sqrt(np.mean(r[r > np.percentile(r, 50)] ** 2)))


def _warp_formants(sp, factor):
    """Scale the spectral envelope along frequency (factor > 1 = smaller/brighter voice)."""
    if abs(factor - 1.0) < 0.01:
        return sp
    n = sp.shape[1]
    src = np.arange(n) / factor  # new bin k takes the envelope from bin k/factor
    out = np.empty_like(sp)
    for i in range(sp.shape[0]):
        out[i] = np.interp(src, np.arange(n), sp[i], right=sp[i, -1])
    return out


SLOW_MS = 90.0  # pitch movement slower than this = sentence melody (follow the actor);
                # faster = Thai syllable tones (keep the dub's own, or the words change)
ENV_MS = 120.0  # loudness envelope smoothing


def _frames(x, sr, f0_ceil=500):
    """WORLD pitch track + per-frame RMS (5 ms frames)."""
    import pyworld as pw

    x = x.astype(np.float64)
    f0, t = pw.dio(x, sr, f0_floor=65, f0_ceil=f0_ceil, frame_period=FRAME_MS)
    f0 = pw.stonemask(x, f0, t, sr)
    return f0, t, frame_rms(x, sr, len(f0))


def frame_rms(x, sr, n):
    """RMS of each 5 ms frame (10 ms window); the signal is padded so the last frames are never empty."""
    hop = int(sr * FRAME_MS / 1000)
    xp = np.pad(np.asarray(x, np.float64), (0, max(0, (n + 1) * hop - len(x))))
    sq = xp[: (n + 1) * hop].reshape(n + 1, hop) ** 2
    return np.sqrt((sq[:-1].mean(axis=1) + sq[1:].mean(axis=1)) / 2 + 1e-12)


def _contour(f0, rms):
    """Speech span [i0, i1] + slow pitch melody (semitones) + loudness envelope (dB) over that span."""
    from scipy.ndimage import gaussian_filter1d

    loud = rms > max(0.003, 0.2 * np.percentile(rms, 95))
    voiced = (f0 > 0) & loud
    idx = np.flatnonzero(voiced)
    if len(idx) < 10:
        return None
    i0, i1 = int(idx[0]), int(idx[-1])
    st = np.interp(np.arange(i0, i1 + 1), idx, 12 * np.log2(f0[idx]))  # bridge consonants / pauses
    melody = gaussian_filter1d(st, SLOW_MS / FRAME_MS)
    env = gaussian_filter1d(20 * np.log10(rms[i0:i1 + 1] + 1e-6), ENV_MS / FRAME_MS)
    return {"i0": i0, "i1": i1, "melody": melody, "env": env, "voiced": voiced}


def actor_prosody(x, sr):
    """How the actor said this line: melody over time, loudness over time, typical pitch."""
    y = _resample(x, sr, 16000)
    if len(y) < 16000 * 0.3:
        return None
    f0, _, rms = _frames(y, 16000, f0_ceil=450)
    c = _contour(f0, rms)
    if c is None:
        return None
    c["f0"] = float(2 ** (np.median(c["melody"]) / 12))
    return c


def _map(curve, n):
    """Stretch the actor's curve onto the dub's length (lines differ in length between languages)."""
    if len(curve) == n:
        return curve
    return np.interp(np.linspace(0, len(curve) - 1, n), np.arange(len(curve)), curve)


def autotune(dub, sr, prosody=None, strength=1.0, shift_st=0.0, dynamics=0.7, formant_follow=0.35):
    """Make the AI voice speak with the actor's melody and dynamics.
    strength: 0 = AI voice as is, 1 = follow the actor's melody (level, rises, falls, emphasis) fully.
    shift_st: extra semitones up (+) / down (-).  dynamics: how much to follow the actor's loud/soft moments.
    Fast pitch movement inside syllables (Thai tones) is kept from the AI voice so words don't change."""
    import pyworld as pw

    x = _resample(dub, sr, WORLD_SR).astype(np.float64)
    f0, t, rms = _frames(x, WORLD_SR)
    c = _contour(f0, rms)
    if c is None:
        return dub
    i0, i1, n = c["i0"], c["i1"], c["i1"] - c["i0"] + 1
    voiced = f0 > 0
    st = 12 * np.log2(np.where(voiced, f0, 1.0))
    dub_melody = c["melody"]
    target = dub_melody.copy()
    if prosody is not None and strength > 0:
        target = dub_melody + strength * (_map(prosody["melody"], n) - dub_melody)
    target = target + shift_st
    move = float(np.mean(target - dub_melody))
    if prosody is None and abs(move) < 0.05:
        return dub

    sp = pw.cheaptrick(x, f0, t, WORLD_SR)
    ap = pw.d4c(x, f0, t, WORLD_SR)
    # a voice pitched up a lot also sounds "smaller": move the formants part of the way (bounded)
    sp = _warp_formants(sp, float(np.clip(2 ** (move * formant_follow / 12), 0.82, 1.22)))
    new_st = st.copy()
    span = np.zeros_like(voiced)
    span[i0:i1 + 1] = True
    sel = voiced & span
    detail = st[i0:i1 + 1] - dub_melody  # syllable-level movement (tones) of the AI voice
    new_st[i0:i1 + 1] = target + detail
    outside = voiced & ~span  # rare: voiced bits outside the main span just move with the average
    new_st[outside] = st[outside] + move
    new_f0 = np.where(voiced, 2 ** (new_st / 12), 0.0)
    new_f0[sel] = medfilt(new_f0, 3)[sel]
    y = pw.synthesize(new_f0, sp, ap, WORLD_SR, FRAME_MS)
    y = y[: len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))

    if prosody is not None and dynamics > 0:
        # louder where the actor got louder (emphasis, shouting), softer where they dropped their voice
        a_env = _map(prosody["env"], n)
        rel = (a_env - np.median(a_env)) - (c["env"] - np.median(c["env"]))
        gain_db = np.clip(dynamics * strength * rel, -6.0, 6.0)
        hop = int(WORLD_SR * FRAME_MS / 1000)
        frame_pos = (np.arange(i0, i1 + 1) * hop).astype(float)
        g = np.interp(np.arange(len(y)), frame_pos, gain_db, left=gain_db[0], right=gain_db[-1])
        y = y * (10 ** (g / 20))
    return _resample(np.clip(y, -1, 1).astype(np.float32), WORLD_SR, sr)


def smooth_settings(smooth):
    """smooth 0..1 (user slider 'ความนุ่มนวล') -> how gently the dub follows the actor.
    0 = quick & lively, 1 = very calm. Default 0.5 ~ 400 ms averaging, max 10 semitones / s."""
    s = float(np.clip(smooth, 0.0, 1.0))
    return {"avg_ms": 150 + 500 * s,          # moving average of the actor's pitch
            "max_rate": 30 - 25 * s,          # semitones per second the dub may glide
            "range": 1.0 - 0.45 * s,          # how much of the actor's up/down swing is copied
            "env_ms": 150 + 400 * s}          # loudness averaging


def slew_limit(x, max_step):
    """Glide instead of jumping: change at most max_step per frame (forward-backward = no time lag)."""
    def one_pass(v):
        out = v.copy()
        for i in range(1, len(out)):
            d = out[i] - out[i - 1]
            if d > max_step:
                out[i] = out[i - 1] + max_step
            elif d < -max_step:
                out[i] = out[i - 1] - max_step
        return out
    return (one_pass(x) + one_pass(x[::-1])[::-1]) / 2


def clean_pitch(st, voiced, smooth):
    """Actor pitch track (semitones) -> calm melody: bridge gaps, drop tracker glitches (octave errors, music
    notes), average, compress the swing, limit the glide speed."""
    from scipy.ndimage import gaussian_filter1d, median_filter

    cfg = smooth_settings(smooth)
    idx = np.flatnonzero(voiced)
    full = np.interp(np.arange(len(st)), idx, st[idx])
    local = median_filter(full, size=max(3, int(300 / FRAME_MS) | 1))  # 300 ms running median
    bad = np.abs(full - local) > 5.0  # > 5 semitones away from its neighbourhood = a glitch, not speech
    full[bad] = local[bad]
    full = gaussian_filter1d(full, cfg["avg_ms"] / FRAME_MS / 2.355)  # FWHM = avg_ms
    centre = float(np.median(full[voiced])) if voiced.any() else float(np.median(full))
    full = centre + np.clip((full - centre) * cfg["range"], -6.0, 6.0)
    return slew_limit(full, cfg["max_rate"] * FRAME_MS / 1000.0), centre


def analyse_dub(dub, sr):
    """WORLD analysis of the AI voice, done once when the line is synthesized (render later is fast)."""
    import pyworld as pw

    x = _resample(dub, sr, WORLD_SR).astype(np.float64)
    f0, t, rms = _frames(x, WORLD_SR)
    c = _contour(f0, rms)
    if c is None:
        return None
    return {"x": x, "f0": f0, "t": t, "rms": rms, "c": c,
            "sp": pw.cheaptrick(x, f0, t, WORLD_SR), "ap": pw.d4c(x, f0, t, WORLD_SR)}


def render_realtime(meta, actor_f0, actor_db, sr, strength=1.0, shift_st=0.0, dynamics=0.7, formant_follow=0.35,
                    fallback_f0=None, smooth=0.5, level_hint=None):
    """Re-voice the AI line so that at every 5 ms frame it follows the actor at the SAME moment of the movie
    (actor_f0/actor_db are the tracker's values for exactly the time this line will be heard).
    Fast syllable movement of the AI voice (Thai tones) is kept on top of the actor's pitch."""
    import pyworld as pw
    from scipy.ndimage import gaussian_filter1d

    f0, c = meta["f0"], meta["c"]
    n = len(f0)
    a_f0, a_db = np.zeros(n), np.full(n, -120.0)
    m = min(n, len(actor_f0))
    a_f0[:m], a_db[:m] = actor_f0[:m], actor_db[:m]

    voiced = f0 > 0
    st = 12 * np.log2(np.where(voiced, f0, 1.0))
    i0, i1 = c["i0"], c["i1"]
    dub_mel = np.interp(np.arange(n), np.arange(i0, i1 + 1), c["melody"])

    # actor's pitch at each moment -> a calm melody (averaged, glitch-free, gliding, not jumping)
    cfg = smooth_settings(smooth)
    a_voiced = (a_f0 > 0) & (a_db > max(-55.0, float(a_db.max()) - 30.0))
    centre = None
    if a_voiced.sum() >= 8:
        a_st, centre = clean_pitch(12 * np.log2(np.where(a_f0 > 0, a_f0, 1.0)), a_voiced, smooth)
        if level_hint is not None:  # keep the voice level continuous with the previous lines (no jump per line)
            a_st = a_st + 0.35 * (level_hint - centre)
            centre = 0.65 * centre + 0.35 * level_hint
    elif fallback_f0:  # actor silent here (dub ran on after the line): stay at their recent pitch
        a_st = np.full(n, 12 * np.log2(fallback_f0))
    else:
        a_st = dub_mel.copy()

    target = dub_mel + strength * (a_st - dub_mel) + shift_st
    move = float(np.mean((target - dub_mel)[voiced])) if voiced.any() else 0.0
    detail = st - dub_mel  # the AI voice's own syllable-level movement (Thai tones) - kept
    detail[np.abs(detail) > 6.0] = 0.0  # ...except pitch-tracker glitches, which would sound like a crack
    new_st = target + detail
    new_f0 = np.where(voiced, 2 ** (new_st / 12), 0.0)
    new_f0[voiced] = medfilt(new_f0, 3)[voiced]
    sp = _warp_formants(meta["sp"], float(np.clip(2 ** (move * formant_follow / 12), 0.82, 1.22)))
    y = pw.synthesize(new_f0, sp, meta["ap"], WORLD_SR, FRAME_MS)
    x = meta["x"]
    y = y[: len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))

    # loudness at each moment follows the actor (shout -> louder, mumble -> softer), overall level too
    env_sigma = cfg["env_ms"] / FRAME_MS / 2.355
    d_db = gaussian_filter1d(20 * np.log10(meta["rms"] + 1e-6), env_sigma)
    a_env = gaussian_filter1d(a_db, env_sigma)
    gain_db = np.zeros(n)
    if a_voiced.sum() >= 8:
        a_ref = float(np.median(a_db[a_voiced]))
        d_ref = float(np.median(d_db[voiced])) if voiced.any() else float(np.median(d_db))
        rel = (a_env - a_ref) - (d_db - d_ref)
        rel[~a_voiced] = 0.0
        rel = gaussian_filter1d(rel, env_sigma)
        # gentle loudness: max +-5 dB, changing at most ~20 dB/s
        gain_db = slew_limit(np.clip(dynamics * strength * rel, -5.0, 5.0), 20.0 * FRAME_MS / 1000.0)
    hop = int(WORLD_SR * FRAME_MS / 1000)
    g = np.interp(np.arange(len(y)), np.arange(n) * hop, gain_db)
    y = y * (10 ** (g / 20))
    return _resample(np.clip(y, -1, 1).astype(np.float32), WORLD_SR, sr), {
        "centre": centre,
        "actor_hz": float(2 ** (np.median(a_st[voiced]) / 12)) if voiced.any() else None,
        "range": float(np.percentile(a_st, 95) - np.percentile(a_st, 5)) if a_voiced.sum() >= 8 else 0.0}


class VoiceMatcher:
    def __init__(self, ring, out_lang="th", mode="tune", device="cuda", tau=0.3, sr=48000, log=print,
                 strength=1.0, shift_st=0.0):
        self.ring, self.out_lang, self.mode, self.sr, self.tau, self.log = ring, out_lang, mode, sr, tau, log
        self.strength, self.shift_st = strength, shift_st  # live-adjustable from the player window
        self.dynamics = 0.7  # how much the dub follows the actor's loud/soft moments
        self.smooth = 0.5  # 0 = lively/quick, 1 = calm (pitch averaging + glide speed limit)
        self.level_ema = None  # running voice level across lines (semitones)
        self.level_by_speaker = {}  # the same, per character (speaker id from speakers.py)
        from .prosody_tracker import ProsodyTracker

        # real-time tone of the film audio; keeps as much history as the audio buffer (covers a 2+ min delay)
        self.tracker = ProsodyTracker(ring, keep_seconds=ring.size / ring.sr) if ring is not None else None
        if self.tracker is not None:
            self.tracker.start()
        self.lock = threading.Lock()
        self.model = None
        self.timbre_on = mode == "timbre"  # toggled live with V in the player
        try:  # load it anyway so V can switch timbre copy on/off while watching
            self._load_openvoice(device)
        except Exception as e:
            self.log(f"[voice] OpenVoice not available ({e!r}) - pitch tuning only")
            self.timbre_on = False

    # ---------- the actor's audio of this line ----------
    def reference(self, utt, text_len):
        """Actor's original audio for this line (mono). Waits until it has been captured."""
        start = utt.start
        if utt.end:
            end = min(utt.end, start + 6.0)
        else:  # subtitle mode: line length unknown -> estimate from the text (~14 chars/s)
            # the pitch level is clear after ~1.6 s; waiting longer would only add delay
            # (timbre copy needs a longer sample)
            end = start + min(4.0 if self.timbre_on else 1.6, max(1.2, text_len / 14.0))
        deadline = time.monotonic() + 6
        while (self.ring.latest_time() or 0) < end + 0.05 and time.monotonic() < deadline:
            time.sleep(0.05)
        n = int((end - start) * self.sr)
        if n <= 0:
            return None
        x = self.ring.read(start, n).mean(axis=1)
        return x if np.abs(x).max() > 1e-3 else None

    def adjust(self, strength=None, shift=None):
        if strength is not None:
            self.strength = float(np.clip(self.strength + strength, 0.0, 1.0))
        if shift is not None:
            self.shift_st = float(np.clip(self.shift_st + shift, -12, 12))

    # ---------- real-time mode ----------
    def prepare(self, dub, ref=None):
        """When the line is synthesized: optional timbre copy, then WORLD analysis for the later real-time render."""
        if self.timbre_on and self.model is not None and ref is not None and len(ref) > self.sr * 0.5:
            try:
                dub = self.convert_timbre(dub, ref)
            except Exception as e:
                self.log(f"[voice] timbre error: {e!r}")
        try:
            return dub, analyse_dub(dub, self.sr)
        except Exception as e:
            self.log(f"[voice] analysis error: {e!r}")
            return dub, None

    def render(self, dub, meta, play_at):
        """Called just before the line is heard: follow the actor's tone at exactly that moment of the movie."""
        if meta is None or self.tracker is None:
            return dub, None
        n = len(meta["f0"])
        a_f0, a_db = self.tracker.window(play_at, n)
        recent = self.tracker.at(play_at - 0.5, span=3.0) or None
        spk = meta.get("speaker") if isinstance(meta, dict) else None
        if spk is not None:  # per character: never drag one person's voice level into the next
            self.level_ema = self.level_by_speaker.get(spk)
        out, info = render_realtime(meta, a_f0, a_db, self.sr, strength=self.strength, shift_st=self.shift_st,
                                    dynamics=self.dynamics, fallback_f0=recent, smooth=self.smooth,
                                    level_hint=self.level_ema)
        if info and info.get("centre") is not None:  # running voice level -> next line starts where this one was
            c = info["centre"]
            self.level_ema = c if self.level_ema is None or abs(c - self.level_ema) > 7 else \
                0.6 * self.level_ema + 0.4 * c  # a big jump = another speaker: don't drag their level along
            if spk is not None:
                self.level_by_speaker[spk] = self.level_ema
        # overall level: as loud as the actor, but clearly audible over the ducked original
        r_out = speech_rms(out)
        v = a_db[a_db > max(-55.0, float(a_db.max()) - 30.0)]
        if len(v) and r_out > 1e-4:
            r_actor = 10 ** (float(np.median(v)) / 20)
            out = np.clip(out * max(0.6, min(2.0, r_actor * 1.3 / r_out)), -1, 1).astype(np.float32)
        return out, info

    def analyse(self, ref, whole_line=True):
        """How the actor said this line (melody + loudness over time). If we only heard part of the line
        (end unknown), use just the typical pitch - stretching a partial melody over the line would be wrong."""
        p = actor_prosody(ref, self.sr) if ref is not None else None
        if p is not None and not whole_line:
            p["melody"] = np.full(8, np.median(p["melody"]))
            p["env"] = np.zeros(8)
        info = {"f0": p["f0"] if p else None, "prosody": p}
        if p is not None:
            info["range"] = float(np.percentile(p["melody"], 95) - np.percentile(p["melody"], 5))
        return info

    def finish(self, dub, ref, info):
        """Auto-tune the AI voice to the actor's melody/dynamics, optional timbre copy, loudness match."""
        out = dub
        if len(out) and (info.get("prosody") is not None or self.shift_st):
            try:
                out = autotune(out, self.sr, info.get("prosody"), strength=self.strength,
                               shift_st=self.shift_st, dynamics=self.dynamics)
            except Exception as e:  # never lose the line because of DSP
                self.log(f"[voice] autotune error: {e!r}")
        if self.timbre_on and self.model is not None and ref is not None and len(ref) > self.sr * 0.5 and len(out):
            try:
                out = self.convert_timbre(out, ref)
            except Exception as e:
                self.log(f"[voice] timbre error: {e!r}")
        if ref is not None and len(out):
            r_ref, r_out = speech_rms(ref), speech_rms(out)
            if r_ref > 1e-3 and r_out > 1e-4:
                # follow the actor's loudness, but keep the dub clearly audible over the ducked original
                gain = max(0.6, min(2.0, (r_ref * 1.3) / r_out))
                out = np.clip(out * gain, -1, 1)
        return out.astype(np.float32)

    # ---------- optional: OpenVoice timbre ----------
    def _load_openvoice(self, device):
        import torch
        from huggingface_hub import hf_hub_download
        from openvoice.mel_processing import spectrogram_torch
        from openvoice.models import SynthesizerTrn

        cfg_path = hf_hub_download("myshell-ai/OpenVoiceV2", "converter/config.json")
        ckpt_path = hf_hub_download("myshell-ai/OpenVoiceV2", "converter/checkpoint.pth")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        d = cfg["data"]
        self.torch, self.spectrogram_torch = torch, spectrogram_torch
        self.device = device if torch.cuda.is_available() else "cpu"
        self.ov_sr, self.fl, self.hop, self.win = d["sampling_rate"], d["filter_length"], d["hop_length"], d["win_length"]
        self.model = SynthesizerTrn(0, self.fl // 2 + 1, n_speakers=d["n_speakers"], **cfg["model"]).to(self.device).eval()
        state = torch.load(ckpt_path, map_location=self.device)
        self.model.load_state_dict(state["model"], strict=False)

    def _spec(self, wav_ov):
        y = self.torch.from_numpy(wav_ov).float().to(self.device).unsqueeze(0)
        return self.spectrogram_torch(y, self.fl, self.ov_sr, self.hop, self.win, center=False)

    def _embed(self, wav_ov):
        spec = self._spec(wav_ov)
        return self.model.ref_enc(spec.transpose(1, 2)).unsqueeze(-1)

    def speaker_embedding(self, audio):
        """Timbre fingerprint of a voice (who is speaking), or None if OpenVoice isn't loaded."""
        if self.model is None:
            return None
        from .gpu import LOCK as GPU

        with self.lock, GPU, self.torch.no_grad():
            e = self._embed(_resample(np.asarray(audio, np.float32), self.sr, self.ov_sr))
            return e.float().cpu().numpy().ravel()

    def convert_timbre(self, dub, ref):
        with self.lock, self.torch.no_grad():
            d = _resample(dub, self.sr, self.ov_sr)
            src_se, tgt_se = self._embed(d), self._embed(_resample(ref, self.sr, self.ov_sr))
            spec = self._spec(d)
            lengths = self.torch.LongTensor([spec.size(-1)]).to(self.device)
            out = self.model.voice_conversion(spec, lengths, sid_src=src_se, sid_tgt=tgt_se, tau=self.tau)[0][0, 0]
            return _resample(out.float().cpu().numpy(), self.ov_sr, self.sr)

#!/usr/bin/env python3
"""Synthesize a warm, studio-mastered 48 kHz stereo ambient electronic soundtrack."""

import math
from pathlib import Path
import wave
import numpy as np

SR = 48000


def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def one_pole_lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    """Fast IIR 2-pole warm analog-style low-pass filter."""
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    dt = 1.0 / sr
    alpha = dt / (rc + dt)
    out = np.empty_like(sig)
    y1 = 0.0
    y2 = 0.0
    for pass_idx in range(2):
        src = sig if pass_idx == 0 else out
        y = 0.0
        # Vectorized chunk loop via scipy-free lfilter approximation
        # Since 48k * 52s = 2.5M samples, run in pure C-speed via cumulative block or decimated envelope:
        break
    # Fast FFT spectral low-pass with smooth rolloff (instantaneous in numpy for 2.5M samples!)
    freqs = np.fft.rfftfreq(len(sig), d=1.0 / sr)
    H = 1.0 / (1.0 + (freqs / cutoff_hz) ** 4)
    return np.fft.irfft(np.fft.rfft(sig) * H, n=len(sig))


def stereo_reverb_delay(left: np.ndarray, right: np.ndarray, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    """Lush ping-pong stereo delay + diffused hall tail."""
    out_l = left.copy()
    out_r = right.copy()
    taps = [
        (int(0.375 * sr), 0.28, True),
        (int(0.500 * sr), 0.24, False),
        (int(0.750 * sr), 0.16, True),
        (int(1.125 * sr), 0.11, False),
        (int(1.610 * sr), 0.07, True),
    ]
    for delay_samples, gain, swap in taps:
        if delay_samples < len(left):
            if swap:
                out_l[delay_samples:] += right[:-delay_samples] * gain
                out_r[delay_samples:] += left[:-delay_samples] * gain
            else:
                out_l[delay_samples:] += left[:-delay_samples] * gain
                out_r[delay_samples:] += right[:-delay_samples] * gain
    return out_l, out_r


def generate_soundtrack(out_wav: Path, duration_s: float = 50.0) -> Path:
    n = int(duration_s * SR)
    t = np.arange(n, dtype=np.float64) / SR

    # 96 BPM -> 1 beat = 0.625s, 1 bar (4 beats) = 2.5s, 4-bar cycle = 10.0s
    beat_s = 0.625
    bar_s = 2.5

    # Lush 4-bar chord progression: Bbmaj9 -> Dm9 -> Fmaj9 -> Cadd9
    chords = [
        (46, [58, 65, 69, 72, 74]),  # Bb1 bass + Bb3, F4, A4, C5, D5
        (38, [57, 62, 65, 69, 76]),  # D1  bass + A3, D4, F4, A4, E5
        (41, [57, 60, 65, 67, 76]),  # F1  bass + A3, C4, F4, G4, E5
        (36, [55, 60, 64, 67, 74]),  # C1  bass + G3, C4, E4, G4, D5
    ]

    pad_l = np.zeros(n, dtype=np.float64)
    pad_r = np.zeros(n, dtype=np.float64)
    bass = np.zeros(n, dtype=np.float64)

    num_bars = int(math.ceil(duration_s / bar_s))
    for b_idx in range(num_bars):
        start_i = int(b_idx * bar_s * SR)
        end_i = min(n, int((b_idx + 1.18) * bar_s * SR))  # slight legato overlap
        if start_i >= n:
            break
        seg_len = end_i - start_i
        st = np.arange(seg_len, dtype=np.float64) / SR

        # Smooth attack/release envelope per bar
        env = np.ones(seg_len, dtype=np.float64)
        att = min(seg_len, int(0.45 * SR))
        rel = min(seg_len, int(0.55 * SR))
        env[:att] = 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, att))
        env[-rel:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, rel))

        bass_midi, notes = chords[b_idx % len(chords)]

        # Warm Sub + 2nd harmonic bass
        bf = midi_to_hz(bass_midi)
        b_wave = (0.78 * np.sin(2 * math.pi * bf * st) + 0.22 * np.sin(4 * math.pi * bf * st)) * env
        bass[start_i:end_i] += b_wave * 0.28

        # Stereo Detuned Analog Poly-Pad (Rich saw-like 4 harmonics per voice, spread L/R)
        for v_i, note in enumerate(notes):
            f0 = midi_to_hz(note)
            detune_l = f0 * (1.0 - 0.0022 * ((v_i % 2) + 0.5))
            detune_r = f0 * (1.0 + 0.0024 * ((v_i % 2) + 0.5))
            ph_l = 0.7 * v_i
            ph_r = 1.9 * v_i
            vl = (
                np.sin(2 * math.pi * detune_l * st + ph_l)
                + 0.42 * np.sin(4 * math.pi * detune_l * st + ph_l)
                + 0.18 * np.sin(6 * math.pi * detune_l * st)
            )
            vr = (
                np.sin(2 * math.pi * detune_r * st + ph_r)
                + 0.42 * np.sin(4 * math.pi * detune_r * st + ph_r)
                + 0.18 * np.sin(6 * math.pi * detune_r * st)
            )
            pan_l = 0.68 if v_i % 2 == 0 else 0.38
            pan_r = 0.38 if v_i % 2 == 0 else 0.68
            pad_l[start_i:end_i] += vl * env * 0.055 * pan_l
            pad_r[start_i:end_i] += vr * env * 0.055 * pan_r

    # Filter pad warmly + add gentle LFO breathing
    lfo = 0.82 + 0.18 * np.sin(2 * math.pi * 0.2 * t)
    pad_l = one_pole_lowpass(pad_l, 980.0) * lfo
    pad_r = one_pole_lowpass(pad_r, 980.0) * lfo

    # Crystalline Rhodes / Glass Bell Arpeggio (8th notes = 0.3125s)
    arp_l = np.zeros(n, dtype=np.float64)
    arp_r = np.zeros(n, dtype=np.float64)
    step_s = beat_s / 2.0
    arp_pattern = [0, 2, 3, 4, 2, 4, 3, 1]
    num_steps = int(duration_s / step_s)

    for s_idx in range(4, num_steps - 4):  # enter gracefully after 1.25s
        s_start = int(s_idx * step_s * SR)
        note_dur = min(n - s_start, int(0.85 * SR))
        if note_dur <= 0:
            break
        bar_num = int((s_idx * step_s) / bar_s)
        _, chord_notes = chords[bar_num % len(chords)]
        deg = arp_pattern[s_idx % len(arp_pattern)]
        midi_n = chord_notes[deg % len(chord_notes)] + (12 if s_idx % 8 == 5 else 0)
        freq = midi_to_hz(midi_n)

        nt = np.arange(note_dur, dtype=np.float64) / SR
        # Soft FM Rhodes bell tone (carrier + gentle decaying 2x modulator)
        mod = 0.65 * np.exp(-nt * 9.0) * np.sin(2 * math.pi * (freq * 2.0) * nt)
        bell = np.sin(2 * math.pi * freq * nt + mod) * np.exp(-nt * 3.8)
        # Soft 6ms attack so zero clicks
        att_n = min(note_dur, int(0.008 * SR))
        bell[:att_n] *= np.linspace(0, 1, att_n)

        pan = 0.5 + 0.32 * math.sin(s_idx * 0.9)
        arp_l[s_start : s_start + note_dur] += bell * 0.085 * pan
        arp_r[s_start : s_start + note_dur] += bell * 0.085 * (1.0 - pan)

    arp_l, arp_r = stereo_reverb_delay(arp_l, arp_r)

    # Subtle Felt Cinematic Pulse on Beats (enters at 4.5s when real Blender demo begins!)
    pulse = np.zeros(n, dtype=np.float64)
    num_beats = int(duration_s / beat_s)
    for beat_i in range(7, num_beats - 4):
        if beat_i % 2 != 0 and beat_i % 8 != 7:
            continue
        p_start = int(beat_i * beat_s * SR)
        p_len = min(n - p_start, int(0.24 * SR))
        if p_len <= 0:
            break
        pt = np.arange(p_len, dtype=np.float64) / SR
        # Pitch-swept soft felt kick (95 Hz -> 44 Hz)
        phase = 2 * math.pi * (44.0 * pt + (51.0 / 22.0) * (1.0 - np.exp(-22.0 * pt)))
        thump = np.sin(phase) * np.exp(-pt * 14.0)
        att_p = min(p_len, int(0.004 * SR))
        thump[:att_p] *= np.linspace(0, 1, att_p)
        pulse[p_start : p_start + p_len] += thump * (0.16 if beat_i % 2 == 0 else 0.09)

    mix_l = pad_l + arp_l + bass + pulse
    mix_r = pad_r + arp_r + bass + pulse

    # Master fade-in (1.4s) & fade-out (3.2s) + soft saturation limiter
    fade_in = min(n, int(1.4 * SR))
    fade_out = min(n, int(3.2 * SR))
    mix_l[:fade_in] *= np.linspace(0.0, 1.0, fade_in) ** 1.5
    mix_r[:fade_in] *= np.linspace(0.0, 1.0, fade_in) ** 1.5
    mix_l[-fade_out:] *= np.linspace(1.0, 0.0, fade_out) ** 1.8
    mix_r[-fade_out:] *= np.linspace(1.0, 0.0, fade_out) ** 1.8

    peak = max(1e-6, float(max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r)))))
    target_amp = 0.28  # ~ -11 dBFS pleasant background level
    mix_l = np.tanh((mix_l / peak) * 1.15) * target_amp
    mix_r = np.tanh((mix_r / peak) * 1.15) * target_amp

    stereo_int16 = np.empty((n, 2), dtype=np.int16)
    stereo_int16[:, 0] = np.clip(mix_l * 32767.0, -32767, 32767).astype(np.int16)
    stereo_int16[:, 1] = np.clip(mix_r * 32767.0, -32767, 32767).astype(np.int16)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(stereo_int16.tobytes())

    print(f"[Audio] Generated stereo soundtrack: {out_wav} ({duration_s:.1f}s)")
    return out_wav


if __name__ == "__main__":
    generate_soundtrack(Path("/home/boxd/openui-blender/dist/soundtrack.wav"), 50.0)

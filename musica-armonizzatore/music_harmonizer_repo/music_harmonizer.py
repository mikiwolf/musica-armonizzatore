# Copyright (C) 2026 Mikiwolf
# SPDX-License-Identifier: GPL-3.0-or-later

import tkinter as tk
import tkinter.ttk as ttk
from tkinter import messagebox, filedialog, simpledialog
import pygame
import re
import shutil
import os
import tempfile
import math
from fractions import Fraction
from mido import Message, MidiFile, MidiTrack, MetaMessage, bpm2tempo
from pitch_timing import calculate_pitch_timing, compute_progressive_durations_ms
from sequencer_midi import (
    DEFAULT_MIDI_OUTPUTS,
    GENERAL_MIDI_PROGRAM_CHOICES,
    MIDI_OUTPUT_CHANNELS,
    MIDI_OUTPUT_ROLES,
    MELODY_OUTPUT_ROLES,
    MidiOutputConfig,
    format_general_midi_program,
    get_general_midi_program,
    resolve_midi_output,
    validate_midi_output_config,
)


SEQUENCER_RUBATO_TARGETS = ("1/2", "1/4", "1/8", "1/16")
SEQUENCER_HARMONIC_PRESETS = {
    "Pop: I–V–vi–IV": (1, 5, 6, 4),
    "Pop minore: i–VI–III–VII": (1, 6, 3, 7),
    "Rock: I–IV–V–I": (1, 4, 5, 1),
    "Rock mixolidio: I–♭VII–IV–I": (1, 7, 4, 1),
    "Heavy metal: i–VI–VII–i": (1, 6, 7, 1),
    "Darkwave: i–VI–III–VII": (1, 6, 3, 7),
    "Reggae: I–V–vi–IV": (1, 5, 6, 4),
    "Reggaeton: i–VI–III–VII": (1, 6, 3, 7),
    "Blues maggiore, 12 battute": (1, 1, 1, 1, 4, 4, 1, 1, 5, 4, 1, 5),
    "Blues minore, 12 battute": (1, 1, 1, 1, 4, 4, 1, 1, 5, 4, 1, 5),
    "Jazz: ii–V–I": (2, 5, 1),
    "Jazz: ii–V–I–vi": (2, 5, 1, 6),
    "Turnaround: I–vi–ii–V": (1, 6, 2, 5),
    "Doo-wop: I–vi–IV–V": (1, 6, 4, 5),
}
SEQUENCER_CADENCE_PRESETS = {
    "Tritono: 5b → 1": "1(1 4 2 5b 1)",
    "Tritono: ii–V–bII–I": "1(2 5 5b 1) 2(1)",
    "Tritono: due battute": "1(1 6 2 5b) 2(1 4 2 5b)",
    "Tritono: doppio passaggio cromatico": "1(1 4 5 5b 1)",
    "Servizio: 4# → 1": "2(2 4# 1)",
    "Servizio: 4# → 5 → 1": "1(1 6 4# 5) 2(1)",
    "Servizio: 5# → 6 → ii → V": "1(1 5# 6 2) 2(5 1)",
    "Approccio cromatico misto: # e b": "1(1 2# 3 4 4# 5 5b 1)",
}

SEQUENCER_CHORD_DURATIONS = {
    "1/1": 4.0,
    "1/2": 2.0,
    "1/4": 1.0,
    "1/8": 0.5,
}

SEQUENCER_CHORD_PAUSES = {
    "Nessuna": 0.0,
    "1/8": 0.5,
    "1/4": 1.0,
    "1/2": 2.0,
}
SEQUENCER_MAX_BARS = 32
SEQUENCER_MAX_CHORDS_PER_BAR = 8
SEQUENCER_MAX_NOTES_PER_BAR = 32
SEQUENCER_MAX_MELODY_DEGREE = 24
SEQUENCER_MAX_LOOP_BARS = 4


def _validate_shepard_velocity(value, name):
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 1 <= value <= 127
    ):
        raise ValueError(f"{name} deve essere un valore MIDI compreso tra 1 e 127")
    return value


def normalize_shepard_root(root_midi):
    if isinstance(root_midi, int) and not isinstance(root_midi, bool):
        if not 0 <= root_midi <= 127:
            raise ValueError("root_midi deve essere compreso tra 0 e 127")
        return root_midi
    if not isinstance(root_midi, str):
        raise ValueError("root_midi deve essere una nota o un numero MIDI")
    match = re.fullmatch(r"\s*([A-Ga-g])([#b]?)(-?\d+)?\s*", root_midi)
    if match is None:
        raise ValueError("Nota fondamentale non valida")
    pitch_classes = {
        "C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11,
    }
    pitch_class = pitch_classes[match.group(1).upper()]
    if match.group(2) == "#":
        pitch_class += 1
    elif match.group(2) == "b":
        pitch_class -= 1
    octave = int(match.group(3)) if match.group(3) is not None else 4
    midi_note = (octave + 1) * 12 + pitch_class
    if not 0 <= midi_note <= 127:
        raise ValueError("root_midi deve essere compreso tra 0 e 127")
    return midi_note


def normalize_shepard_pitch_sources(pitch_sources):
    if not isinstance(pitch_sources, (list, tuple, set)):
        raise ValueError("pitch_sources deve essere una sequenza di altezze")
    normalized = set()
    for pitch in pitch_sources:
        if isinstance(pitch, bool) or not isinstance(pitch, int):
            raise ValueError("Le altezze devono essere numeri interi")
        if not 0 <= pitch <= 12:
            raise ValueError("Le pitch class o gli intervalli devono essere compresi tra 0 e 12")
        normalized.add(pitch % 12)
    if not normalized:
        raise ValueError("pitch_sources deve contenere almeno un'altezza")
    return sorted(normalized)


def generate_shepard_step(
    root_midi,
    pitch_sources,
    step_index=0,
    direction="ascendente",
    step_semitones=1,
    octave_offsets=(-2, -1, 0, 1, 2),
    central_octave=0,
    spread=1.2,
    min_vel=12,
    max_vel=120,
):
    root = normalize_shepard_root(root_midi)
    pitch_classes = normalize_shepard_pitch_sources(pitch_sources)
    if isinstance(step_index, bool) or not isinstance(step_index, int) or step_index < 0:
        raise ValueError("step_index deve essere un intero maggiore o uguale a zero")
    if direction not in ("ascendente", "discendente"):
        raise ValueError("direction deve essere ascendente o discendente")
    if (
        isinstance(step_semitones, bool)
        or not isinstance(step_semitones, int)
        or step_semitones == 0
    ):
        raise ValueError("step_semitones deve essere un intero diverso da zero")
    if not isinstance(octave_offsets, (list, tuple, set)):
        raise ValueError("octave_offsets deve essere una sequenza")
    offsets = []
    for octave in octave_offsets:
        if isinstance(octave, bool) or not isinstance(octave, int):
            raise ValueError("Gli ottavi sovrapposti devono essere interi")
        offsets.append(octave)
    if not offsets:
        raise ValueError("octave_offsets deve contenere almeno un ottava")
    if (
        isinstance(central_octave, bool)
        or not isinstance(central_octave, int)
        or central_octave not in offsets
    ):
        raise ValueError("central_octave deve essere presente in octave_offsets")
    if (
        isinstance(spread, bool)
        or not isinstance(spread, (int, float))
        or not math.isfinite(spread)
        or spread <= 0
    ):
        raise ValueError("spread deve essere un numero finito maggiore di zero")
    min_velocity = _validate_shepard_velocity(min_vel, "min_vel")
    max_velocity = _validate_shepard_velocity(max_vel, "max_vel")
    if min_velocity > max_velocity:
        raise ValueError("min_vel non puo essere maggiore di max_vel")

    sign = 1 if direction == "ascendente" else -1
    base = root + sign * step_index * step_semitones
    moving_center = central_octave - sign * step_index * step_semitones / 12
    result = {}
    for pitch_class in pitch_classes:
        for octave in offsets:
            midi_note = base + pitch_class + octave * 12
            if 0 <= midi_note <= 127:
                distance = octave - moving_center
                envelope = math.exp(-0.5 * (distance / spread) ** 2)
                velocity = round(min_velocity + (max_velocity - min_velocity) * envelope)
                velocity = max(min_velocity, min(max_velocity, velocity))
                result[midi_note] = max(result.get(midi_note, 0), velocity)
    return [(midi_note, result[midi_note]) for midi_note in sorted(result)]


def generate_shepard_sequence(
    root_midi,
    pitch_sources,
    steps,
    direction="ascendente",
    step_semitones=1,
    octave_offsets=(-2, -1, 0, 1, 2),
    central_octave=0,
    spread=1.2,
    min_vel=12,
    max_vel=120,
):
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
        raise ValueError("steps deve essere un intero maggiore o uguale a uno")
    return [
        generate_shepard_step(
            root_midi,
            pitch_sources,
            step_index=index,
            direction=direction,
            step_semitones=step_semitones,
            octave_offsets=octave_offsets,
            central_octave=central_octave,
            spread=spread,
            min_vel=min_vel,
            max_vel=max_vel,
        )
        for index in range(steps)
    ]


def _parse_shepard_beats(value, beats_per_bar, name):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Fraction)):
        raise ValueError(f"{name} non valido")
    try:
        beat = Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"{name} non valido") from exc
    if beat.denominator and beat < 0:
        raise ValueError(f"{name} non puo essere negativo")
    return beat


def _parse_shepard_chord_fraction(value, beats_per_bar):
    if value == "1/1":
        return Fraction(beats_per_bar)
    if not isinstance(value, str):
        raise ValueError("durata o pausa dell'accordo non valida")
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", value)
    if match is None or int(match.group(2)) == 0:
        raise ValueError("durata o pausa dell'accordo non valida")
    return Fraction(int(match.group(1)), int(match.group(2))) * beats_per_bar


def extract_shepard_scale_weights(
    scale_intervals_by_bar,
    root_midi,
    beats_per_bar=4,
    start_bar=1,
    end_bar=None,
    start_beat=None,
    end_beat=None,
):
    if (
        isinstance(beats_per_bar, bool)
        or not isinstance(beats_per_bar, (int, float))
        or beats_per_bar <= 0
    ):
        raise ValueError("beats_per_bar deve essere maggiore di zero")
    if isinstance(start_bar, bool) or not isinstance(start_bar, int) or start_bar < 1:
        raise ValueError("start_bar deve essere una battuta valida")
    if end_bar is None:
        end_bar = len(scale_intervals_by_bar)
    if isinstance(end_bar, bool) or not isinstance(end_bar, int):
        raise ValueError("end_bar deve essere una battuta valida")
    if end_bar < start_bar or end_bar > len(scale_intervals_by_bar):
        raise ValueError("Intervallo di battute non valido")
    root = normalize_shepard_root(root_midi)
    if start_beat is None:
        start_beat = Fraction(1)
    if end_beat is None:
        end_beat = Fraction(beats_per_bar)
    start_fraction = _parse_shepard_beats(start_beat, beats_per_bar, "start_beat")
    end_fraction = _parse_shepard_beats(end_beat, beats_per_bar, "end_beat")
    if start_fraction < 1 or end_fraction < 1:
        raise ValueError("Le frazioni di battuta devono iniziare da 1")
    if start_fraction > beats_per_bar or end_fraction > beats_per_bar:
        raise ValueError("Le frazioni di battuta superano la battuta")

    weights = {}
    for bar_index in range(start_bar - 1, end_bar):
        selected_start = start_fraction - 1 if bar_index == start_bar - 1 else Fraction(0)
        selected_end = end_fraction - 1 if bar_index == end_bar - 1 else Fraction(beats_per_bar)
        overlap = max(Fraction(0), selected_end - selected_start)
        if overlap <= 0:
            continue
        intervals = normalize_shepard_pitch_sources(scale_intervals_by_bar[bar_index])
        for interval in intervals:
            pitch_class = (root % 12 + interval) % 12
            weights[pitch_class] = weights.get(pitch_class, Fraction(0)) + overlap
    if not weights:
        raise ValueError("Nessuna altezza presente nel tratto selezionato")
    return {
        "root_midi": root,
        "pitch_classes": sorted(weights),
        "weights": {pitch: float(weight) for pitch, weight in weights.items()},
        "interval_weights": {
            ((pitch - root % 12) % 12): float(weight)
            for pitch, weight in weights.items()
        },
    }


def extract_shepard_chord_weights(
    chord_slots,
    bar_scales,
    beats_per_bar=4,
    start_bar=1,
    end_bar=None,
    start_beat=None,
    end_beat=None,
    chord_notes_by_slot=None,
    root_midi=None,
):
    if not isinstance(chord_slots, (list, tuple)):
        raise ValueError("chord_slots deve essere una sequenza")
    if not isinstance(bar_scales, (list, tuple)):
        raise ValueError("bar_scales deve essere una sequenza")
    if len(chord_slots) != len(bar_scales):
        raise ValueError("chord_slots e bar_scales devono avere la stessa lunghezza")
    if (
        isinstance(beats_per_bar, bool)
        or not isinstance(beats_per_bar, (int, float))
        or beats_per_bar <= 0
    ):
        raise ValueError("beats_per_bar deve essere maggiore di zero")
    beats_per_bar = Fraction(beats_per_bar)
    if isinstance(start_bar, bool) or not isinstance(start_bar, int) or start_bar < 1:
        raise ValueError("start_bar deve essere una battuta valida")
    if end_bar is None:
        end_bar = len(chord_slots)
    if isinstance(end_bar, bool) or not isinstance(end_bar, int):
        raise ValueError("end_bar deve essere una battuta valida")
    if end_bar < start_bar or end_bar > len(chord_slots):
        raise ValueError("Intervallo di battute non valido")
    start_fraction = Fraction(1) if start_beat is None else _parse_shepard_beats(
        start_beat, beats_per_bar, "start_beat"
    )
    end_fraction = beats_per_bar if end_beat is None else _parse_shepard_beats(
        end_beat, beats_per_bar, "end_beat"
    )
    if start_fraction < 1 or end_fraction < 1:
        raise ValueError("Le frazioni di battuta devono iniziare da 1")
    if start_fraction > beats_per_bar or end_fraction > beats_per_bar:
        raise ValueError("Le frazioni di battuta superano la battuta")

    weights = {}
    first_chord_root = None
    for bar_index in range(start_bar - 1, end_bar):
        bar_start = (bar_index - (start_bar - 1)) * beats_per_bar
        selected_start = start_fraction - 1 if bar_index == start_bar - 1 else Fraction(0)
        selected_end = end_fraction - 1 if bar_index == end_bar - 1 else beats_per_bar
        bar_scale = list(bar_scales[bar_index])
        elapsed = Fraction(0)
        for slot_index, slot in enumerate(chord_slots[bar_index]):
            if slot is None:
                continue
            if not isinstance(slot, (list, tuple)) or len(slot) not in (3, 4):
                raise ValueError("Dati accordo non validi")
            degree, duration, pause = slot[:3]
            alteration = slot[3] if len(slot) == 4 else 0
            if (
                isinstance(degree, bool)
                or not isinstance(degree, int)
                or not 0 <= degree < len(bar_scale) - 1
            ):
                raise ValueError("Grado accordo non valido")
            if isinstance(alteration, int) is False or alteration not in (-1, 0, 1):
                raise ValueError("Alterazione accordo non valida")
            duration_beats = _parse_shepard_chord_fraction(duration, beats_per_bar)
            pause_beats = (
                Fraction(0)
                if pause in ("Nessuna", None)
                else _parse_shepard_chord_fraction(pause, beats_per_bar)
            )
            active_start = elapsed + pause_beats
            active_end = active_start + duration_beats
            elapsed = active_end
            overlap_start = max(active_start, selected_start)
            overlap_end = min(active_end, selected_end)
            overlap = overlap_end - overlap_start
            if overlap <= 0:
                continue

            root_pitch = bar_scale[degree] + alteration
            if first_chord_root is None:
                first_chord_root = root_pitch
            key = (bar_index, slot_index)
            if isinstance(chord_notes_by_slot, dict) and key in chord_notes_by_slot:
                chord_pitches = chord_notes_by_slot[key]
            else:
                scale_size = len(bar_scale) - 1
                chord_indices = (
                    degree,
                    min(degree + 2, scale_size - 1),
                    min(degree + 4, scale_size - 1),
                )
                chord_pitches = [bar_scale[index] + alteration for index in chord_indices]
            for pitch in chord_pitches:
                if not isinstance(pitch, int) or not 0 <= pitch <= 127:
                    continue
                pitch_class = pitch % 12
                weights[pitch_class] = weights.get(pitch_class, Fraction(0)) + overlap
    if not weights:
        raise ValueError("Nessun accordo utile nel tratto selezionato")
    explicit_root = normalize_shepard_root(root_midi) if root_midi is not None else first_chord_root
    if explicit_root is None:
        raise ValueError("Non e stato trovato un accordo utile")
    pitch_classes = sorted(weights)
    interval_weights = {}
    for pitch in pitch_classes:
        interval = (pitch - explicit_root % 12) % 12
        interval_weights[interval] = interval_weights.get(interval, Fraction(0)) + weights[pitch]
    return {
        "root_midi": explicit_root,
        "pitch_classes": pitch_classes,
        "weights": {pitch: float(weight) for pitch, weight in weights.items()},
        "interval_weights": {
            interval: float(weight)
            for interval, weight in interval_weights.items()
        },
    }


def transpose_chord_notes(chord_notes, semitone_offset):
    if not isinstance(semitone_offset, int) or semitone_offset not in (-1, 0, 1):
        raise ValueError("L'alterazione deve essere -1, 0 o 1 semitono")
    transposed = [note + semitone_offset for note in chord_notes]
    if any(note < 0 or note > 127 for note in transposed):
        raise ValueError("L'accordo alterato contiene note fuori dal range MIDI")
    return transposed


class MusicHarmonizerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Music Harmonizer - Armonizzatore Musicale")
        self.root.geometry("1100x700")
        self.root.configure(bg="#f0f0f0")
        self._temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-")
        self._closed = False
        
        self.BPM = 90
        self.TPB = 480
        self.C = 60
        
        self.note_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
        self.note_italian = {
            '1': 'Do', '2': 'Re', '3': 'Mi', '4': 'Fa', 
            '5': 'Sol', '6': 'La', '7': 'Si'
        }
        self.scale_map = {
            'maggiore':[0,2,4,5,7,9,11,12],
            'minore_naturale':[0,2,3,5,7,8,10,12],
            'minore_armonica':[0,2,3,5,7,8,11,12],
            'minore_melodica':[0,2,3,5,7,9,11,12],
            'dorica':[0,2,3,5,7,9,10,12],
            'frigia':[0,1,3,5,7,8,10,12],
            'lidia':[0,2,4,6,7,9,11,12],
            'misolidia':[0,2,4,5,7,9,10,12],
            'locria':[0,1,3,5,6,8,10,12],
            'pentatonica_mag':[0,2,4,7,9,12],
            'pentatonica_min':[0,3,5,7,10,12],
            'blues':[0,3,5,6,7,10,12],
            'bebop_dominante':[0,2,4,5,7,9,10,11,12],
            'bebop_minore':[0,2,3,4,5,7,9,11,12],
            'diminuita':[0,2,3,5,6,8,9,11,12],
            'aumentata':[0,3,4,8,9,12],
            'toni_interi':[0,2,4,6,8,10,12],
            'hirajoshi':[0,2,3,7,8,12],
            'prometeo':[0,2,4,6,9,10,12],
            'araba':[0,2,3,5,7,8,11,12],
            'araba_maggiore':[0,2,4,5,7,8,11,12],
            'araba_minore':[0,2,3,5,7,8,10,12],
            'orientale':[0,1,4,5,7,8,11,12],
            'orientale_maggiore':[0,2,4,6,7,8,10,12],
            'orientale_minore':[0,2,3,6,7,8,10,12],
            'persiana':[0,1,4,5,7,8,11,12],
            'persiana_maggiore':[0,1,4,5,7,8,11,12],
            'persiana_minore':[0,1,3,5,6,8,10,12],
            'russa':[0,2,3,6,7,9,10,12],
            'russa_maggiore':[0,2,4,6,7,9,10,12],
            'russa_minore':[0,2,3,5,7,8,10,12],
            'rumena':[0,2,3,6,7,9,10,12],
            'rumena_maggiore':[0,2,3,6,7,9,10,12],
            'rumena_minore':[0,2,3,5,7,8,10,12],
            'ungherese':[0,2,3,6,7,8,11,12],
            'ungherese_maggiore':[0,2,4,6,7,8,11,12],
            'ungherese_minore':[0,2,3,6,7,8,11,12],
            'egizia':[0,2,4,5,8,10,12],
            'egizia_maggiore':[0,2,4,7,9,11,12],
            'egizia_minore':[0,2,3,7,9,10,12],
            'enigmatica':[0,1,4,6,8,10,11,12],
            'enigmatica_maggiore':[0,1,4,6,8,10,11,12],
            'enigmatica_minore':[0,2,3,6,8,9,10,12],
            'double_harmonic':[0,1,4,5,7,8,11,12],
            'double_harmonic_maggiore':[0,1,4,5,7,8,11,12],
            'double_harmonic_minore':[0,2,3,5,7,8,11,12],
            'napoletana':[0,1,3,5,7,8,10,12],
            'napoletana_maggiore':[0,1,3,5,7,8,10,12],
            'napoletana_minore':[0,1,3,5,7,8,10,12],
        }
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.frame_predefinite = ttk.Frame(self.notebook)
        self.notebook.add(self.frame_predefinite, text="📚 Scale Predefinite")
        self.setup_tab_predefinite()
        
        self.frame_personalizzate = ttk.Frame(self.notebook)
        self.notebook.add(self.frame_personalizzate, text="✏️ Note Musicali")
        self.setup_tab_note_musicali()

        self.frame_sequencer = ttk.Frame(self.notebook)
        self.notebook.add(self.frame_sequencer, text="🎼 Sequencer")
        self.setup_tab_sequencer()
        self.root.bind("<space>", self.toggle_sequencer_playback, add="+")
        
        self.audio_available = True
        self.audio_error = ""
        try:
            pygame.mixer.init()
        except Exception as exc:
            self.audio_available = False
            self.audio_error = str(exc)
            self.label_status = ttk.Label(self.frame_predefinite, text="⚠️ Audio non disponibile", foreground="orange", font=("Arial", 8))
            self.label_status.pack(fill=tk.X, pady=3)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self._closed:
            return

        self._closed = True
        try:
            try:
                if self.audio_available:
                    pygame.mixer.music.stop()
                    pygame.mixer.music.unload()
            finally:
                if self.audio_available:
                    pygame.mixer.quit()
        finally:
            try:
                self._temp_directory.cleanup()
            finally:
                self.root.destroy()
    
    def setup_tab_predefinite(self):
        main_frame = ttk.Frame(self.frame_predefinite)
        main_frame.pack(fill=tk.BOTH, expand=True)
        self.predefined_sections = ttk.Panedwindow(main_frame, orient=tk.VERTICAL)
        self.predefined_sections.pack(fill=tk.BOTH, expand=True)
        
        # ===== RIGA 1: TONO =====
        frame_tono = ttk.LabelFrame(self.predefined_sections, text="1. Tono", padding="5")
        self.predefined_sections.add(frame_tono, weight=1)
        
        ttk.Label(frame_tono, text="Base:").pack(side=tk.LEFT, padx=2)
        self.var_tono = tk.StringVar(value="C")
        combo_tono = ttk.Combobox(frame_tono, textvariable=self.var_tono, 
                                   values=self.note_names, state="readonly", width=4)
        combo_tono.pack(side=tk.LEFT, padx=2)
        
        # ===== RIGA 2: SCALA (2 colonne) =====
        frame_scala = ttk.LabelFrame(self.predefined_sections, text="2. Scala", padding="5")
        self.predefined_sections.add(frame_scala, weight=4)
        
        self.var_scala = tk.StringVar(value="maggiore")
        
        scales = [
            ("Maggiore", "maggiore"),
            ("Minore Nat.", "minore_naturale"),
            ("Minore Arm.", "minore_armonica"),
            ("Minore Mel.", "minore_melodica"),
            ("Dorica", "dorica"),
            ("Frigia", "frigia"),
            ("Lidia", "lidia"),
            ("Misolidia", "misolidia"),
            ("Locria", "locria"),
            ("Pent. Mag.", "pentatonica_mag"),
            ("Pent. Min.", "pentatonica_min"),
            ("Blues", "blues"),
            ("Bebop Dom.", "bebop_dominante"),
            ("Bebop Min.", "bebop_minore"),
            ("Diminuita", "diminuita"),
            ("Aumentata", "aumentata"),
            ("Toni interi", "toni_interi"),
            ("Hirajoshi", "hirajoshi"),
            ("Prometeo", "prometeo"),
            ("Araba Mag.", "araba_maggiore"),
            ("Araba Min.", "araba_minore"),
            ("Orientale Mag.", "orientale_maggiore"),
            ("Orientale Min.", "orientale_minore"),
            ("Persiana Mag.", "persiana_maggiore"),
            ("Persiana Min.", "persiana_minore"),
            ("Russa Mag.", "russa_maggiore"),
            ("Russa Min.", "russa_minore"),
            ("Rumena Mag.", "rumena_maggiore"),
            ("Rumena Min.", "rumena_minore"),
            ("Ungherese Mag.", "ungherese_maggiore"),
            ("Ungherese Min.", "ungherese_minore"),
            ("Egizia Mag.", "egizia_maggiore"),
            ("Egizia Min.", "egizia_minore"),
            ("Enigmatica Mag.", "enigmatica_maggiore"),
            ("Enigmatica Min.", "enigmatica_minore"),
            ("Double Harmonic Mag.", "double_harmonic_maggiore"),
            ("Double Harmonic Min.", "double_harmonic_minore"),
            ("Napoletana Mag.", "napoletana_maggiore"),
            ("Napoletana Min.", "napoletana_minore"),
        ]
        
        button_frame = ttk.Frame(frame_scala)
        button_frame.pack(fill=tk.BOTH, expand=True)
        
        columns = 4
        for index, (label, value) in enumerate(scales):
            row = index // columns
            col = index % columns
            ttk.Radiobutton(button_frame, text=label, variable=self.var_scala,
                           value=value).grid(row=row, column=col, sticky="w", padx=5, pady=2)
        for c in range(columns):
            button_frame.columnconfigure(c, weight=1)
        
        # ===== RIGA 3: ARMONIZZAZIONE =====
        frame_armonizzazione = ttk.LabelFrame(
            self.predefined_sections, text="3. Armonizzazione", padding="5"
        )
        self.predefined_sections.add(frame_armonizzazione, weight=1)
        
        self.var_armonia = tk.StringVar(value="terze")
        
        armonizzazioni = [
            ("Seconde", "seconde"),
            ("Terze", "terze"),
            ("Quarte", "quarte"),
            ("Quinte", "quinte"),
            ("Seste", "seste"),
            ("Settime", "settime"),
            ("Ottave", "ottave"),
        ]
        
        for label, value in armonizzazioni:
            ttk.Radiobutton(frame_armonizzazione, text=label, variable=self.var_armonia, 
                           value=value).pack(side=tk.LEFT, padx=5)
        
        # ===== RIGA 4: BPM =====
        frame_parametri = ttk.LabelFrame(self.predefined_sections, text="4. BPM", padding="5")
        self.predefined_sections.add(frame_parametri, weight=1)
        
        self.var_bpm = tk.StringVar(value="90")
        ttk.Spinbox(frame_parametri, from_=40, to=200, textvariable=self.var_bpm, 
               width=5).pack(side=tk.LEFT, padx=5)
        ttk.Label(frame_parametri, text="Voci:").pack(side=tk.LEFT, padx=6)
        self.var_voci = tk.IntVar(value=2)
        ttk.Spinbox(frame_parametri, from_=1, to=8, textvariable=self.var_voci, width=3).pack(side=tk.LEFT, padx=2)
        
        # ===== RIGA 5: BOTTONI =====
        frame_bottoni = ttk.Frame(main_frame)
        frame_bottoni.pack(fill=tk.X, pady=5)
        
        ttk.Button(frame_bottoni, text="▶ Ascolta", 
                  command=self.genera_e_ascolta_predefinita, width=15).pack(side=tk.LEFT, padx=2)
        ttk.Button(frame_bottoni, text="💾 Salva", 
                  command=self.salva_predefinita_cartella, width=15).pack(side=tk.LEFT, padx=2)
        ttk.Button(frame_bottoni, text="⏹ Ferma", 
                  command=self.ferma_riproduzione, width=15).pack(side=tk.LEFT, padx=2)
        
        # ===== STATUS =====
        self.label_status = ttk.Label(main_frame, text="Pronto...", foreground="blue", font=("Arial", 8))
        self.label_status.pack(fill=tk.X, pady=3)
    
    def setup_tab_note_musicali(self):
        main_frame = ttk.Frame(self.frame_personalizzate)
        main_frame.pack(fill=tk.BOTH, expand=True)
        self.personal_sections = ttk.Panedwindow(main_frame, orient=tk.VERTICAL)
        self.personal_sections.pack(fill=tk.BOTH, expand=True)
        self.personal_input_sections = ttk.Panedwindow(
            self.personal_sections, orient=tk.VERTICAL
        )
        top_frame = self.personal_input_sections
        self.personal_sections.add(top_frame, weight=2)
        bottom_frame = ttk.Frame(self.personal_sections)
        
        # ===== INFO =====
        info_frame = ttk.LabelFrame(top_frame, text="Istruzioni", padding="3")
        top_frame.add(info_frame, weight=1)
        instructions = (
            "Scrivi la scala usando gradi diatonici: 1 2 3 4 5 6 7 8. "
            "Usa # per il diesis e b per il bemolle, ad esempio 3b o 4#. "
            "La nota 8 indica l'ottava successiva di 1.\n"
            "Esempi: 1 2 3b 4 5 6b 7b 8 (minore naturale), "
            "1 2 3 4# 5 6 7 8 (lidia), 1 2 3b 5 6 7b 8 (pent. minore).\n"
            "Premi Analizza per vedere accordi, rivolti e funzione armonica; Ascolta per suonare la scala."
        )
        ttk.Label(info_frame, text=instructions, font=("Arial", 8), justify=tk.LEFT, wraplength=1000).pack(anchor=tk.W)
        
        # ===== INPUT NOTE =====
        frame_input = ttk.LabelFrame(top_frame, text="Scala", padding="3")
        top_frame.add(frame_input, weight=1)
        
        ttk.Label(frame_input, text="Tono:").pack(side=tk.LEFT, padx=2)
        self.var_tono_pers = tk.StringVar(value="C")
        ttk.Combobox(frame_input, textvariable=self.var_tono_pers, 
                    values=self.note_names, state="readonly", width=4).pack(side=tk.LEFT, padx=2)
        
        ttk.Label(frame_input, text="Nome:").pack(side=tk.LEFT, padx=2)
        self.var_nome_scala_pers = tk.StringVar(value="MiaScala")
        ttk.Entry(frame_input, textvariable=self.var_nome_scala_pers, width=12).pack(side=tk.LEFT, padx=2)
        
        # ===== NOTE =====
        frame_note = ttk.LabelFrame(top_frame, text="Note", padding="3")
        top_frame.add(frame_note, weight=1)
        
        self.text_note = tk.Text(frame_note, height=2, width=100)
        self.text_note.pack(pady=2, fill=tk.X)
        self.text_note.insert(tk.END, "1 2 3 4 5 6 7 8")
        
        # ===== PRESETS =====
        frame_rapidi = ttk.LabelFrame(top_frame, text="Presets", padding="3")
        top_frame.add(frame_rapidi, weight=1)
        
        self.presets_note = {
            "Magg.": "1 2 3 4 5 6 7 8",
            "Min.Nat.": "1 2 3b 4 5 6b 7b 8",
            "Min.Arm.": "1 2 3b 4 5 6b 7 8",
            "Bebop": "1 3b 4 5 6 6# 7 8",
            "Dimin.": "1 3b 5b 6 8",
        }
        
        presets_frame = ttk.Frame(frame_rapidi)
        presets_frame.pack(fill=tk.X)
        for index, (nome, note) in enumerate(self.presets_note.items()):
            ttk.Button(presets_frame, text=nome, width=10,
                      command=lambda v=note, n=nome: self.seleziona_preset_note(v, n)).grid(row=0, column=index, padx=4, pady=2)
        for c in range(len(self.presets_note)):
            presets_frame.columnconfigure(c, weight=1)
        
        # ===== ANALISI =====
        frame_analisi = ttk.LabelFrame(bottom_frame, text="Analisi", padding="3")
        frame_analisi.pack(fill=tk.BOTH, expand=True, pady=3)
        
        self.text_analisi = tk.Text(
            frame_analisi,
            height=12,
            width=100,
            bg="white",
            state=tk.DISABLED,
            font=("Segoe UI", 9),
            wrap=tk.WORD,
        )
        self.text_analisi.tag_configure("title", font=("Segoe UI", 11, "bold"), foreground="#17365d")
        self.text_analisi.tag_configure("section", font=("Segoe UI", 9, "bold"), foreground="#1f4e79")
        self.text_analisi.tag_configure("degree", font=("Segoe UI", 9, "bold"))
        self.text_analisi.tag_configure("tendency", foreground="#555555")
        scrollbar_analisi = ttk.Scrollbar(frame_analisi, orient=tk.VERTICAL, command=self.text_analisi.yview)
        self.text_analisi.configure(yscrollcommand=scrollbar_analisi.set)
        scrollbar_analisi.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_analisi.pack(padx=4, pady=4, fill=tk.BOTH, expand=True)
        
        # ===== CONFIG =====
        frame_config = ttk.LabelFrame(
            self.personal_sections,
            text="Armonizzazione per ascolto e MIDI",
            padding="5",
        )
        self.personal_sections.add(frame_config, weight=1)
        self.personal_sections.add(bottom_frame, weight=3)
        
        ttk.Label(frame_config, text="Intervallo:").pack(side=tk.LEFT, padx=2)
        self.var_armonia_pers = tk.StringVar(value="terze")
        ttk.Combobox(frame_config, textvariable=self.var_armonia_pers,
                    values=["seconde", "terze", "quarte", "quinte", "seste", "settime", "ottave"],
                    state="readonly", width=8).pack(side=tk.LEFT, padx=2)
        
        ttk.Label(frame_config, text="BPM:").pack(side=tk.LEFT, padx=2)
        self.var_bpm_pers = tk.StringVar(value="90")
        ttk.Spinbox(frame_config, from_=40, to=200, textvariable=self.var_bpm_pers, width=5).pack(side=tk.LEFT, padx=2)
        ttk.Label(frame_config, text="Voci:").pack(side=tk.LEFT, padx=6)
        self.var_voci_pers = tk.IntVar(value=2)
        ttk.Spinbox(frame_config, from_=1, to=8, textvariable=self.var_voci_pers, width=3).pack(side=tk.LEFT, padx=2)
        
        ttk.Button(frame_config, text="Analizza", command=self.analizza_note, width=10).pack(side=tk.LEFT, padx=2)
        
        # ===== BOTTONI =====
        frame_bottoni_pers = ttk.Frame(main_frame)
        frame_bottoni_pers.pack(fill=tk.X, pady=5)
        
        ttk.Button(frame_bottoni_pers, text="▶ Ascolta", 
                  command=self.genera_e_ascolta_note, width=15).pack(side=tk.LEFT, padx=2)
        ttk.Button(frame_bottoni_pers, text="💾 Salva", 
                  command=self.salva_note_cartella, width=15).pack(side=tk.LEFT, padx=2)
        ttk.Button(frame_bottoni_pers, text="⏹ Ferma", 
                  command=self.ferma_riproduzione, width=15).pack(side=tk.LEFT, padx=2)
        
        self.label_status_pers = ttk.Label(main_frame, text="Pronto...", foreground="blue", font=("Arial", 8))
        self.label_status_pers.pack(fill=tk.X, pady=3)

    def setup_tab_sequencer(self):
        self.sequencer_notes = set()
        self.sequencer_note_lengths = {}
        self.sequencer_note_duration_steps = {
            "1/1": 16,
            "1/2": 8,
            "1/4": 4,
            "1/8": 2,
            "1/16": 1,
            "1/32": 0.5,
        }
        self.sequencer_steps_per_bar = 16
        self.sequencer_bars = SEQUENCER_MAX_BARS
        self.sequencer_bars_per_page = 4
        self.sequencer_page = 0
        self.sequencer_octave = 3
        self.sequencer_low_note = (self.sequencer_octave + 1) * 12
        self.sequencer_high_note = min(127, self.sequencer_low_note + 23)
        self.sequencer_cell_width = 14
        self.sequencer_cell_height = 22
        self.sequencer_chord_vars = []
        self.sequencer_chord_combos = []
        self.sequencer_chord_duration_vars = []
        self.sequencer_chord_pause_vars = []
        self.sequencer_chord_duration_combos = []
        self.sequencer_chord_pause_combos = []
        self.sequencer_custom_scale_intervals = [0, 2, 4, 5, 7, 9, 11, 12]
        self.sequencer_scale_var = tk.StringVar(value="maggiore")
        self.sequencer_extra_scale_vars = []
        self.sequencer_scale_vars = [self.sequencer_scale_var]
        self.sequencer_scale_combos = []
        self.sequencer_scale_structure_vars = []
        self.sequencer_bar_scales = {}
        self.sequencer_bar_scale_labels = {}
        self.sequencer_selected_notes = set()
        self.sequencer_selection_box = None
        self.sequencer_selection_start = None
        self.sequencer_selection_current = None
        self.sequencer_clipboard = ()
        self.sequencer_paste_armed = False
        self.sequencer_rubato_target_ratio = None
        self.sequencer_rubato_degrees = None
        self.sequencer_shepard_source_var = tk.StringVar(value="scala")
        self.sequencer_shepard_direction_var = tk.StringVar(value="ascendente")
        self.sequencer_shepard_min_velocity_var = tk.IntVar(value=12)
        self.sequencer_shepard_max_velocity_var = tk.IntVar(value=120)
        self.sequencer_shepard_center_var = tk.IntVar(value=0)
        self.sequencer_shepard_spread_var = tk.StringVar(value="1.2")
        self.sequencer_shepard_steps_var = tk.IntVar(value=16)
        self.sequencer_shepard_preview_step_var = tk.IntVar(value=0)
        self.sequencer_shepard_velocity_preview_var = tk.StringVar()

        self.sequencer_sections = ttk.Panedwindow(
            self.frame_sequencer, orient=tk.VERTICAL
        )
        self.sequencer_sections.pack(fill=tk.BOTH, expand=True)
        self.sequencer_control_tabs = ttk.Notebook(self.sequencer_sections)
        self.sequencer_sections.add(self.sequencer_control_tabs, weight=1)
        controls = ttk.Frame(self.sequencer_control_tabs, padding=5)
        self.sequencer_control_tabs.add(controls, text="Impostazioni")

        ttk.Label(controls, text="Tonalità:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_key_var = tk.StringVar(value="C")
        ttk.Combobox(
            controls,
            textvariable=self.sequencer_key_var,
            values=self.note_names,
            state="readonly",
            width=5,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.sequencer_open_voicing_var = tk.BooleanVar(value=False)

        ttk.Label(controls, text="BPM:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_bpm_var = tk.StringVar(value="100.3")
        ttk.Spinbox(
            controls,
            from_=40,
            to=200,
            increment=0.01,
            textvariable=self.sequencer_bpm_var,
            width=6,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(controls, text="Metro:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_time_signature_var = tk.StringVar(value="4/4")
        time_signature_combo = ttk.Combobox(
            controls,
            textvariable=self.sequencer_time_signature_var,
            values=("4/4", "3/4", "5/4", "2/4", "6/8", "7/8", "9/8", "12/8", "8/16"),
            state="readonly",
            width=6,
        )
        time_signature_combo.pack(side=tk.LEFT, padx=(0, 10))
        time_signature_combo.bind(
            "<<ComboboxSelected>>", self.update_sequencer_time_signature
        )

        ttk.Label(controls, text="Durata note:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_note_duration_var = tk.StringVar(value="1/16")
        ttk.Combobox(
            controls,
            textvariable=self.sequencer_note_duration_var,
            values=tuple(self.sequencer_note_duration_steps),
            state="readonly",
            width=5,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(controls, text="Armonia:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_harmony_var = tk.StringVar(value="terze")
        ttk.Combobox(
            controls,
            textvariable=self.sequencer_harmony_var,
            values=("terze", "quarte", "quinte"),
            state="readonly",
            width=8,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(controls, text="Voci:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_voices_var = tk.IntVar(value=3)
        ttk.Spinbox(
            controls,
            from_=3,
            to=5,
            textvariable=self.sequencer_voices_var,
            width=3,
        ).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(controls, text="Ottava:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_octave_var = tk.StringVar(value=str(self.sequencer_octave))
        octave_combo = ttk.Combobox(
            controls,
            textvariable=self.sequencer_octave_var,
            values=tuple(str(octave) for octave in range(-1, 9)),
            state="readonly",
            width=3,
        )
        octave_combo.pack(side=tk.LEFT, padx=(0, 10))
        octave_combo.bind("<<ComboboxSelected>>", self.change_sequencer_octave)

        ttk.Label(controls, text="Griglia: 1/16 · clic note · trascina selezione · Ctrl+C/Ctrl+V").pack(
            side=tk.LEFT, padx=5
        )

        rubato_controls = ttk.Frame(self.sequencer_control_tabs, padding=5)
        self.sequencer_control_tabs.add(
            rubato_controls, text="Timing rubato"
        )
        ttk.Label(rubato_controls, text="Durata target:").pack(
            side=tk.LEFT, padx=(0, 3)
        )
        self.sequencer_rubato_target_var = tk.StringVar(value="1/2")
        ttk.Combobox(
            rubato_controls,
            textvariable=self.sequencer_rubato_target_var,
            values=SEQUENCER_RUBATO_TARGETS,
            state="readonly",
            width=5,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(rubato_controls, text="Gradi:").pack(side=tk.LEFT, padx=(0, 3))
        self.sequencer_rubato_degrees_var = tk.StringVar(value="8")
        ttk.Spinbox(
            rubato_controls,
            from_=1,
            to=24,
            textvariable=self.sequencer_rubato_degrees_var,
            width=3,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            rubato_controls,
            text="Applica timing",
            command=self.apply_sequencer_rubato,
        ).pack(side=tk.LEFT)

        custom_scale = ttk.Frame(self.sequencer_control_tabs, padding=5)
        self.sequencer_control_tabs.add(custom_scale, text="Scale in uso")
        scale_selectors = ttk.Frame(custom_scale)
        scale_selectors.pack(fill=tk.X)
        self.sequencer_extra_scale_vars = [
            tk.StringVar(value=scale_name)
            for scale_name in ("minore_naturale", "dorica", "misolidia")
        ]
        self.sequencer_scale_vars.extend(self.sequencer_extra_scale_vars)
        for scale_id, scale_var in enumerate(self.sequencer_scale_vars):
            title = "sc0 · Scala in uso" if scale_id == 0 else f"sc{scale_id}"
            scale_panel = ttk.LabelFrame(
                scale_selectors, text=title, padding=(4, 2)
            )
            scale_panel.pack(
                side=tk.LEFT, fill=tk.BOTH, expand=True, padx=3
            )
            scale_combo = ttk.Combobox(
                scale_panel,
                textvariable=scale_var,
                values=tuple(self.scale_map),
                state="readonly",
                width=18,
            )
            scale_combo.pack(fill=tk.X)
            self.sequencer_scale_combos.append(scale_combo)
            structure_var = tk.StringVar()
            self.sequencer_scale_structure_vars.append(structure_var)
            ttk.Label(
                scale_panel,
                textvariable=structure_var,
                wraplength=210,
                justify=tk.LEFT,
            ).pack(fill=tk.X, pady=(2, 0))
            scale_var.trace_add("write", self.update_sequencer_scale_displays)

        assignment_controls = ttk.Frame(custom_scale)
        assignment_controls.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(assignment_controls, text="Scala:").pack(
            side=tk.LEFT, padx=(2, 4)
        )
        self.sequencer_scale_assignment_id_var = tk.StringVar(value="sc1")
        ttk.Combobox(
            assignment_controls,
            textvariable=self.sequencer_scale_assignment_id_var,
            values=("sc0", "sc1", "sc2", "sc3"),
            state="readonly",
            width=5,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(
            assignment_controls,
            text="Battute (es. 1 2 3 o 4t8):",
        ).pack(side=tk.LEFT, padx=(2, 4))
        self.sequencer_scale_assignment_bars_var = tk.StringVar()
        ttk.Entry(
            assignment_controls,
            textvariable=self.sequencer_scale_assignment_bars_var,
            width=20,
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(
            assignment_controls,
            text="Aggiungi regola",
            command=self.add_sequencer_scale_assignment_rule,
        ).pack(side=tk.LEFT, padx=(0, 8))

        rules_controls = ttk.Frame(custom_scale)
        rules_controls.pack(fill=tk.X)
        ttk.Label(rules_controls, text="Regole in ordine:").pack(
            side=tk.LEFT, padx=(2, 4)
        )
        self.sequencer_scale_assignment_var = tk.StringVar()
        ttk.Entry(
            rules_controls,
            textvariable=self.sequencer_scale_assignment_var,
            width=48,
        ).pack(side=tk.LEFT, padx=(0, 4), fill=tk.X, expand=True)
        ttk.Button(
            rules_controls,
            text="Applica",
            command=self.apply_sequencer_scale_assignments,
        ).pack(side=tk.LEFT)
        self.sequencer_scale_assignment_preview_var = tk.StringVar(
            value="Nessuna regola: tutte le battute usano sc0"
        )
        self.sequencer_scale_assignment_preview_label = ttk.Label(
            custom_scale,
            textvariable=self.sequencer_scale_assignment_preview_var,
            wraplength=900,
            anchor=tk.W,
        )
        self.sequencer_scale_assignment_preview_label.pack(
            fill=tk.X, padx=2, pady=(3, 0)
        )
        self.sequencer_scale_assignment_var.trace_add(
            "write", self.update_sequencer_scale_assignment_preview
        )

        ttk.Label(custom_scale, text="Formula manuale sc0:").pack(
            side=tk.LEFT, padx=(2, 4), pady=(2, 0)
        )
        self.sequencer_custom_scale_var = tk.StringVar(
            value=self.format_sequencer_scale_formula(
                self.get_sequencer_scale_intervals(
                    self.sequencer_scale_var.get()
                )
            )
        )
        ttk.Entry(
            custom_scale,
            textvariable=self.sequencer_custom_scale_var,
            width=50,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            custom_scale,
            text="Applica formula",
            command=self.apply_sequencer_custom_scale,
        ).pack(side=tk.LEFT)

        midi_output = ttk.Frame(self.sequencer_control_tabs, padding=5)
        self.sequencer_control_tabs.add(midi_output, text="Output MIDI")
        ttk.Label(
            midi_output,
            text=(
                "La fascia Accordi è descrittiva: tutti gli accordi restano "
                "sul suo canale. Le note melodiche seguono "
                "Basso → Chitarra → Fiati → Archi; se nessuna fascia corrisponde, "
                "usano Chitarra. Ottave MIDI: C4=60, A0=21."
            ),
            wraplength=900,
            justify=tk.LEFT,
        ).grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        for column, heading in enumerate(
            ("Ruolo", "Canale MIDI", "Strumento General MIDI", "Ottava da", "a")
        ):
            ttk.Label(midi_output, text=heading).grid(
                row=1, column=column, padx=4, sticky="w"
            )
        self.sequencer_midi_output_vars = {}
        for row, role in enumerate(MIDI_OUTPUT_ROLES, start=2):
            default_output = DEFAULT_MIDI_OUTPUTS[role]
            role_vars = {
                "channel": tk.StringVar(value=str(default_output.channel + 1)),
                "program": tk.StringVar(
                    value=format_general_midi_program(default_output.program)
                ),
                "octave_min": tk.StringVar(value=str(default_output.octave_min)),
                "octave_max": tk.StringVar(value=str(default_output.octave_max)),
            }
            self.sequencer_midi_output_vars[role] = role_vars
            ttk.Label(midi_output, text=role).grid(
                row=row, column=0, padx=4, sticky="w"
            )
            ttk.Combobox(
                midi_output,
                textvariable=role_vars["channel"],
                values=tuple(str(channel + 1) for channel in MIDI_OUTPUT_CHANNELS),
                state="readonly",
                width=5,
            ).grid(row=row, column=1, padx=4, sticky="w")
            ttk.Combobox(
                midi_output,
                textvariable=role_vars["program"],
                values=GENERAL_MIDI_PROGRAM_CHOICES,
                state="readonly",
                width=30,
            ).grid(row=row, column=2, padx=4, sticky="w")
            for column, key in ((3, "octave_min"), (4, "octave_max")):
                ttk.Spinbox(
                    midi_output,
                    from_=-1,
                    to=8,
                    textvariable=role_vars[key],
                    width=4,
                ).grid(row=row, column=column, padx=4, sticky="w")

        self.sequencer_shepard_controls_tab = ttk.Frame(
            self.sequencer_control_tabs, padding=8
        )
        self.sequencer_control_tabs.add(
            self.sequencer_shepard_controls_tab,
            text="Dinamica Shepard",
        )
        ttk.Label(
            self.sequencer_shepard_controls_tab,
            text=(
                "La velocity segue una campana che si sposta con la scala: "
                "le ottave lontane dal centro sfumano."
            ),
            wraplength=900,
            justify=tk.LEFT,
        ).pack(fill=tk.X, pady=(0, 6))

        curve_controls = ttk.LabelFrame(
            self.sequencer_shepard_controls_tab,
            text="Curva a campana",
            padding=8,
        )
        curve_controls.pack(fill=tk.X, pady=(0, 6))
        shepard_curve_fields = (
            (
                "Velocity minima",
                self.sequencer_shepard_min_velocity_var,
                1,
                127,
                "min_velocity",
            ),
            (
                "Velocity massima",
                self.sequencer_shepard_max_velocity_var,
                1,
                127,
                "max_velocity",
            ),
            (
                "Centro (ottava)",
                self.sequencer_shepard_center_var,
                -2,
                2,
                "center",
            ),
            (
                "Ampiezza (ottave)",
                self.sequencer_shepard_spread_var,
                0.3,
                3.0,
                "spread",
            ),
        )
        for column, (label, variable, lower, upper, name) in enumerate(
            shepard_curve_fields
        ):
            field = ttk.Frame(curve_controls)
            field.grid(row=0, column=column, sticky="w", padx=(0, 12))
            ttk.Label(field, text=label).pack(anchor=tk.W)
            spinbox_options = {
                "from_": lower,
                "to": upper,
                "textvariable": variable,
                "width": 8,
            }
            if name == "spread":
                spinbox_options["increment"] = 0.1
            spinbox = ttk.Spinbox(field, **spinbox_options)
            spinbox.pack(anchor=tk.W)
            setattr(self, f"sequencer_shepard_{name}_spinbox", spinbox)

        generation_controls = ttk.LabelFrame(
            self.sequencer_shepard_controls_tab,
            text="Generazione ed esportazione",
            padding=8,
        )
        generation_controls.pack(fill=tk.X, pady=(0, 6))
        generation_fields = (
            (
                "Sorgente",
                self.sequencer_shepard_source_var,
                ("scala", "accordi", "entrambe"),
                "source",
            ),
            (
                "Direzione",
                self.sequencer_shepard_direction_var,
                ("ascendente", "discendente"),
                "direction",
            ),
        )
        for column, (label, variable, values, name) in enumerate(
            generation_fields
        ):
            field = ttk.Frame(generation_controls)
            field.grid(row=0, column=column, sticky="w", padx=(0, 12))
            ttk.Label(field, text=label).pack(anchor=tk.W)
            combo = ttk.Combobox(
                field,
                textvariable=variable,
                values=values,
                state="readonly",
                width=14,
            )
            combo.pack(anchor=tk.W)
            setattr(self, f"sequencer_shepard_{name}_combo", combo)

        steps_field = ttk.Frame(generation_controls)
        steps_field.grid(row=0, column=2, sticky="w", padx=(0, 12))
        ttk.Label(steps_field, text="Numero di step").pack(anchor=tk.W)
        self.sequencer_shepard_steps_spinbox = ttk.Spinbox(
            steps_field,
            from_=1,
            to=32,
            textvariable=self.sequencer_shepard_steps_var,
            width=8,
        )
        self.sequencer_shepard_steps_spinbox.pack(anchor=tk.W)

        preview_step_field = ttk.Frame(generation_controls)
        preview_step_field.grid(row=0, column=3, sticky="w")
        ttk.Label(preview_step_field, text="Step in anteprima").pack(anchor=tk.W)
        self.sequencer_shepard_preview_step_spinbox = ttk.Spinbox(
            preview_step_field,
            from_=0,
            to=15,
            textvariable=self.sequencer_shepard_preview_step_var,
            width=8,
        )
        self.sequencer_shepard_preview_step_spinbox.pack(anchor=tk.W)

        preview = ttk.LabelFrame(
            self.sequencer_shepard_controls_tab,
            text="Velocity per ottava allo step selezionato",
            padding=8,
        )
        preview.pack(fill=tk.X, pady=(0, 6))
        self.sequencer_shepard_velocity_preview_label = ttk.Label(
            preview,
            textvariable=self.sequencer_shepard_velocity_preview_var,
            anchor=tk.W,
            justify=tk.LEFT,
            wraplength=900,
        )
        self.sequencer_shepard_velocity_preview_label.pack(fill=tk.X)
        self.sequencer_shepard_export_button = ttk.Button(
            self.sequencer_shepard_controls_tab,
            text="Esporta scala Shepard con questa dinamica",
            command=self.save_sequencer_shepard_midi,
        )
        self.sequencer_shepard_export_button.pack(anchor=tk.E)

        for variable in (
            self.sequencer_shepard_min_velocity_var,
            self.sequencer_shepard_max_velocity_var,
            self.sequencer_shepard_center_var,
            self.sequencer_shepard_spread_var,
            self.sequencer_shepard_direction_var,
            self.sequencer_shepard_steps_var,
            self.sequencer_shepard_preview_step_var,
        ):
            variable.trace_add("write", self.update_shepard_velocity_preview)
        self.update_shepard_velocity_preview()

        progression = ttk.LabelFrame(
            self.sequencer_sections,
            text=f"Progressione (fino a {SEQUENCER_MAX_CHORDS_PER_BAR} accordi per battuta)",
            padding=5,
        )
        self.sequencer_sections.add(progression, weight=2)
        preset_controls = ttk.Frame(progression)
        preset_controls.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(preset_controls, text="Giro armonico:").pack(side=tk.LEFT, padx=(2, 4))
        self.sequencer_preset_var = tk.StringVar(
            value=next(iter(SEQUENCER_HARMONIC_PRESETS))
        )
        ttk.Combobox(
            preset_controls,
            textvariable=self.sequencer_preset_var,
            values=tuple(SEQUENCER_HARMONIC_PRESETS),
            state="readonly",
            width=34,
        ).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(
            preset_controls,
            text="Applica dall'inizio",
            command=self.apply_sequencer_harmonic_preset,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Label(preset_controls, text="Battuta:").pack(side=tk.LEFT, padx=(8, 2))
        self.sequencer_preset_start_bar_var = tk.StringVar(value="1")
        ttk.Spinbox(
            preset_controls,
            from_=1,
            to=self.sequencer_bars,
            textvariable=self.sequencer_preset_start_bar_var,
            width=4,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            preset_controls,
            text="Applica qui",
            command=self.apply_sequencer_harmonic_preset_here,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Button(
            preset_controls,
            text="Inserisci progressione (testo)",
            command=self.enter_sequencer_text_progression,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Label(
            preset_controls,
            text="Un solo giro; le altre battute restano invariate.",
        ).pack(side=tk.LEFT, padx=5)
        cadence_controls = ttk.Frame(progression)
        cadence_controls.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(cadence_controls, text="Cadenza:").pack(
            side=tk.LEFT, padx=(2, 4)
        )
        self.sequencer_cadence_var = tk.StringVar(
            value=next(iter(SEQUENCER_CADENCE_PRESETS))
        )
        ttk.Combobox(
            cadence_controls,
            textvariable=self.sequencer_cadence_var,
            values=tuple(SEQUENCER_CADENCE_PRESETS),
            state="readonly",
            width=36,
        ).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(
            cadence_controls,
            text="Apri nel prompt",
            command=self.enter_sequencer_cadence_preset,
        ).pack(side=tk.LEFT, padx=3)
        ttk.Label(
            cadence_controls,
            text="Puoi modificare la progressione o combinarla con altre battute.",
        ).pack(side=tk.LEFT, padx=5)
        navigation = ttk.Frame(progression)
        navigation.pack(fill=tk.X)
        ttk.Button(navigation, text="◀ Pagina", command=lambda: self.change_sequencer_page(-1)).pack(
            side=tk.LEFT, padx=2
        )
        self.sequencer_page_label = ttk.Label(navigation, text="")
        self.sequencer_page_label.pack(side=tk.LEFT, padx=8)
        ttk.Button(navigation, text="Pagina ▶", command=lambda: self.change_sequencer_page(1)).pack(
            side=tk.LEFT, padx=2
        )
        self.sequencer_progression_page = ttk.Frame(progression)
        self.sequencer_progression_page.pack(fill=tk.X, pady=(4, 0))
        self.sequencer_chord_timeline_left = 44
        self.sequencer_chord_timeline_top = 26
        self.sequencer_chord_timeline_height = 28
        self.sequencer_chord_timeline_step_width = self.sequencer_cell_width
        self.sequencer_chord_timeline_row_height = self.sequencer_chord_timeline_height
        self.sequencer_chord_drag = None
        self.sequencer_chord_vars = [
            tk.StringVar(value=str([1, 5, 6, 4][bar % 4]))
            for bar in range(self.sequencer_bars)
        ]
        self.sequencer_chord_slot_vars = [self.sequencer_chord_vars]
        self.sequencer_chord_duration_vars = [
            tk.StringVar(value="1/1") for _ in range(self.sequencer_bars)
        ]
        self.sequencer_chord_duration_slot_vars = [
            self.sequencer_chord_duration_vars
        ]
        self.sequencer_chord_pause_vars = [
            tk.StringVar(value="Nessuna") for _ in range(self.sequencer_bars)
        ]
        self.sequencer_chord_pause_slot_vars = [self.sequencer_chord_pause_vars]
        for _ in range(1, SEQUENCER_MAX_CHORDS_PER_BAR):
            self.sequencer_chord_slot_vars.append(
                [
                    tk.StringVar(value="—")
                    for _ in range(self.sequencer_bars)
                ]
            )
            self.sequencer_chord_duration_slot_vars.append(
                [
                    tk.StringVar(value="1/4")
                    for _ in range(self.sequencer_bars)
                ]
            )
            self.sequencer_chord_pause_slot_vars.append(
                [
                    tk.StringVar(value="Nessuna")
                    for _ in range(self.sequencer_bars)
                ]
            )
        for timing_var in (
            *(
                var
                for slot_vars in self.sequencer_chord_duration_slot_vars
                for var in slot_vars
            ),
            *(
                var
                for slot_vars in self.sequencer_chord_pause_slot_vars
                for var in slot_vars
            ),
        ):
            timing_var.trace_add("write", self.redraw_sequencer_chord_timeline)

        for scale_var in self.sequencer_scale_vars:
            scale_var.trace_add("write", self.refresh_sequencer_chords)
            scale_var.trace_add(
                "write", self.update_sequencer_bar_scale_labels
            )
        self.sequencer_scale_var.trace_add(
            "write", self.update_sequencer_custom_scale_display
        )
        self.sequencer_key_var.trace_add("write", self.refresh_sequencer_chords)
        self.sequencer_open_voicing_var.trace_add(
            "write", self.refresh_sequencer_chords
        )
        self.render_sequencer_progression_page()
        self.update_sequencer_scale_displays()
        self.refresh_sequencer_chords()

        sequencer_work_area = ttk.Frame(self.sequencer_sections)
        self.sequencer_sections.add(sequencer_work_area, weight=4)
        grid_frame = ttk.Frame(sequencer_work_area)
        self.sequencer_grid_frame = grid_frame
        grid_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)
        self.sequencer_chord_timeline_canvas = tk.Canvas(
            grid_frame,
            background="white",
            height=(
                self.sequencer_chord_timeline_top
                + self.sequencer_chord_timeline_height
            ),
            highlightthickness=0,
        )
        self.sequencer_chord_timeline_canvas.grid(
            row=0, column=0, sticky="ew"
        )
        self.sequencer_canvas = tk.Canvas(grid_frame, background="white", highlightthickness=1)
        horizontal = ttk.Scrollbar(
            grid_frame,
            orient=tk.HORIZONTAL,
            command=self.scroll_sequencer_horizontally,
        )
        vertical = ttk.Scrollbar(grid_frame, orient=tk.VERTICAL, command=self.sequencer_canvas.yview)
        self.sequencer_canvas.configure(
            xscrollcommand=horizontal.set,
            yscrollcommand=vertical.set,
        )
        self.sequencer_canvas.grid(row=1, column=0, sticky="nsew")
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal.grid(row=2, column=0, sticky="ew")
        grid_frame.rowconfigure(1, weight=1)
        grid_frame.columnconfigure(0, weight=1)
        self.sequencer_canvas.bind("<Button-1>", self.begin_sequencer_mouse_action)
        self.sequencer_canvas.bind("<B1-Motion>", self.drag_sequencer_selection)
        self.sequencer_canvas.bind("<ButtonRelease-1>", self.finish_sequencer_mouse_action)
        self.sequencer_canvas.bind(
            "<Leave>", lambda *_: self.sequencer_canvas.configure(cursor="")
        )
        self.sequencer_canvas.bind("<Control-c>", self.copy_sequencer_notes)
        self.sequencer_canvas.bind("<Control-C>", self.copy_sequencer_notes)
        self.sequencer_canvas.bind("<Control-v>", self.arm_sequencer_paste)
        self.sequencer_canvas.bind("<Control-V>", self.arm_sequencer_paste)
        self.sequencer_chord_timeline_canvas.bind(
            "<Button-1>", self.begin_sequencer_mouse_action
        )
        self.sequencer_chord_timeline_canvas.bind(
            "<B1-Motion>", self.drag_sequencer_selection
        )
        self.sequencer_chord_timeline_canvas.bind(
            "<ButtonRelease-1>", self.finish_sequencer_mouse_action
        )
        self.sequencer_chord_timeline_canvas.bind(
            "<Motion>", self.update_sequencer_chord_timeline_hover
        )
        self.sequencer_chord_timeline_canvas.bind(
            "<Leave>",
            lambda *_: self.sequencer_chord_timeline_canvas.configure(cursor=""),
        )

        actions = ttk.Frame(sequencer_work_area)
        self.sequencer_actions_frame = actions
        actions.pack(fill=tk.X, padx=6, pady=4, before=grid_frame)
        ttk.Button(actions, text="Copia", command=self.copy_sequencer_notes).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="Incolla", command=self.arm_sequencer_paste).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            actions,
            text="Copia/incolla battute",
            command=self.enter_sequencer_text_copy_paste,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            actions,
            text="Note (testo)",
            command=self.enter_sequencer_text_melody,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="▶ Ascolta", command=self.play_sequencer).pack(side=tk.LEFT, padx=2)
        ttk.Checkbutton(
            actions,
            text="Open Voicing (Anti-battimenti)",
            variable=self.sequencer_open_voicing_var,
        ).pack(side=tk.LEFT, padx=4)
        ttk.Label(actions, text="Loop battuta:").pack(side=tk.LEFT, padx=(8, 2))
        self.sequencer_loop_bar_var = tk.StringVar(value="1")
        ttk.Spinbox(
            actions,
            from_=1,
            to=self.sequencer_bars,
            textvariable=self.sequencer_loop_bar_var,
            width=3,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Label(actions, text="Battute loop:").pack(side=tk.LEFT, padx=(4, 2))
        self.sequencer_loop_bars_var = tk.StringVar(value="1")
        ttk.Combobox(
            actions,
            textvariable=self.sequencer_loop_bars_var,
            values=tuple(str(count) for count in range(1, SEQUENCER_MAX_LOOP_BARS + 1)),
            state="readonly",
            width=2,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="⟳ Loop", command=self.loop_sequencer_bar).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="⏹ Ferma", command=self.ferma_riproduzione).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="💾 Esporta MIDI", command=self.save_sequencer).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            actions,
            text="⚙ Dinamica",
            command=self.open_sequencer_shepard_dynamics,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(
            actions,
            text="🎵 Esporta Shepard",
            command=self.save_sequencer_shepard_midi,
        ).pack(side=tk.LEFT, padx=2)
        ttk.Button(actions, text="Svuota melodia", command=self.clear_sequencer).pack(side=tk.LEFT, padx=2)
        ttk.Label(actions, text="Blu: scala · Verde chiaro: accordi").pack(side=tk.LEFT, padx=8)
        self.sequencer_status = ttk.Label(actions, text="Pronto", foreground="blue")
        self.sequencer_status.pack(side=tk.LEFT, padx=8)
        self.redraw_sequencer_grid()

    def get_sequencer_midi_output_config(self):
        outputs = {}
        try:
            for role, variables in self.sequencer_midi_output_vars.items():
                outputs[role] = MidiOutputConfig(
                    channel=int(variables["channel"].get()) - 1,
                    program=get_general_midi_program(
                        variables["program"].get()
                    ),
                    octave_min=int(variables["octave_min"].get()),
                    octave_max=int(variables["octave_max"].get()),
                )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Configurazione Output MIDI non valida: {exc}") from exc
        return validate_midi_output_config(outputs)

    def scroll_sequencer_horizontally(self, *args):
        self.sequencer_canvas.xview(*args)
        self.sequencer_chord_timeline_canvas.xview(*args)

    def change_sequencer_octave(self, *_):
        try:
            octave = int(self.sequencer_octave_var.get())
        except ValueError:
            return
        if not -1 <= octave <= 8:
            return
        self.sequencer_octave = octave
        self.sequencer_low_note = (octave + 1) * 12
        self.sequencer_high_note = min(127, self.sequencer_low_note + 23)
        self.sequencer_selected_notes.clear()
        self.sequencer_selection_box = None
        self.redraw_sequencer_grid()

    @staticmethod
    def parse_sequencer_time_signature(value):
        match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", value)
        if match is None:
            raise ValueError("Metro non valido; usa una forma come 4/4 o 6/8")
        numerator, denominator = map(int, match.groups())
        if not 1 <= numerator <= 16 or denominator not in (2, 4, 8, 16):
            raise ValueError("Usa un numeratore da 1 a 16 e denominatore 2, 4, 8 o 16")
        steps_per_bar = numerator * 16 / denominator
        if not steps_per_bar.is_integer():
            raise ValueError("Il metro selezionato non è rappresentabile sulla griglia")
        return numerator, denominator, int(steps_per_bar)

    def update_sequencer_time_signature(self, *_):
        try:
            _, _, steps_per_bar = self.parse_sequencer_time_signature(
                self.sequencer_time_signature_var.get()
            )
        except ValueError as exc:
            self.sequencer_status.config(text=str(exc), foreground="red")
            return

        old_steps_per_bar = self.sequencer_steps_per_bar
        if steps_per_bar != old_steps_per_bar:
            remapped_notes = set()
            remapped_lengths = {}
            for step, pitch in self.sequencer_notes:
                bar, step_in_bar = divmod(step, old_steps_per_bar)
                new_step = bar * steps_per_bar + min(step_in_bar, steps_per_bar - 1)
                remapped_notes.add((new_step, pitch))
                if (step, pitch) in self.sequencer_note_lengths:
                    remapped_lengths[(new_step, pitch)] = self.sequencer_note_lengths[
                        (step, pitch)
                    ]
            self.sequencer_notes = remapped_notes
            self.sequencer_note_lengths = remapped_lengths
            self.sequencer_steps_per_bar = steps_per_bar
            self.sequencer_selected_notes.clear()
            self.sequencer_selection_box = None
        self.redraw_sequencer_grid()
        duration_values = self.get_sequencer_chord_duration_options()
        pause_values = self.get_sequencer_chord_pause_options()
        for slot_combos in self.sequencer_chord_duration_slot_combos:
            for combo in slot_combos:
                combo.configure(values=duration_values)
        for slot_combos in self.sequencer_chord_pause_slot_combos:
            for combo in slot_combos:
                combo.configure(values=pause_values)
        self.redraw_sequencer_chord_timeline()
        self.validate_sequencer_chord_timing()

    def get_sequencer_time_signature(self):
        value = getattr(self, "sequencer_time_signature_var", None)
        if value is None:
            return 4, 4
        numerator, denominator, _ = self.parse_sequencer_time_signature(value.get())
        return numerator, denominator

    def get_sequencer_scale(self, bar=None):
        key = self.sequencer_key_var.get()
        scale_name = self.get_sequencer_scale_name(bar)
        if key not in self.note_names:
            raise ValueError("Seleziona una tonalità e una scala valide")
        if scale_name == "personale":
            intervals = self.get_sequencer_scale_intervals(scale_name)
        elif scale_name in self.scale_map:
            intervals = self.get_sequencer_scale_intervals(scale_name)
        else:
            raise ValueError("Seleziona una tonalità e una scala valide")
        base = self.C + self.note_names.index(key)
        return [base + interval for interval in intervals]

    def get_sequencer_scale_name(self, bar=None):
        scale_id = self.get_sequencer_scale_id(bar) if bar is not None else 0
        return self.get_sequencer_scale_name_by_id(scale_id)

    def get_sequencer_scale_id(self, bar):
        return getattr(self, "sequencer_bar_scales", {}).get(bar + 1, 0)

    def get_sequencer_scale_name_by_id(self, scale_id):
        if scale_id == 0:
            return self.sequencer_scale_var.get()
        return self.sequencer_extra_scale_vars[scale_id - 1].get()

    def get_sequencer_scale_label(self, scale_id):
        scale_name = self.get_sequencer_scale_name_by_id(scale_id)
        display_name = (
            "Personale"
            if scale_name == "personale"
            else scale_name.replace("_", " ").title()
        )
        structure = self.format_sequencer_scale_degrees(
            self.get_sequencer_scale_intervals(scale_name)
        )
        return f"sc{scale_id} · {display_name} · {structure}"

    def update_sequencer_scale_displays(self, *_):
        for scale_var, structure_var in zip(
            self.sequencer_scale_vars,
            self.sequencer_scale_structure_vars,
        ):
            structure_var.set(
                self.format_sequencer_scale_degrees(
                    self.get_sequencer_scale_intervals(scale_var.get())
                )
            )
        self.update_sequencer_bar_scale_labels()
        if hasattr(self, "sequencer_scale_assignment_preview_var"):
            self.update_sequencer_scale_assignment_preview()

    def update_sequencer_bar_scale_labels(self, *_):
        for bar, label in getattr(self, "sequencer_bar_scale_labels", {}).items():
            label.configure(
                text=f"Battuta {bar + 1}\n"
                f"{self.get_sequencer_scale_label(self.get_sequencer_scale_id(bar))}"
            )

    @staticmethod
    def parse_sequencer_scale_assignments(value, total_bars):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Inserisci almeno una regola di assegnazione")
        tokens = list(re.finditer(r"sc[0-3]|[0-9]+t[0-9]+|[0-9]+", value))
        if not tokens:
            raise ValueError("Usa sc0–sc3 seguito da battute o intervalli")
        if re.fullmatch(r"[ \t\r\n,;]*", value[:tokens[0].start()]) is None:
            raise ValueError("Separatore non valido")

        assignments = {}
        selected_scale = None
        scale_has_bars = False
        previous_end = tokens[0].start()
        for token in tokens:
            if re.fullmatch(r"[ \t\r\n,;]*", value[previous_end:token.start()]) is None:
                raise ValueError("Separa gli identificativi e le battute con spazi o virgole")
            text = token.group()
            if text.startswith("sc"):
                if selected_scale is not None and not scale_has_bars:
                    raise ValueError(f"{selected_scale} non ha battute assegnate")
                selected_scale = int(text[2:])
                scale_has_bars = False
            else:
                if selected_scale is None:
                    raise ValueError("Ogni regola deve iniziare con sc0, sc1, sc2 o sc3")
                parts = re.fullmatch(r"([0-9]+)(?:t([0-9]+))?", text)
                bars = MusicHarmonizerApp.expand_sequencer_bar_range(
                    int(parts.group(1)),
                    int(parts.group(2) or parts.group(1)),
                )
                if bars.stop - 1 > total_bars:
                    raise ValueError(
                        f"La battuta deve essere compresa tra 1 e {total_bars}"
                    )
                for bar in bars:
                    assignments[bar] = selected_scale
                scale_has_bars = True
            previous_end = token.end()
        if re.fullmatch(r"[ \t\r\n,;]*", value[previous_end:]) is None:
            raise ValueError("Separatore non valido")
        if selected_scale is not None and not scale_has_bars:
            raise ValueError(f"sc{selected_scale} non ha battute assegnate")
        return assignments

    def apply_sequencer_scale_assignments(self):
        try:
            self.sequencer_bar_scales = self.parse_sequencer_scale_assignments(
                self.sequencer_scale_assignment_var.get(),
                self.sequencer_bars,
            )
            self.render_sequencer_progression_page()
            self.refresh_sequencer_chords()
            self.sequencer_status.config(
                text=f"Scale assegnate a {len(self.sequencer_bar_scales)} battute",
                foreground="green",
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Assegnazione scale non valida: {exc}",
                foreground="red",
            )

    def add_sequencer_scale_assignment_rule(self):
        scale_id = self.sequencer_scale_assignment_id_var.get()
        bars = self.sequencer_scale_assignment_bars_var.get().strip()
        if scale_id not in ("sc0", "sc1", "sc2", "sc3") or not bars:
            self.sequencer_status.config(
                text="Seleziona una scala e inserisci battute o un intervallo",
                foreground="red",
            )
            return

        existing_rules = self.sequencer_scale_assignment_var.get().strip()
        new_rules = f"{existing_rules}; {scale_id} {bars}" if existing_rules else f"{scale_id} {bars}"
        try:
            self.parse_sequencer_scale_assignments(
                new_rules,
                self.sequencer_bars,
            )
        except ValueError as exc:
            self.sequencer_status.config(
                text=f"Regola non valida: {exc}",
                foreground="red",
            )
            return

        self.sequencer_scale_assignment_var.set(new_rules)
        self.sequencer_scale_assignment_bars_var.set("")
        self.sequencer_status.config(
            text=f"Regola {scale_id} {bars} aggiunta all'anteprima",
            foreground="blue",
        )

    def update_sequencer_scale_assignment_preview(self, *_):
        rules = self.sequencer_scale_assignment_var.get().strip()
        if not rules:
            self.sequencer_scale_assignment_preview_var.set(
                "Nessuna regola: tutte le battute usano sc0"
            )
            self.sequencer_scale_assignment_preview_label.configure(
                foreground="gray"
            )
            return
        try:
            assignments = self.parse_sequencer_scale_assignments(
                rules,
                self.sequencer_bars,
            )
        except ValueError as exc:
            self.sequencer_scale_assignment_preview_var.set(
                f"Regole non valide: {exc}"
            )
            self.sequencer_scale_assignment_preview_label.configure(
                foreground="red"
            )
            return

        scale_ids = [
            assignments.get(bar, 0)
            for bar in range(1, self.sequencer_bars + 1)
        ]
        ranges = []
        first_bar = 1
        for index in range(1, len(scale_ids) + 1):
            if index < len(scale_ids) and scale_ids[index] == scale_ids[index - 1]:
                continue
            last_bar = index
            bar_range = (
                str(first_bar)
                if first_bar == last_bar
                else f"{first_bar}–{last_bar}"
            )
            ranges.append(
                f"{bar_range}: "
                f"{self.get_sequencer_scale_label(scale_ids[index - 1])}"
            )
            first_bar = index + 1
        self.sequencer_scale_assignment_preview_var.set(
            "Anteprima: " + " · ".join(ranges)
        )
        self.sequencer_scale_assignment_preview_label.configure(
            foreground="darkgreen"
        )

    def get_sequencer_scale_intervals(self, scale_name):
        if scale_name == "personale":
            intervals = list(self.sequencer_custom_scale_intervals)
        elif scale_name in self.scale_map:
            intervals = list(self.scale_map[scale_name])
        else:
            raise ValueError("Scala non valida")
        if intervals[-1] != 12:
            intervals.append(12)
        return intervals

    def extract_shepard_source(
        self,
        source="scala",
        start_bar=1,
        end_bar=None,
        start_beat=None,
        end_beat=None,
        root_midi=None,
        chord_slots=None,
    ):
        if source not in ("scala", "accordi", "entrambe"):
            raise ValueError("source deve essere scala, accordi o entrambe")
        if (
            isinstance(self.sequencer_bars, bool)
            or not isinstance(self.sequencer_bars, int)
            or self.sequencer_bars < 1
        ):
            raise ValueError("Il sequencer non contiene battute valide")
        if isinstance(start_bar, bool) or not isinstance(start_bar, int) or not 1 <= start_bar <= self.sequencer_bars:
            raise ValueError("start_bar non valido")
        if end_bar is None:
            end_bar = self.sequencer_bars
        if isinstance(end_bar, bool) or not isinstance(end_bar, int) or not start_bar <= end_bar <= self.sequencer_bars:
            raise ValueError("end_bar non valido")

        try:
            numerator, denominator = self.get_sequencer_time_signature()
        except (AttributeError, TypeError, tk.TclError, ValueError):
            numerator, denominator = 4, 4
        beats_per_bar = Fraction(numerator * 4, denominator)
        bar_scales = [self.get_sequencer_scale(bar) for bar in range(self.sequencer_bars)]
        key = getattr(self, "sequencer_key_var", None)
        key_name = key.get() if key is not None else "C"
        scale_root = (
            normalize_shepard_root(root_midi)
            if root_midi is not None
            else self.C + self.note_names.index(key_name)
        )
        scale_data = None
        chord_data = None

        if source in ("scala", "entrambe"):
            scale_intervals_by_bar = [
                self.get_sequencer_scale_intervals(
                    self.get_sequencer_scale_name(bar)
                )
                for bar in range(self.sequencer_bars)
            ]
            scale_data = extract_shepard_scale_weights(
                scale_intervals_by_bar,
                scale_root,
                beats_per_bar=float(beats_per_bar),
                start_bar=start_bar,
                end_bar=end_bar,
                start_beat=start_beat,
                end_beat=end_beat,
            )

        if source in ("accordi", "entrambe"):
            if chord_slots is None:
                chord_slots = self.get_sequencer_chord_slots()
            chord_notes_by_slot = {}
            open_voicing = self.get_sequencer_open_voicing()
            armonia = "terze"
            for bar in range(start_bar - 1, end_bar):
                for slot_index, slot in enumerate(chord_slots[bar]):
                    if slot is None:
                        continue
                    degree = slot[0]
                    alteration = slot[3] if len(slot) == 4 else 0
                    root_pitch = bar_scales[bar][degree] + alteration
                    chord_pitches = transpose_chord_notes(
                        self.build_chord_notes(
                            bar_scales[bar][degree],
                            armonia,
                            3,
                            bar_scales[bar],
                            open_voicing=open_voicing,
                        ),
                        alteration,
                    )
                    chord_notes_by_slot[(bar, slot_index)] = chord_pitches
                    if root_pitch < 0 or root_pitch > 127:
                        raise ValueError("L'accordo contiene una nota fuori dal range MIDI")
            chord_data = extract_shepard_chord_weights(
                chord_slots,
                bar_scales,
                beats_per_bar=float(beats_per_bar),
                start_bar=start_bar,
                end_bar=end_bar,
                start_beat=start_beat,
                end_beat=end_beat,
                chord_notes_by_slot=chord_notes_by_slot,
                root_midi=root_midi,
            )

        if source == "scala":
            result = dict(scale_data)
            result["source"] = "scala"
            return result
        if source == "accordi":
            result = dict(chord_data)
            result["source"] = "accordi"
            return result

        combined_weights = {}
        for pitch_class, weight in scale_data["weights"].items():
            combined_weights[pitch_class] = combined_weights.get(pitch_class, 0.0) + weight
        for pitch_class, weight in chord_data["weights"].items():
            combined_weights[pitch_class] = combined_weights.get(pitch_class, 0.0) + weight
        root = normalize_shepard_root(root_midi) if root_midi is not None else scale_root
        return {
            "source": "entrambe",
            "root_midi": root,
            "pitch_classes": sorted(combined_weights),
            "weights": combined_weights,
            "interval_weights": {
                ((pitch - root % 12) % 12): weight
                for pitch, weight in combined_weights.items()
            },
        }

    @staticmethod
    def get_sequencer_scale_degree_names(intervals):
        degree_names = {
            0: "1", 1: "2b", 2: "2", 3: "3b", 4: "3", 5: "4",
            6: "4#", 7: "5", 8: "6b", 9: "6", 10: "7b", 11: "7",
        }
        scale_intervals = {interval for interval in intervals if interval < 12}
        if 6 in scale_intervals and 7 not in scale_intervals:
            degree_names[6] = "5b"
        if 8 in scale_intervals and 7 not in scale_intervals and 9 in scale_intervals:
            degree_names[8] = "5#"
        return [
            (interval, degree_names[interval])
            for interval in sorted(scale_intervals)
        ]

    @staticmethod
    def format_sequencer_scale_formula(intervals):
        return " ".join(
            degree_name
            for _, degree_name
            in MusicHarmonizerApp.get_sequencer_scale_degree_names(intervals)
        )

    @staticmethod
    def format_sequencer_scale_degrees(intervals):
        scale_intervals = {interval for interval in intervals if interval < 12}
        degree_slots = [[] for _ in range(7)]
        for interval, degree_name in MusicHarmonizerApp.get_sequencer_scale_degree_names(
            scale_intervals
        ):
            if interval == 0:
                degree_index = 0
            elif interval in (1, 2):
                degree_index = 1
            elif interval in (3, 4):
                degree_index = 2
            elif interval == 5:
                degree_index = 3
            elif interval == 6:
                degree_index = 4 if 7 not in scale_intervals else 3
            elif interval == 7:
                degree_index = 4
            elif interval == 8:
                degree_index = (
                    4
                    if 7 not in scale_intervals and 9 in scale_intervals
                    else 5
                )
            elif interval == 9:
                degree_index = 5
            else:
                degree_index = 6
            degree_slots[degree_index].append(degree_name)
        return " ".join(
            "/".join(degree_names) if degree_names else "—"
            for degree_names in degree_slots
        )

    def update_sequencer_custom_scale_display(self, *_):
        intervals = self.get_sequencer_scale_intervals(
            self.sequencer_scale_var.get()
        )
        self.sequencer_custom_scale_var.set(
            self.format_sequencer_scale_formula(intervals)
        )

    def apply_sequencer_custom_scale(self):
        intervals = self.parse_note_input(self.sequencer_custom_scale_var.get())
        if intervals is None:
            self.sequencer_status.config(text="Scala personale non valida", foreground="red")
            return
        candidate_intervals = list(intervals)
        if candidate_intervals[-1] != 12:
            candidate_intervals.append(12)
        if candidate_intervals == self.get_sequencer_scale_intervals(
            self.sequencer_scale_var.get()
        ):
            self.sequencer_status.config(
                text="Formula invariata: nessuna scala personale creata",
                foreground="blue",
            )
            return
        self.sequencer_custom_scale_intervals = intervals
        scale_choices = (*self.scale_map, "personale")
        for combo in self.sequencer_scale_combos:
            combo.configure(values=scale_choices)
        self.sequencer_scale_var.set("personale")
        self.update_sequencer_scale_displays()
        self.refresh_sequencer_chords()
        self.sequencer_status.config(text="Scala personale applicata", foreground="green")

    def render_sequencer_progression_page(self):
        for child in self.sequencer_progression_page.winfo_children():
            child.destroy()

        first_bar = self.sequencer_page * self.sequencer_bars_per_page
        last_bar = min(first_bar + self.sequencer_bars_per_page, self.sequencer_bars)
        self.sequencer_page_label.config(
            text=f"Battute {first_bar + 1}–{last_bar} / {self.sequencer_bars}"
        )
        self.sequencer_chord_combos = []
        self.sequencer_chord_duration_combos = []
        self.sequencer_chord_pause_combos = []
        self.sequencer_chord_slot_combos = [
            [] for _ in range(SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        self.sequencer_chord_duration_slot_combos = [
            [] for _ in range(SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        self.sequencer_chord_pause_slot_combos = [
            [] for _ in range(SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        self.sequencer_bar_scale_labels = {}
        headings = ttk.Frame(self.sequencer_progression_page)
        headings.pack(fill=tk.X, pady=(0, 1))
        slots_per_row = (SEQUENCER_MAX_CHORDS_PER_BAR + 1) // 2
        slot_rows = (SEQUENCER_MAX_CHORDS_PER_BAR + slots_per_row - 1) // slots_per_row
        ttk.Label(headings, text="Battuta", width=10).grid(
            row=0, column=0, sticky="nw", rowspan=slot_rows
        )
        for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
            ttk.Label(
                headings,
                text=f"Accordo {slot + 1} · durata · pausa",
            ).grid(
                row=slot // slots_per_row,
                column=slot % slots_per_row + 1,
                sticky="w",
                padx=(0, 8),
            )
        for bar in range(first_bar, last_bar):
            row = ttk.Frame(self.sequencer_progression_page)
            row.pack(fill=tk.X, pady=1)
            scale_label = ttk.Label(
                row,
                text=(
                    f"Battuta {bar + 1}\n"
                    f"{self.get_sequencer_scale_label(self.get_sequencer_scale_id(bar))}"
                ),
                width=34,
                wraplength=250,
                justify=tk.LEFT,
                anchor=tk.NW,
            )
            scale_label.grid(
                row=0, column=0, sticky="nw", padx=(2, 4), rowspan=slot_rows
            )
            self.sequencer_bar_scale_labels[bar] = scale_label
            for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                slot_frame = ttk.Frame(row)
                slot_frame.grid(
                    row=slot // slots_per_row,
                    column=slot % slots_per_row + 1,
                    sticky="w",
                    padx=(0, 8),
                )
                combo_values = ("—",) + self.get_sequencer_chord_options()
                combo = ttk.Combobox(
                    slot_frame,
                    textvariable=self.sequencer_chord_slot_vars[slot][bar],
                    values=combo_values,
                    state="readonly",
                    width=12,
                )
                combo.grid(row=0, column=0, padx=(0, 2))
                combo.bind(
                    "<<ComboboxSelected>>", self.refresh_sequencer_chord_views
                )
                self.sequencer_chord_slot_combos[slot].append(combo)
                if slot == 0:
                    self.sequencer_chord_combos.append(combo)

                duration_combo = ttk.Combobox(
                    slot_frame,
                    textvariable=self.sequencer_chord_duration_slot_vars[slot][bar],
                    values=self.get_sequencer_chord_duration_options(),
                    state="readonly",
                    width=7,
                )
                duration_combo.grid(row=0, column=1, padx=(0, 2))
                duration_combo.bind(
                    "<<ComboboxSelected>>", self.validate_sequencer_chord_timing
                )
                self.sequencer_chord_duration_slot_combos[slot].append(
                    duration_combo
                )
                if slot == 0:
                    self.sequencer_chord_duration_combos.append(duration_combo)

                pause_combo = ttk.Combobox(
                    slot_frame,
                    textvariable=self.sequencer_chord_pause_slot_vars[slot][bar],
                    values=self.get_sequencer_chord_pause_options(),
                    state="readonly",
                    width=7,
                )
                pause_combo.grid(row=0, column=2)
                pause_combo.bind(
                    "<<ComboboxSelected>>", self.validate_sequencer_chord_timing
                )
                self.sequencer_chord_pause_slot_combos[slot].append(pause_combo)
                if slot == 0:
                    self.sequencer_chord_pause_combos.append(pause_combo)

    def change_sequencer_page(self, page_delta):
        last_page = (self.sequencer_bars - 1) // self.sequencer_bars_per_page
        self.sequencer_page = min(max(self.sequencer_page + page_delta, 0), last_page)
        self.sequencer_selected_notes.clear()
        self.sequencer_selection_box = None
        self.render_sequencer_progression_page()
        self.refresh_sequencer_chords()

    def get_sequencer_chord_timing(self):
        return (
            [value.get() for value in self.sequencer_chord_duration_vars],
            [value.get() for value in self.sequencer_chord_pause_vars],
        )

    def validate_sequencer_chord_timing(self, *_):
        try:
            steps_per_bar = self.sequencer_steps_per_bar
            for bar in range(self.sequencer_bars):
                elapsed_steps = 0
                for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                    chord_var = self.sequencer_chord_slot_vars[slot][bar]
                    if not re.match(r"\s*\d+", chord_var.get()):
                        continue
                    pause_steps, duration_steps = (
                        self.get_sequencer_chord_timing_steps(bar, slot)
                    )
                    elapsed_steps += pause_steps + duration_steps
                    if elapsed_steps > steps_per_bar:
                        raise ValueError(
                            f"Battuta {bar + 1}, accordo {slot + 1}: "
                            "pause e durate superano la battuta"
                        )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Durata/pausa non valida: {exc}", foreground="red"
            )
            return False
        self.sequencer_status.config(
            text="Durate e pause degli accordi valide", foreground="green"
        )
        return True

    @staticmethod
    def format_sequencer_chord_steps(steps):
        value = Fraction(steps, 16)
        return f"{value.numerator}/{value.denominator}"

    @staticmethod
    def parse_sequencer_chord_steps(value, allow_none=False, bar_steps=None):
        if value == "Nessuna" and allow_none:
            return 0
        if value == "1/1" and bar_steps is not None:
            return bar_steps
        if not isinstance(value, str):
            raise ValueError("durata o pausa non valida")
        match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", value)
        if match is None:
            raise ValueError("durata o pausa non valida")
        try:
            steps = Fraction(int(match.group(1)), int(match.group(2))) * 16
        except ZeroDivisionError as exc:
            raise ValueError("durata o pausa non valida") from exc
        if steps.denominator != 1 or steps.numerator < 1:
            raise ValueError("usa valori multipli di 1/16")
        return steps.numerator

    def refresh_sequencer_chord_views(self, *_):
        self.redraw_sequencer_grid()
        self.redraw_sequencer_chord_timeline()
        self.validate_sequencer_chord_timing()

    def get_sequencer_chord_duration_options(self):
        options = ["1/1"]
        options.extend(
            label
            for label in (
                self.format_sequencer_chord_steps(steps)
                for steps in range(self.sequencer_steps_per_bar, 0, -1)
            )
            if label not in options
        )
        for slot_vars in self.sequencer_chord_duration_slot_vars:
            for var in slot_vars:
                value = var.get()
                if value not in options:
                    options.append(value)
        return tuple(options)

    def get_sequencer_chord_pause_options(self):
        options = ["Nessuna", "1/1"]
        options.extend(
            label
            for label in (
                self.format_sequencer_chord_steps(steps)
                for steps in range(self.sequencer_steps_per_bar, 0, -1)
            )
            if label not in options
        )
        for slot_vars in self.sequencer_chord_pause_slot_vars:
            for var in slot_vars:
                value = var.get()
                if value not in options:
                    options.append(value)
        return tuple(options)

    def get_sequencer_chord_options(self, scale=None):
        scale = scale or self.get_sequencer_scale()
        open_voicing = self.get_sequencer_open_voicing()
        return tuple(
            f"{degree + 1} - {self.get_chord_label(self.build_chord_notes(root, 'terze', 3, scale, open_voicing=open_voicing), root=root, open_voicing=open_voicing)}"
            for degree, root in enumerate(scale[:-1])
        )

    @staticmethod
    def expand_sequencer_bar_range(first_bar, last_bar):
        if not 1 <= first_bar <= last_bar <= SEQUENCER_MAX_BARS:
            raise ValueError(
                f"Intervallo battute non valido: usa valori da 1 a "
                f"{SEQUENCER_MAX_BARS} in ordine crescente"
            )
        return range(first_bar, last_bar + 1)

    @staticmethod
    def parse_sequencer_text_progression(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Inserisci almeno una battuta")

        entries = list(
            re.finditer(r"(\d+)(?:\s*t\s*(\d+))?\s*\(\s*([^()]*)\s*\)", value)
        )
        if not entries:
            raise ValueError("Usa il formato battuta(grado grado), per esempio 1(1 2)")

        progression = []
        seen_bars = set()
        previous_end = 0
        for match in entries:
            separator = value[previous_end:match.start()]
            if re.fullmatch(r"[\s;]*", separator) is None:
                raise ValueError("Separa le battute con spazi o punti e virgola")
            first_bar = int(match.group(1))
            last_bar = int(match.group(2) or first_bar)
            bars = MusicHarmonizerApp.expand_sequencer_bar_range(
                first_bar, last_bar
            )
            for bar in bars:
                if bar in seen_bars:
                    raise ValueError(f"La battuta {bar} è indicata più di una volta")
                seen_bars.add(bar)

            chord_text = match.group(3).strip()
            chord_tokens = re.split(r"[\s,]+", chord_text) if chord_text else []
            if len(chord_tokens) > SEQUENCER_MAX_CHORDS_PER_BAR:
                raise ValueError(
                    f"La battuta {first_bar} supera il limite di "
                    f"{SEQUENCER_MAX_CHORDS_PER_BAR} accordi"
                )

            degrees = []
            for token in chord_tokens:
                parsed = re.fullmatch(r"(\d+)([#b]?)", token)
                if parsed is None or int(parsed.group(1)) < 1:
                    raise ValueError(
                        f"Grado non valido «{token}» nella battuta {first_bar}"
                    )
                alteration = (
                    1 if parsed.group(2) == "#" else
                    -1 if parsed.group(2) == "b" else
                    0
                )
                degrees.append((int(parsed.group(1)) - 1, alteration))
            progression.extend((bar, degrees.copy()) for bar in bars)
            previous_end = match.end()

        if re.fullmatch(r"[\s;]*", value[previous_end:]) is None:
            raise ValueError("Formato non valido; usa battuta(grado grado)")
        return progression

    def enter_sequencer_cadence_preset(self):
        preset_name = self.sequencer_cadence_var.get()
        cadence = SEQUENCER_CADENCE_PRESETS.get(preset_name)
        if cadence is None:
            self.sequencer_status.config(
                text="Seleziona una cadenza valida", foreground="red"
            )
            return
        self.enter_sequencer_text_progression(initial_value=cadence)

    def enter_sequencer_text_progression(self, initial_value=None):
        value = simpledialog.askstring(
            "Progressione testuale",
            "Inserisci fino a 32 battute, per esempio "
            "1t4(2 4 5) 8t16(2 4 3 5 1). "
            "Il range t include entrambe le battute. "
            "Massimo 16 accordi per battuta; b/# altera la tonica di un semitono; "
            "() indica nessun accordo.",
            parent=self.root,
            initialvalue=initial_value,
        )
        if value is None:
            return

        try:
            progression = self.parse_sequencer_text_progression(value)
            for bar, degrees in progression:
                if not 1 <= bar <= self.sequencer_bars:
                    raise ValueError(
                        f"La battuta deve essere compresa tra 1 e {self.sequencer_bars}"
                    )
                scale_size = len(self.get_sequencer_scale(bar - 1)) - 1
                if len(degrees) > min(
                    SEQUENCER_MAX_CHORDS_PER_BAR,
                    self.sequencer_steps_per_bar,
                ):
                    raise ValueError(
                        f"La battuta {bar} non contiene abbastanza sedicesimi "
                        "per tutti gli accordi"
                    )
                if any(degree >= scale_size for degree, _ in degrees):
                    raise ValueError(
                        f"Grado non disponibile nella scala attiva "
                        f"(battuta {bar})"
                    )

            for bar, degrees in progression:
                bar_index = bar - 1
                if not degrees:
                    for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                        self.sequencer_chord_slot_vars[slot][bar_index].set("—")
                        self.sequencer_chord_duration_slot_vars[slot][bar_index].set(
                            "1/4"
                        )
                        self.sequencer_chord_pause_slot_vars[slot][bar_index].set(
                            "Nessuna"
                        )
                    continue
                base_steps, extra_steps = divmod(
                    self.sequencer_steps_per_bar, len(degrees)
                )
                for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                    chord_var = self.sequencer_chord_slot_vars[slot][bar_index]
                    duration_var = self.sequencer_chord_duration_slot_vars[slot][bar_index]
                    pause_var = self.sequencer_chord_pause_slot_vars[slot][bar_index]
                    if slot >= len(degrees):
                        chord_var.set("—")
                        duration_var.set("1/4")
                        pause_var.set("Nessuna")
                        continue

                    degree, alteration = degrees[slot]
                    accidental = "#" if alteration > 0 else "b" if alteration < 0 else ""
                    chord_var.set(f"{degree + 1}{accidental}")
                    duration_steps = base_steps + (slot < extra_steps)
                    duration_var.set(
                        self.format_sequencer_chord_steps(duration_steps)
                    )
                    pause_var.set("Nessuna")

            self.sequencer_page = (progression[0][0] - 1) // self.sequencer_bars_per_page
            self.render_sequencer_progression_page()
            self.refresh_sequencer_chords()
            self.validate_sequencer_chord_timing()
            chord_count = sum(len(degrees) for _, degrees in progression)
            self.sequencer_status.config(
                text=(
                    f"Importati {chord_count} accordi in "
                    f"{len(progression)} battute"
                ),
                foreground="green",
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Progressione testuale non valida: {exc}",
                foreground="red",
            )

    @staticmethod
    def parse_sequencer_text_melody(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Inserisci almeno una battuta")

        entries = list(
            re.finditer(r"(\d+)(?:\s*t\s*(\d+))?\s*\(\s*([^()]*)\s*\)", value)
        )
        if not entries:
            raise ValueError("Usa il formato battuta(nota nota# notab)")

        melody = []
        seen_bars = set()
        previous_end = 0
        for match in entries:
            separator = value[previous_end:match.start()]
            if re.fullmatch(r"[\s;]*", separator) is None:
                raise ValueError("Separa le battute con spazi o punti e virgola")
            first_bar = int(match.group(1))
            last_bar = int(match.group(2) or first_bar)
            bars = MusicHarmonizerApp.expand_sequencer_bar_range(
                first_bar, last_bar
            )
            for bar in bars:
                if bar in seen_bars:
                    raise ValueError(f"La battuta {bar} è indicata più di una volta")
                seen_bars.add(bar)

            note_text = match.group(3).strip()
            note_tokens = re.split(r"[\s,]+", note_text) if note_text else []
            if len(note_tokens) > SEQUENCER_MAX_NOTES_PER_BAR:
                raise ValueError(
                    f"La battuta {bar} supera il limite di "
                    f"{SEQUENCER_MAX_NOTES_PER_BAR} note"
                )

            notes = []
            for token in note_tokens:
                parsed = re.fullmatch(r"(\d+)([#b]*)", token)
                if parsed is None or int(parsed.group(1)) < 1:
                    raise ValueError(
                        f"Nota non valida «{token}» nella battuta {first_bar}"
                    )
                degree = int(parsed.group(1))
                if degree > SEQUENCER_MAX_MELODY_DEGREE:
                    raise ValueError(
                        f"Il grado deve essere compreso tra 1 e "
                        f"{SEQUENCER_MAX_MELODY_DEGREE}"
                    )
                alteration = sum(
                    1 if accidental == "#" else -1
                    for accidental in parsed.group(2)
                )
                notes.append((degree, alteration))
            melody.extend((bar, notes.copy()) for bar in bars)
            previous_end = match.end()

        if re.fullmatch(r"[\s;]*", value[previous_end:]) is None:
            raise ValueError("Formato non valido; usa battuta(nota nota# notab)")
        return melody

    def enter_sequencer_text_melody(self):
        value = simpledialog.askstring(
            "Melodia testuale",
            "Inserisci fino a 32 battute, per esempio "
            "1t6(6 14 18 22) 7t10(1 3 5 7). "
            "Il range t include entrambe le battute. "
            "I gradi partono dall'ottava selezionata in Impostazioni. "
            "Gradi da 1 a 24; massimo 32 note per battuta; () svuota la battuta.",
            parent=self.root,
        )
        if value is None:
            return

        try:
            melody = self.parse_sequencer_text_melody(value)
            scale = self.get_sequencer_scale()
            selected_octave_offset = 12 * (self.sequencer_octave - 4)
            resolved_melody = []
            for bar, notes in melody:
                if not 1 <= bar <= self.sequencer_bars:
                    raise ValueError(
                        f"La battuta deve essere compresa tra 1 e {self.sequencer_bars}"
                    )
                pitches = []
                for degree, alteration in notes:
                    degrees_per_octave = len(scale) - 1
                    octave, scale_index = divmod(degree - 1, degrees_per_octave)
                    pitch = (
                        scale[scale_index]
                        + 12 * octave
                        + selected_octave_offset
                        + alteration
                    )
                    if not 0 <= pitch <= 127:
                        raise ValueError(
                            f"Nota fuori dall'intervallo MIDI nella battuta {bar}"
                        )
                    pitches.append(pitch)
                resolved_melody.append((bar, pitches))

            for bar, pitches in resolved_melody:
                bar_start = (bar - 1) * self.sequencer_steps_per_bar
                bar_end = bar * self.sequencer_steps_per_bar
                old_notes = {
                    note
                    for note in self.sequencer_notes
                    if bar_start <= note[0] < bar_end
                }
                self.sequencer_notes.difference_update(old_notes)
                self.sequencer_selected_notes.difference_update(old_notes)
                for note in old_notes:
                    self.sequencer_note_lengths.pop(note, None)

                if pitches:
                    duration_steps = self.sequencer_steps_per_bar / len(pitches)
                    for index, pitch in enumerate(pitches):
                        note = (bar_start + index * duration_steps, pitch)
                        self.sequencer_notes.add(note)
                        self.sequencer_note_lengths[note] = duration_steps

            self.sequencer_page = (
                (resolved_melody[0][0] - 1) // self.sequencer_bars_per_page
            )
            self.redraw_sequencer_grid()
            note_count = sum(len(notes) for _, notes in resolved_melody)
            self.sequencer_status.config(
                text=f"Importate {note_count} note in {len(melody)} battute",
                foreground="green",
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Melodia testuale non valida: {exc}",
                foreground="red",
            )

    def get_sequencer_open_voicing(self):
        variable = getattr(self, "sequencer_open_voicing_var", None)
        return bool(variable.get()) if variable is not None else False

    def get_sequencer_chord_slots(self):
        progression = []
        for bar in range(self.sequencer_bars):
            scale_size = len(self.get_sequencer_scale(bar)) - 1
            bar_slots = []
            for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                chord_var = self.sequencer_chord_slot_vars[slot][bar]
                match = re.match(r"\s*(\d+)([#b]?)", chord_var.get())
                if match is None:
                    bar_slots.append(None)
                    continue
                degree = min(max(int(match.group(1)) - 1, 0), scale_size - 1)
                alteration = (
                    1 if match.group(2) == "#" else
                    -1 if match.group(2) == "b" else
                    0
                )
                bar_slots.append((
                    degree,
                    self.sequencer_chord_duration_slot_vars[slot][bar].get(),
                    self.sequencer_chord_pause_slot_vars[slot][bar].get(),
                    alteration,
                ))
            progression.append(bar_slots)
        return progression

    def get_sequencer_chord_timing_steps(self, bar, slot=0):
        duration = self.parse_sequencer_chord_steps(
            self.sequencer_chord_duration_slot_vars[slot][bar].get(),
            bar_steps=self.sequencer_steps_per_bar,
        )
        pause = self.parse_sequencer_chord_steps(
            self.sequencer_chord_pause_slot_vars[slot][bar].get(),
            allow_none=True,
            bar_steps=self.sequencer_steps_per_bar,
        )
        if duration + pause > self.sequencer_steps_per_bar:
            raise ValueError(f"Battuta {bar + 1}: durata e pausa oltre la battuta")
        return pause, duration

    def redraw_sequencer_chord_timeline(self, *_):
        canvas = getattr(self, "sequencer_chord_timeline_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("chord_timeline")
        first_bar = self.sequencer_page * self.sequencer_bars_per_page
        visible_bars = min(
            self.sequencer_bars_per_page, self.sequencer_bars - first_bar
        )
        steps_per_bar = self.sequencer_steps_per_bar
        left = self.sequencer_chord_timeline_left
        top = self.sequencer_chord_timeline_top
        step_width = self.sequencer_cell_width
        lane_bottom = top + self.sequencer_chord_timeline_height
        chord_colors = (
            ("#8fbd98", "#356b43", "#173a22"),
            ("#a7c7e7", "#315b82", "#173a5d"),
            ("#e6c27a", "#8a6720", "#5a4210"),
            ("#c7a6d8", "#68417d", "#452b56"),
        )
        try:
            _, denominator = self.get_sequencer_time_signature()
            main_beat_steps = 16 // denominator
        except ValueError:
            main_beat_steps = 4

        canvas_width = (
            left + visible_bars * steps_per_bar * step_width + 2
        )
        canvas.configure(
            scrollregion=(
                0,
                0,
                canvas_width,
                lane_bottom,
            )
        )
        canvas.create_text(
            left - 6,
            (top + lane_bottom) / 2,
            text="Accordi",
            anchor=tk.E,
            fill="#344054",
            font=("TkDefaultFont", 7, "bold"),
            tags=("chord_timeline",),
        )
        for visible_bar in range(visible_bars):
            bar = first_bar + visible_bar
            bar_x = left + visible_bar * steps_per_bar * step_width
            bar_end = bar_x + steps_per_bar * step_width
            canvas.create_text(
                (bar_x + bar_end) / 2,
                12,
                text=f"Battuta {bar + 1}",
                fill="#333333",
                tags=("chord_timeline",),
            )
            canvas.create_rectangle(
                bar_x,
                top + 3,
                bar_end,
                lane_bottom - 2,
                fill="#f3f5f7",
                outline="#c7cdd4",
                tags=("chord_timeline",),
            )
            for step in range(steps_per_bar + 1):
                x = bar_x + step * step_width
                if step in (0, steps_per_bar) or step % main_beat_steps == 0:
                    color, line_width = "#8793a0", 2
                elif step % 4 == 0:
                    color, line_width = "#b9c1ca", 2
                elif step % 2 == 0:
                    color, line_width = "#b9c1ca", 1
                else:
                    color, line_width = "#e0e4e8", 1
                canvas.create_line(
                    x,
                    top + 3,
                    x,
                    lane_bottom - 2,
                    fill=color,
                    width=line_width,
                    tags=("chord_timeline",),
                )
            try:
                cursor_steps = 0
                for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                    chord_var = self.sequencer_chord_slot_vars[slot][bar]
                    match = re.match(r"\s*\d+", chord_var.get())
                    if match is None:
                        continue
                    pause_steps, duration_steps = (
                        self.get_sequencer_chord_timing_steps(bar, slot)
                    )
                    if cursor_steps + pause_steps + duration_steps > steps_per_bar:
                        raise ValueError("gli accordi superano la battuta")
                    pause_label = (
                        "Nessuna"
                        if pause_steps == 0
                        else self.format_sequencer_chord_steps(pause_steps)
                    )
                    duration_label = self.format_sequencer_chord_steps(
                        duration_steps
                    )
                    pause_start = bar_x + cursor_steps * step_width
                    block_start = pause_start + pause_steps * step_width
                    block_end = block_start + duration_steps * step_width
                    block_top = top + 5
                    block_bottom = lane_bottom - 4
                    slot_tag = f"chord_slot_{bar}_{slot}"
                    if pause_steps:
                        canvas.create_rectangle(
                            pause_start,
                            top + 3,
                            block_start,
                            lane_bottom - 2,
                            fill="#e7eaee",
                            outline="#aab2bd",
                            dash=(3, 2),
                            tags=("chord_timeline",),
                        )
                    chord_name = chord_var.get().partition(" - ")[2] or chord_var.get()
                    fill, outline, text_fill = chord_colors[
                        slot % len(chord_colors)
                    ]
                    tags = (
                        "chord_timeline",
                        "chord_block",
                        f"chord_bar_{bar}",
                        slot_tag,
                    )
                    canvas.create_rectangle(
                        block_start,
                        block_top,
                        block_end,
                        block_bottom,
                        fill=fill,
                        outline=outline,
                        width=2,
                        tags=tags,
                    )
                    edge_width = min(6, (block_end - block_start) / 3)
                    canvas.create_line(
                        block_start + edge_width,
                        block_top + 1,
                        block_start + edge_width,
                        block_bottom - 1,
                        fill=outline,
                        width=2,
                        tags=tags,
                    )
                    canvas.create_line(
                        block_end - edge_width,
                        block_top + 1,
                        block_end - edge_width,
                        block_bottom - 1,
                        fill=outline,
                        width=2,
                        tags=tags,
                    )
                    block_width = block_end - block_start
                    if block_width >= 180:
                        visible_label = (
                            f"{chord_name} | Pausa: {pause_label} | "
                            f"Durata: {duration_label}"
                        )
                    elif block_width >= 56:
                        visible_label = f"{chord_name} · {duration_label}"
                    else:
                        visible_label = chord_name if block_width >= 28 else ""
                    if visible_label:
                        canvas.create_text(
                            (block_start + block_end) / 2,
                            (block_top + block_bottom) / 2,
                            text=visible_label,
                            fill=text_fill,
                            font=("TkDefaultFont", 7, "bold"),
                            tags=tags,
                        )
                    cursor_steps += pause_steps + duration_steps
            except (ValueError, tk.TclError):
                canvas.create_text(
                    bar_x + 6,
                    (top + lane_bottom) / 2,
                    text="Durata/pausa non valida",
                    anchor=tk.W,
                    fill="#b42318",
                    font=("TkDefaultFont", 7),
                    tags=("chord_timeline",),
                )

        canvas.tag_raise("chord_timeline")

    def is_sequencer_chord_timeline_event(self, event):
        canvas = getattr(self, "sequencer_chord_timeline_canvas", None)
        top = getattr(self, "sequencer_chord_timeline_top", None)
        height = getattr(self, "sequencer_chord_timeline_height", 0)
        if canvas is None or top is None or not height:
            return False
        event_canvas = getattr(event, "widget", None)
        if event_canvas is not None:
            return event_canvas is canvas
        return top <= event.y < top + height

    def get_sequencer_chord_timeline_hit(self, event):
        canvas = self.sequencer_chord_timeline_canvas
        x = canvas.canvasx(event.x)
        if not self.is_sequencer_chord_timeline_event(event):
            return None
        first_bar = self.sequencer_page * self.sequencer_bars_per_page
        left = self.sequencer_chord_timeline_left
        step_width = self.sequencer_cell_width
        visible_bars = min(
            self.sequencer_bars_per_page, self.sequencer_bars - first_bar
        )
        for visible_bar in range(visible_bars):
            bar = first_bar + visible_bar
            bar_x = left + visible_bar * self.sequencer_steps_per_bar * step_width
            cursor_steps = 0
            for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
                chord_var = self.sequencer_chord_slot_vars[slot][bar]
                if not re.match(r"\s*\d+", chord_var.get()):
                    continue
                try:
                    pause_steps, duration_steps = (
                        self.get_sequencer_chord_timing_steps(bar, slot)
                    )
                except ValueError:
                    break
                if (
                    cursor_steps + pause_steps + duration_steps
                    > self.sequencer_steps_per_bar
                ):
                    break
                block_start = bar_x + (cursor_steps + pause_steps) * step_width
                block_end = block_start + duration_steps * step_width
                if block_start <= x <= block_end:
                    edge_width = min(6, (block_end - block_start) / 3)
                    distance_left = x - block_start
                    distance_right = block_end - x
                    if (
                        distance_left <= edge_width
                        and distance_left <= distance_right
                    ):
                        mode = "left"
                    elif distance_right <= edge_width:
                        mode = "right"
                    else:
                        mode = "move"
                    return bar, slot, mode
                cursor_steps += pause_steps + duration_steps
        return None

    def begin_sequencer_chord_drag(self, event):
        hit = self.get_sequencer_chord_timeline_hit(event)
        if hit is None:
            self.sequencer_chord_drag = None
            return
        bar, slot, mode = hit
        pause_steps, duration_steps = self.get_sequencer_chord_timing_steps(
            bar, slot
        )
        canvas = self.sequencer_chord_timeline_canvas
        self.sequencer_chord_drag = {
            "bar": bar,
            "slot": slot,
            "mode": mode,
            "start_x": canvas.canvasx(event.x),
            "pause_steps": pause_steps,
            "duration_steps": duration_steps,
        }
        canvas.configure(cursor="sb_h_double_arrow" if mode != "move" else "fleur")
        return "break"

    def drag_sequencer_chord(self, event):
        drag = getattr(self, "sequencer_chord_drag", None)
        if drag is None:
            return
        canvas = self.sequencer_chord_timeline_canvas
        delta_steps = round(
            (
                canvas.canvasx(event.x) - drag["start_x"]
            )
            / self.sequencer_cell_width
        )
        bar = drag["bar"]
        slot = drag["slot"]
        start = drag["pause_steps"]
        duration = drag["duration_steps"]
        end = start + duration
        previous_steps = 0
        following_steps = 0
        for other_slot in range(SEQUENCER_MAX_CHORDS_PER_BAR):
            chord_var = self.sequencer_chord_slot_vars[other_slot][bar]
            if other_slot == slot or not re.match(r"\s*\d+", chord_var.get()):
                continue
            other_pause, other_duration = (
                self.get_sequencer_chord_timing_steps(bar, other_slot)
            )
            if other_slot < slot:
                previous_steps += other_pause + other_duration
            else:
                following_steps += other_pause + other_duration
        available_end = self.sequencer_steps_per_bar - following_steps
        if drag["mode"] == "move":
            start = min(
                max(start + delta_steps, 0),
                available_end - previous_steps - duration,
            )
        elif drag["mode"] == "left":
            start = min(max(start + delta_steps, 0), end - 1)
            duration = end - start
        else:
            duration = min(
                max(duration + delta_steps, 1),
                available_end - previous_steps - start,
            )
        self.sequencer_chord_pause_slot_vars[slot][bar].set(
            "Nessuna" if start == 0 else self.format_sequencer_chord_steps(start)
        )
        self.sequencer_chord_duration_slot_vars[slot][bar].set(
            self.format_sequencer_chord_steps(duration)
        )
        return "break"

    def finish_sequencer_chord_drag(self, *_):
        if getattr(self, "sequencer_chord_drag", None) is None:
            return
        self.sequencer_chord_drag = None
        self.validate_sequencer_chord_timing()
        self.redraw_sequencer_chord_timeline()
        return "break"

    def update_sequencer_chord_timeline_hover(self, event):
        canvas = self.sequencer_chord_timeline_canvas
        if not self.is_sequencer_chord_timeline_event(event):
            canvas.configure(cursor="")
            return
        hit = self.get_sequencer_chord_timeline_hit(event)
        if hit is None:
            canvas.configure(cursor="")
            return
        bar, slot, mode = hit
        canvas.configure(cursor="sb_h_double_arrow" if mode != "move" else "fleur")
        try:
            pause_steps, duration_steps = self.get_sequencer_chord_timing_steps(
                bar, slot
            )
            pause_label = (
                "Nessuna"
                if pause_steps == 0
                else self.format_sequencer_chord_steps(pause_steps)
            )
            duration_label = self.format_sequencer_chord_steps(duration_steps)
        except ValueError:
            return
        chord_name = (
            self.sequencer_chord_slot_vars[slot][bar]
            .get()
            .partition(" - ")[2]
        )
        self.sequencer_status.config(
            text=(
                f"Battuta {bar + 1}, accordo {slot + 1}: {chord_name} | "
                f"Offset: {pause_label} | Durata: {duration_label}"
            ),
            foreground="blue",
        )

    def apply_sequencer_harmonic_preset(self):
        self._apply_sequencer_harmonic_preset(start_bar=1)

    def apply_sequencer_harmonic_preset_here(self):
        try:
            start_bar = int(self.sequencer_preset_start_bar_var.get())
        except (ValueError, tk.TclError):
            self.sequencer_status.config(
                text="Inserisci un numero di battuta valido", foreground="red"
            )
            return
        self._apply_sequencer_harmonic_preset(start_bar)

    def _apply_sequencer_harmonic_preset(self, start_bar):
        preset_name = self.sequencer_preset_var.get()
        degrees = SEQUENCER_HARMONIC_PRESETS.get(preset_name)
        if degrees is None:
            self.sequencer_status.config(
                text="Seleziona un giro armonico valido", foreground="red"
            )
            return

        try:
            if preset_name.startswith("Rock mixolidio:"):
                self.sequencer_scale_var.set("misolidia")
            if not isinstance(start_bar, int) or not 1 <= start_bar <= self.sequencer_bars:
                raise ValueError(
                    f"La battuta iniziale deve essere compresa tra 1 e {self.sequencer_bars}"
                )
            remaining_bars = self.sequencer_bars - start_bar + 1
            if len(degrees) > remaining_bars:
                raise ValueError(
                    f"Il giro richiede {len(degrees)} battute, ma dalla battuta "
                    f"{start_bar} ne restano {remaining_bars}"
                )
            end_bar = start_bar + len(degrees) - 1
            for bar, degree in enumerate(degrees, start=start_bar - 1):
                scale_size = len(self.get_sequencer_scale(bar)) - 1
                if degree > scale_size:
                    raise ValueError(
                        f"Il giro richiede almeno {degree} gradi; "
                        f"la scala attiva nella battuta {bar + 1} "
                        f"ne contiene {scale_size}"
                    )
            for bar, degree in enumerate(degrees, start=start_bar - 1):
                self.sequencer_chord_vars[bar].set(str(degree))
                for slot in range(1, SEQUENCER_MAX_CHORDS_PER_BAR):
                    self.sequencer_chord_slot_vars[slot][bar].set("—")
            self.sequencer_page = (start_bar - 1) // self.sequencer_bars_per_page
            self.render_sequencer_progression_page()
            self.refresh_sequencer_chords()
            untouched_bars = self.sequencer_bars - len(degrees)
            self.sequencer_status.config(
                text=(
                    f"Giro «{preset_name}» applicato alle battute "
                    f"{start_bar}–{end_bar}; le altre {untouched_bars} "
                    "battute non sono state modificate"
                ),
                foreground="green",
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Impossibile applicare il giro armonico: {exc}",
                foreground="red",
            )

    def get_sequencer_chord_degrees(self):
        degrees = []
        for index, chord_var in enumerate(self.sequencer_chord_vars):
            scale_size = len(self.get_sequencer_scale(index)) - 1
            match = re.match(r"\s*(\d+)", chord_var.get())
            degree = (
                int(match.group(1)) - 1
                if match
                else [0, 4, 5, 3][index % 4]
            )
            degrees.append(min(max(degree, 0), scale_size - 1))
        return degrees

    def refresh_sequencer_chords(self, *_):
        if not hasattr(self, "sequencer_chord_slot_combos"):
            return
        try:
            scales = [
                self.get_sequencer_scale(bar)
                for bar in range(self.sequencer_bars)
            ]
            for chord_vars in self.sequencer_chord_slot_vars:
                for bar, chord_var in enumerate(chord_vars):
                    scale = scales[bar]
                    scale_size = len(scale) - 1
                    match = re.match(r"\s*(\d+)([#b]?)", chord_var.get())
                    if match is None:
                        continue
                    degree = int(match.group(1)) - 1
                    degree = min(max(degree, 0), scale_size - 1)
                    alteration = (
                        1 if match.group(2) == "#" else
                        -1 if match.group(2) == "b" else
                        0
                    )
                    root = scale[degree] + alteration
                    open_voicing = self.get_sequencer_open_voicing()
                    chord = transpose_chord_notes(
                        self.build_chord_notes(
                            scale[degree],
                            "terze",
                            3,
                            scale,
                            open_voicing=open_voicing,
                        ),
                        alteration,
                    )
                    label = self.get_chord_label(
                        chord,
                        root=root,
                        root_name=(
                            self.get_diatonic_pitch_name(
                                root % 12, scale[0] % 12, degree
                            )
                            if alteration
                            else None
                        ),
                        open_voicing=open_voicing,
                    )
                    accidental = "#" if alteration > 0 else "b" if alteration < 0 else ""
                    chord_var.set(f"{degree + 1}{accidental} - {label}")
            options = []
            for scale in scales:
                options.extend(
                    option
                    for option in self.get_sequencer_chord_options(scale)
                    if option not in options
                )
            for chord_vars in self.sequencer_chord_slot_vars:
                for chord_var in chord_vars:
                    value = chord_var.get()
                    if value != "—" and value not in options:
                        options.append(value)
            for combos in self.sequencer_chord_slot_combos:
                values = ("—",) + tuple(options)
                for combo in combos:
                    combo.configure(values=values)
            self.redraw_sequencer_grid()
            self.redraw_sequencer_chord_timeline()
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(text=f"Impossibile aggiornare gli accordi: {exc}", foreground="red")

    def redraw_sequencer_grid(self, *_):
        if not hasattr(self, "sequencer_canvas"):
            return
        canvas = self.sequencer_canvas
        canvas.delete("all")
        left = 44
        note_top = 0
        cell_width = self.sequencer_cell_width
        cell_height = self.sequencer_cell_height
        first_bar = self.sequencer_page * self.sequencer_bars_per_page
        visible_bars = min(self.sequencer_bars_per_page, self.sequencer_bars - first_bar)
        visible_steps = visible_bars * self.sequencer_steps_per_bar
        try:
            _, denominator = self.get_sequencer_time_signature()
            steps_per_beat = 16 // denominator
        except ValueError:
            steps_per_beat = 4
        width = left + visible_steps * cell_width
        height = note_top + (self.sequencer_high_note - self.sequencer_low_note + 1) * cell_height

        try:
            scales = [
                self.get_sequencer_scale(first_bar + bar)
                for bar in range(visible_bars)
            ]
            scale_pcs = [
                {note % 12 for note in scale}
                for scale in scales
            ]
            chord_pcs_by_bar = []
            altered_chord_pcs_by_bar = []
            for bar, bar_slots in enumerate(
                self.get_sequencer_chord_slots()[
                    first_bar:first_bar + visible_bars
                ]
            ):
                scale = scales[bar]
                pitch_classes = set()
                altered_pitch_classes = set()
                for chord_slot in bar_slots:
                    if chord_slot is None:
                        continue
                    degree = chord_slot[0]
                    alteration = chord_slot[3]
                    chord = transpose_chord_notes(
                        self.build_chord_notes(
                            scale[degree], "terze", 3, scale
                        ),
                        alteration,
                    )
                    chord_pitch_classes = {note % 12 for note in chord}
                    pitch_classes.update(chord_pitch_classes)
                    if alteration:
                        altered_pitch_classes.update(chord_pitch_classes)
                chord_pcs_by_bar.append(pitch_classes)
                altered_chord_pcs_by_bar.append(altered_pitch_classes)
        except (ValueError, tk.TclError):
            scales = []
            scale_pcs = [set() for _ in range(visible_bars)]
            chord_pcs_by_bar = [set() for _ in range(visible_bars)]
            altered_chord_pcs_by_bar = [set() for _ in range(visible_bars)]

        for pitch in range(self.sequencer_high_note, self.sequencer_low_note - 1, -1):
            row = self.sequencer_high_note - pitch
            y = note_top + row * cell_height
            canvas.create_text(left - 6, y + cell_height / 2, text=self.get_note_name(pitch), anchor=tk.E, fill="#333333")
            for visible_step in range(visible_steps):
                bar = visible_step // self.sequencer_steps_per_bar
                absolute_step = first_bar * self.sequencer_steps_per_bar + visible_step
                x = left + visible_step * cell_width
                pitch_class = pitch % 12
                if pitch_class in altered_chord_pcs_by_bar[bar]:
                    fill = "#8acb88"
                elif pitch_class in chord_pcs_by_bar[bar]:
                    fill = "#c8e6c9"
                elif pitch_class in scale_pcs[bar]:
                    fill = "#244f78"
                else:
                    fill = "#f0f0f0" if pitch_class in (1, 3, 6, 8, 10) else "#ffffff"
                if (absolute_step, pitch) in self.sequencer_notes:
                    fill = "#287a55"
                outline = "#9aa0a6" if visible_step % steps_per_beat else "#626a73"
                if (absolute_step, pitch) in self.sequencer_selected_notes:
                    outline = "#e65100"
                canvas.create_rectangle(
                    x,
                    y,
                    x + cell_width,
                    y + cell_height,
                    fill=fill,
                    outline=outline,
                    width=2 if visible_step % self.sequencer_steps_per_bar == 0 else 1,
                )

        page_start = first_bar * self.sequencer_steps_per_bar
        page_end = page_start + visible_steps
        for step, pitch in self.sequencer_notes:
            if not self.sequencer_low_note <= pitch <= self.sequencer_high_note:
                continue
            length_steps = self.sequencer_note_lengths.get(
                (step, pitch),
                self.get_sequencer_note_duration_steps("1/16"),
            )
            if (
                scales
                and getattr(self, "sequencer_rubato_target_ratio", None) is not None
            ):
                bar = min(
                    self.sequencer_bars - 1,
                    int(step // self.sequencer_steps_per_bar),
                )
                length_steps *= self.get_sequencer_rubato_factor(
                    pitch, self.get_sequencer_scale(bar)
                )
            note_start = step
            note_end = step + length_steps
            if note_end <= page_start or note_start >= page_end:
                continue
            visible_start = max(note_start, page_start)
            visible_end = min(note_end, page_end)
            x1 = left + (visible_start - page_start) * cell_width
            x2 = left + (visible_end - page_start) * cell_width
            y1 = note_top + (self.sequencer_high_note - pitch) * cell_height
            visible_bar = int(step // self.sequencer_steps_per_bar) - first_bar
            altered_note = (
                0 <= visible_bar < len(altered_chord_pcs_by_bar)
                and pitch % 12 in altered_chord_pcs_by_bar[visible_bar]
            )
            if altered_note:
                color = "#14532d"
            else:
                color = (
                    "#287a55"
                    if (step, pitch) in self.sequencer_selected_notes
                    else "#35966a"
                )
            canvas.create_rectangle(
                x1,
                y1 + 3,
                max(x1 + 2, x2),
                y1 + cell_height - 3,
                fill=color,
                outline="#17482e",
                tags=("melody_note", f"note_{step}_{pitch}"),
            )

        if self.sequencer_selection_box is not None:
            first_step, highest_pitch, last_step, lowest_pitch = self.sequencer_selection_box
            page_start = first_bar * self.sequencer_steps_per_bar
            x1 = left + (first_step - page_start) * cell_width
            x2 = left + (last_step - page_start + 1) * cell_width
            y1 = note_top + (self.sequencer_high_note - highest_pitch) * cell_height
            y2 = note_top + (self.sequencer_high_note - lowest_pitch + 1) * cell_height
            canvas.create_rectangle(
                x1, y1, x2, y2, outline="#e65100", width=2, dash=(4, 2), tags="selection"
            )
        canvas.configure(scrollregion=(0, 0, width + 2, height + 2))
        self.redraw_sequencer_chord_timeline()

    def get_sequencer_cell_from_event(self, event):
        x = self.sequencer_canvas.canvasx(event.x) - 44
        y = self.sequencer_canvas.canvasy(event.y)
        if x < 0 or y < 0:
            return None
        visible_step = int(x // self.sequencer_cell_width)
        row = int(y // self.sequencer_cell_height)
        visible_steps = self.sequencer_bars_per_page * self.sequencer_steps_per_bar
        pitch = self.sequencer_high_note - row
        if visible_step >= visible_steps or not self.sequencer_low_note <= pitch <= self.sequencer_high_note:
            return None
        step = (
            self.sequencer_page * self.sequencer_bars_per_page * self.sequencer_steps_per_bar
            + visible_step
        )
        if step >= self.sequencer_bars * self.sequencer_steps_per_bar:
            return None
        return step, pitch

    def begin_sequencer_mouse_action(self, event):
        self.sequencer_canvas.focus_set()
        if self.is_sequencer_chord_timeline_event(event):
            self.begin_sequencer_chord_drag(event)
            self.sequencer_selection_start = None
            return "break"
        cell = self.get_sequencer_cell_from_event(event)
        if cell is None:
            self.sequencer_selection_start = None
            return
        if self.sequencer_paste_armed:
            self.paste_sequencer_notes(cell)
            return "break"
        self.sequencer_selection_start = cell
        self.sequencer_selection_current = cell
        self.sequencer_selection_box = None
        return "break"

    def drag_sequencer_selection(self, event):
        if getattr(self, "sequencer_chord_drag", None) is not None:
            return self.drag_sequencer_chord(event)
        if self.is_sequencer_chord_timeline_event(event):
            return "break"
        if self.sequencer_selection_start is None:
            return
        cell = self.get_sequencer_cell_from_event(event)
        if cell is None:
            return
        self.sequencer_selection_current = cell
        start_step, start_pitch = self.sequencer_selection_start
        current_step, current_pitch = cell
        if (start_step, start_pitch) == (current_step, current_pitch):
            return
        first_step = min(start_step, current_step)
        last_step = max(start_step, current_step)
        highest_pitch = max(start_pitch, current_pitch)
        lowest_pitch = min(start_pitch, current_pitch)
        self.sequencer_selection_box = (first_step, highest_pitch, last_step, lowest_pitch)
        self.sequencer_selected_notes = {
            note for note in self.sequencer_notes
            if first_step <= note[0] <= last_step and lowest_pitch <= note[1] <= highest_pitch
        }
        self.redraw_sequencer_grid()

    def finish_sequencer_mouse_action(self, event):
        if getattr(self, "sequencer_chord_drag", None) is not None:
            return self.finish_sequencer_chord_drag(event)
        if self.is_sequencer_chord_timeline_event(event):
            self.sequencer_selection_start = None
            self.sequencer_selection_current = None
            return "break"
        if self.sequencer_selection_start is None:
            return
        start = self.sequencer_selection_start
        end = self.get_sequencer_cell_from_event(event)
        self.sequencer_selection_start = None
        self.sequencer_selection_current = None
        if end is None:
            return
        if start == end:
            step, pitch = start
            note = (step, pitch)
            if note in self.sequencer_notes:
                self.sequencer_notes.remove(note)
                self.sequencer_note_lengths.pop(note, None)
                self.sequencer_selected_notes.discard(note)
            else:
                self.sequencer_notes.add(note)
                self.sequencer_note_lengths[note] = self.get_sequencer_note_duration_steps(
                    self.sequencer_note_duration_var.get()
                )
            self.sequencer_selection_box = None
        self.redraw_sequencer_grid()

    def copy_sequencer_notes(self, *_):
        if not self.sequencer_selected_notes:
            self.sequencer_status.config(text="Seleziona note da copiare", foreground="orange")
            return "break"
        first_step = min(step for step, _ in self.sequencer_selected_notes)
        highest_pitch = max(pitch for _, pitch in self.sequencer_selected_notes)
        default_length = self.get_sequencer_note_duration_steps("1/16")
        self.sequencer_clipboard = tuple(
            (
                step - first_step,
                highest_pitch - pitch,
                self.sequencer_note_lengths.get((step, pitch), default_length),
            )
            for step, pitch in sorted(self.sequencer_selected_notes)
        )
        self.sequencer_status.config(
            text=f"{len(self.sequencer_clipboard)} note copiate", foreground="blue"
        )
        return "break"

    def arm_sequencer_paste(self, *_):
        if not self.sequencer_clipboard:
            self.sequencer_status.config(text="Nessuna nota copiata", foreground="orange")
            return "break"
        self.sequencer_paste_armed = True
        self.sequencer_status.config(text="Clicca la cella iniziale per incollare", foreground="blue")
        return "break"

    def paste_sequencer_notes(self, anchor):
        anchor_step, anchor_pitch = anchor
        pasted = set()
        pasted_lengths = {}
        total_steps = self.sequencer_bars * self.sequencer_steps_per_bar
        for step_offset, pitch_offset, length_steps in self.sequencer_clipboard:
            step = anchor_step + step_offset
            pitch = anchor_pitch - pitch_offset
            if (
                step < total_steps
                and self.sequencer_low_note <= pitch <= self.sequencer_high_note
            ):
                pasted.add((step, pitch))
                pasted_lengths[(step, pitch)] = length_steps
        self.sequencer_notes.update(pasted)
        self.sequencer_note_lengths.update(pasted_lengths)
        self.sequencer_selected_notes = pasted
        self.sequencer_paste_armed = False
        self.sequencer_selection_box = None
        self.sequencer_status.config(text=f"{len(pasted)} note incollate", foreground="green")
        self.redraw_sequencer_grid()

    @staticmethod
    def parse_sequencer_copy_paste_command(value, total_bars):
        match = re.fullmatch(
            r"\s*[cC](\d+)(?:t(\d+))?\s+[vV](\d+)(?:t(\d+))?\s*",
            value,
        )
        if match is None:
            raise ValueError(
                "Usa c<battuta> o c<inizio>t<fine> "
                "v<battuta> o v<inizio>t<fine>"
            )

        source_start, source_end, destination_start, destination_end = match.groups()
        source_start = int(source_start)
        source_end = int(source_end or source_start)
        destination_start = int(destination_start)
        destination_end = int(destination_end or destination_start)
        for start, end in (
            (source_start, source_end),
            (destination_start, destination_end),
        ):
            if not 1 <= start <= end <= total_bars:
                raise ValueError(
                    f"Gli intervalli devono essere compresi tra 1 e {total_bars}"
                )
        return (source_start, source_end), (destination_start, destination_end)

    def enter_sequencer_text_copy_paste(self):
        value = simpledialog.askstring(
            "Copia/incolla battute",
            "Inserisci la battuta o l'intervallo da copiare e la destinazione, "
            "per esempio c1 v2 o c1t4 v8t12. Le battute di destinazione vengono "
            "sostituite; se sono più lunghe, il contenuto sorgente si ripete. "
            "Vengono copiate anche le assegnazioni di scala.",
            parent=self.root,
            initialvalue="c1t4 v8t12",
        )
        if value is None:
            return

        try:
            source_range, destination_range = (
                self.parse_sequencer_copy_paste_command(
                    value, self.sequencer_bars
                )
            )
            self.copy_paste_sequencer_bars(source_range, destination_range)
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Copia/incolla non valido: {exc}",
                foreground="red",
            )

    def copy_paste_sequencer_bars(self, source_range, destination_range):
        source_start, source_end = source_range
        destination_start, destination_end = destination_range
        if not (
            1 <= source_start <= source_end <= self.sequencer_bars
            and 1 <= destination_start <= destination_end <= self.sequencer_bars
        ):
            raise ValueError("Intervallo di battute non valido")

        source_notes = []
        source_chords = []
        source_scales = []
        bar_scales = getattr(self, "sequencer_bar_scales", {})
        default_length = self.get_sequencer_note_duration_steps(
            self.sequencer_note_duration_var.get()
        )
        for bar in range(source_start - 1, source_end):
            bar_start_step = bar * self.sequencer_steps_per_bar
            bar_end_step = bar_start_step + self.sequencer_steps_per_bar
            source_notes.append(
                tuple(
                    (
                        step - bar_start_step,
                        pitch,
                        self.sequencer_note_lengths.get(
                            (step, pitch), default_length
                        ),
                    )
                    for step, pitch in sorted(self.sequencer_notes)
                    if bar_start_step <= step < bar_end_step
                )
            )
            source_chords.append(
                tuple(
                    (
                        self.sequencer_chord_slot_vars[slot][bar].get(),
                        self.sequencer_chord_duration_slot_vars[slot][bar].get(),
                        self.sequencer_chord_pause_slot_vars[slot][bar].get(),
                    )
                    for slot in range(SEQUENCER_MAX_CHORDS_PER_BAR)
                )
            )
            source_scales.append(bar_scales.get(bar + 1, 0))

        destination_start_step = (
            destination_start - 1
        ) * self.sequencer_steps_per_bar
        destination_end_step = destination_end * self.sequencer_steps_per_bar
        old_notes = {
            note
            for note in self.sequencer_notes
            if destination_start_step <= note[0] < destination_end_step
        }
        self.sequencer_notes.difference_update(old_notes)
        self.sequencer_selected_notes.difference_update(old_notes)
        for note in tuple(self.sequencer_note_lengths):
            if destination_start_step <= note[0] < destination_end_step:
                self.sequencer_note_lengths.pop(note, None)

        pasted_notes = set()
        destination_bar_count = destination_end - destination_start + 1
        for destination_offset, bar in enumerate(
            range(destination_start - 1, destination_end)
        ):
            source_offset = destination_offset % len(source_notes)
            bar_start_step = bar * self.sequencer_steps_per_bar
            for step_offset, pitch, length in source_notes[source_offset]:
                note = (bar_start_step + step_offset, pitch)
                self.sequencer_notes.add(note)
                self.sequencer_note_lengths[note] = length
                pasted_notes.add(note)
            for slot, (chord, duration, pause) in enumerate(
                source_chords[source_offset]
            ):
                self.sequencer_chord_slot_vars[slot][bar].set(chord)
                self.sequencer_chord_duration_slot_vars[slot][bar].set(duration)
                self.sequencer_chord_pause_slot_vars[slot][bar].set(pause)
            scale_id = source_scales[source_offset]
            if scale_id == 0:
                bar_scales.pop(bar + 1, None)
            else:
                bar_scales[bar + 1] = scale_id

        self.sequencer_bar_scales = bar_scales
        self.sequencer_selected_notes = pasted_notes
        self.sequencer_paste_armed = False
        self.sequencer_selection_box = None
        self.sequencer_selection_start = None
        self.sequencer_selection_current = None
        self.sequencer_page = (
            (destination_start - 1) // self.sequencer_bars_per_page
        )
        self.render_sequencer_progression_page()
        self.refresh_sequencer_chords()
        self.validate_sequencer_chord_timing()
        pattern_description = (
            "ripetuto ciclicamente"
            if destination_bar_count > len(source_notes)
            else "troncato"
            if destination_bar_count < len(source_notes)
            else "copiato"
        )
        self.sequencer_status.config(
            text=(
                f"Copiate {len(source_notes)} battute su "
                f"{destination_bar_count} ({pattern_description})"
            ),
            foreground="green",
        )

    def toggle_sequencer_note(self, event):
        cell = self.get_sequencer_cell_from_event(event)
        if cell is None:
            return
        step, pitch = cell
        note = (step, pitch)
        if note in self.sequencer_notes:
            self.sequencer_notes.remove(note)
            self.sequencer_note_lengths.pop(note, None)
        else:
            self.sequencer_notes.add(note)
            self.sequencer_note_lengths[note] = self.get_sequencer_note_duration_steps(
                self.sequencer_note_duration_var.get()
            )
        self.redraw_sequencer_grid()

    def clear_sequencer(self):
        self.sequencer_notes.clear()
        self.sequencer_note_lengths.clear()
        self.redraw_sequencer_grid()
        self.sequencer_status.config(text="Melodia svuotata", foreground="blue")

    def get_phase_alignment_metadata(self, root_note, bpm, beats_per_chord=4):
        """Calcola frequenza, Gate e Micro-shift per una battuta in 4/4."""
        if not 40 <= bpm <= 200:
            raise ValueError("Il BPM deve essere compreso tra 40 e 200")
        if not isinstance(root_note, int) or not 0 <= root_note <= 127:
            raise ValueError("La fondamentale deve essere una nota MIDI valida")
        if not isinstance(beats_per_chord, (int, float)) or beats_per_chord <= 0:
            raise ValueError("La durata dell'accordo deve essere positiva")

        frequency_hz = 440.0 * 2 ** ((root_note - 69) / 12)
        quarter_ms = 60000.0 / bpm
        cycles_per_quarter = math.floor(frequency_hz * quarter_ms / 1000.0)
        quarter_gate_ms = cycles_per_quarter / frequency_hz * 1000.0
        quarter_shift_ms = quarter_ms - quarter_gate_ms
        chord_ms = quarter_ms * beats_per_chord
        cycles = math.floor(cycles_per_quarter * beats_per_chord)
        gate_ms = cycles / frequency_hz * 1000.0

        return {
            "frequency_hz": frequency_hz,
            "cycles_per_quarter": cycles_per_quarter,
            "cycles": cycles,
            "quarter_ms": quarter_ms,
            "quarter_gate_ms": quarter_gate_ms,
            "quarter_shift_ms": quarter_shift_ms,
            "gate_ms": gate_ms,
            "shift_ms": chord_ms - gate_ms,
        }

    def get_note_phase_alignment_metadata(self, midi_note, bpm, duration_beats):
        if not 40 <= bpm <= 200:
            raise ValueError("Il BPM deve essere compreso tra 40 e 200")
        if not isinstance(midi_note, int) or not 0 <= midi_note <= 127:
            raise ValueError("La nota deve essere un valore MIDI valido")
        if not isinstance(duration_beats, (int, float)) or duration_beats <= 0:
            raise ValueError("La durata della nota deve essere positiva")

        frequency_hz = 440.0 * 2 ** ((midi_note - 69) / 12)
        quarter_ms = 60000.0 / bpm
        duration_ms = quarter_ms * duration_beats
        cycles = math.floor(frequency_hz * duration_ms / 1000.0)
        gate_ms = cycles / frequency_hz * 1000.0
        return {
            "frequency_hz": frequency_hz,
            "cycles": cycles,
            "duration_ms": duration_ms,
            "gate_ms": gate_ms,
            "shift_ms": duration_ms - gate_ms,
            "quarter_ms": quarter_ms,
        }

    def get_sequencer_note_duration_steps(self, note_value):
        duration_steps = getattr(
            self,
            "sequencer_note_duration_steps",
            {"1/1": 16, "1/2": 8, "1/4": 4, "1/8": 2, "1/16": 1, "1/32": 0.5},
        )
        try:
            return duration_steps[note_value]
        except KeyError as exc:
            raise ValueError("Seleziona una durata da 1/1 a 1/32") from exc

    def apply_sequencer_rubato(self):
        try:
            target = self.sequencer_rubato_target_var.get()
            if target not in SEQUENCER_RUBATO_TARGETS:
                raise ValueError("Seleziona una durata target valida")
            degrees = int(self.sequencer_rubato_degrees_var.get())
            if not 1 <= degrees <= 24:
                raise ValueError("Il numero di gradi deve essere compreso tra 1 e 24")
            scale = self.get_sequencer_scale()
            bpm = calculate_pitch_timing(midi_note=scale[0])["bpm"]
            if not 40 <= bpm <= 200:
                raise ValueError("Il BPM calcolato deve essere compreso tra 40 e 200")

            bpm_text = f"{bpm:.2f}".rstrip("0").rstrip(".")
            self.sequencer_rubato_target_ratio = float(Fraction(target))
            self.sequencer_rubato_degrees = degrees
            self.sequencer_bpm_var.set(bpm_text)
            self.redraw_sequencer_grid()
            self.sequencer_status.config(
                text=f"Timing applicato: BPM {bpm_text}; 1/1 → {target} in {degrees} gradi",
                foreground="green",
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_status.config(
                text=f"Timing rubato non applicato: {exc}",
                foreground="red",
            )

    def get_sequencer_rubato_factor(self, midi_note, scale):
        target_ratio = getattr(self, "sequencer_rubato_target_ratio", None)
        degrees = getattr(self, "sequencer_rubato_degrees", None)
        if target_ratio is None or degrees is None:
            return 1.0
        if not isinstance(midi_note, int) or len(scale) < 2:
            raise ValueError("Nota o scala non valida per il timing rubato")

        degrees_per_octave = len(scale) - 1
        octave = math.floor((midi_note - scale[0]) / 12)
        pitch_in_octave = midi_note - octave * 12
        scale_index = min(
            range(degrees_per_octave),
            key=lambda index: abs(scale[index] - pitch_in_octave),
        )
        degree_position = max(0, octave * degrees_per_octave + scale_index)
        base_duration_ms = calculate_pitch_timing(
            midi_note=scale[0]
        )["suddivisioni_ms"]["1/4"]
        progressive_durations = compute_progressive_durations_ms(
            degrees,
            base_duration_ms=base_duration_ms,
            target_ratio=target_ratio,
        )
        return (
            progressive_durations[min(degree_position, degrees - 1)]
            / base_duration_ms
        )

    def build_sequencer_midi(
        self,
        key,
        scale_name,
        bpm,
        chord_degrees,
        melody_notes,
        armonia="terze",
        voices=3,
        note_value="1/16",
        loop_bar=None,
        melody_note_lengths=None,
        time_signature=(4, 4),
        chord_durations=None,
        chord_pauses=None,
        chord_slots=None,
        open_voicing=False,
        loop_bars=1,
        bar_scales=None,
        midi_output_config=None,
    ):
        if midi_output_config is None:
            midi_output_config = DEFAULT_MIDI_OUTPUTS
        validate_midi_output_config(midi_output_config)
        if not 40 <= bpm <= 200:
            raise ValueError("Il BPM deve essere compreso tra 40 e 200")
        if key not in self.note_names or (
            scale_name != "personale" and scale_name not in self.scale_map
        ):
            raise ValueError("Tonalità o scala non valida")
        if armonia not in ("terze", "quarte", "quinte"):
            raise ValueError("L'armonia deve essere per terze, quarte o quinte")
        if not isinstance(voices, int) or not 3 <= voices <= 5:
            raise ValueError("Il numero di voci deve essere compreso tra 3 e 5")
        try:
            numerator, denominator, steps_per_bar = self.parse_sequencer_time_signature(
                f"{time_signature[0]}/{time_signature[1]}"
            )
        except (TypeError, IndexError, ValueError) as exc:
            raise ValueError("Metro non valido") from exc
        if steps_per_bar != self.sequencer_steps_per_bar:
            raise ValueError("Aggiorna la griglia prima di generare il MIDI con questo metro")
        note_duration_steps = self.get_sequencer_note_duration_steps(note_value)
        melody_note_lengths = melody_note_lengths or {}
        if loop_bar is not None:
            if not isinstance(loop_bar, int) or not 1 <= loop_bar <= self.sequencer_bars:
                raise ValueError("La battuta iniziale del loop deve essere compresa nella sequenza")
            if (
                not isinstance(loop_bars, int)
                or not 1 <= loop_bars <= SEQUENCER_MAX_LOOP_BARS
            ):
                raise ValueError(
                    f"Il loop deve comprendere da 1 a {SEQUENCER_MAX_LOOP_BARS} battute"
                )
            if loop_bar + loop_bars - 1 > self.sequencer_bars:
                raise ValueError("Il loop non può superare l'ultima battuta della sequenza")
        elif loop_bars != 1:
            raise ValueError("Specificare la battuta iniziale del loop")
        melody_notes = tuple(melody_notes)
        scale = [
            self.C + self.note_names.index(key) + interval
            for interval in self.get_sequencer_scale_intervals(scale_name)
        ]
        if bar_scales is None:
            scales_by_bar = [scale] * self.sequencer_bars
        elif (
            not isinstance(bar_scales, (list, tuple))
            or len(bar_scales) != self.sequencer_bars
            or any(not isinstance(item, (list, tuple)) or len(item) < 2 for item in bar_scales)
        ):
            raise ValueError("Specificare una scala valida per ogni battuta")
        else:
            scales_by_bar = [list(item) for item in bar_scales]
        scale_sizes = [len(item) - 1 for item in scales_by_bar]
        if len(chord_degrees) != self.sequencer_bars:
            raise ValueError(f"Seleziona un accordo per ciascuna delle {self.sequencer_bars} battute")
        if any(
            not isinstance(degree, int)
            or not 0 <= degree < scale_sizes[bar]
            for bar, degree in enumerate(chord_degrees)
        ):
            raise ValueError("Progressione: grado di accordo non valido")

        total_steps = self.sequencer_bars * self.sequencer_steps_per_bar
        for step, pitch in melody_notes:
            if (
                not isinstance(step, (int, float))
                or isinstance(step, bool)
                or not math.isfinite(step)
                or not 0 <= step < total_steps
            ):
                raise ValueError("La melodia contiene un passo fuori dalla sequenza")
            if not isinstance(pitch, int) or not 0 <= pitch <= 127:
                raise ValueError("Le note MIDI devono essere comprese tra 0 e 127")

        midi = MidiFile(type=1, ticks_per_beat=self.TPB)
        tempo_track = MidiTrack()
        tempo_track.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm), time=0))
        tempo_track.append(
            MetaMessage("time_signature", numerator=numerator, denominator=denominator, time=0)
        )
        beats_per_bar = numerator * 4 / denominator
        ticks_per_bar = round(self.TPB * beats_per_bar)
        chord_timings = []
        if chord_slots is None:
            if chord_durations is None:
                chord_duration_steps = [steps_per_bar] * self.sequencer_bars
            else:
                if (
                    not isinstance(chord_durations, (list, tuple))
                    or len(chord_durations) != self.sequencer_bars
                ):
                    raise ValueError("Specificare la durata dell'accordo per ogni battuta")
                try:
                    chord_duration_steps = [
                        self.parse_sequencer_chord_steps(
                            value, bar_steps=steps_per_bar
                        )
                        for value in chord_durations
                    ]
                except ValueError as exc:
                    raise ValueError(
                        "Durata accordo non valida: usa incrementi di 1/16"
                    ) from exc
            if chord_pauses is None:
                chord_pause_steps = [0] * self.sequencer_bars
            else:
                if (
                    not isinstance(chord_pauses, (list, tuple))
                    or len(chord_pauses) != self.sequencer_bars
                ):
                    raise ValueError("Specificare la pausa per ogni battuta")
                try:
                    chord_pause_steps = [
                        self.parse_sequencer_chord_steps(
                            value,
                            allow_none=True,
                            bar_steps=steps_per_bar,
                        )
                        for value in chord_pauses
                    ]
                except ValueError as exc:
                    raise ValueError(
                        "Pausa non valida: usa Nessuna o incrementi di 1/16"
                    ) from exc
            for bar, (degree, duration_steps, pause_steps) in enumerate(
                zip(chord_degrees, chord_duration_steps, chord_pause_steps),
                start=1,
            ):
                if duration_steps + pause_steps > steps_per_bar:
                    raise ValueError(
                        f"Battuta {bar}: pausa e accordo superano la durata "
                        f"della battuta ({numerator}/{denominator})"
                    )
                chord_timings.append([(
                    degree,
                    duration_steps / 4.0,
                    pause_steps / 4.0,
                    0,
                    0,
                )])
        else:
            if (
                not isinstance(chord_slots, (list, tuple))
                or len(chord_slots) != self.sequencer_bars
            ):
                raise ValueError("Specificare gli accordi per ogni battuta")
            for bar, bar_slots in enumerate(chord_slots, start=1):
                if (
                    not isinstance(bar_slots, (list, tuple))
                    or len(bar_slots) > SEQUENCER_MAX_CHORDS_PER_BAR
                ):
                    raise ValueError(
                        f"Battuta {bar}: sono consentiti al massimo "
                        f"{SEQUENCER_MAX_CHORDS_PER_BAR} accordi"
                    )
                bar_timings = []
                elapsed_steps = 0
                for slot, chord_slot in enumerate(bar_slots):
                    if chord_slot is None:
                        continue
                    if not isinstance(chord_slot, (list, tuple)) or len(chord_slot) not in (3, 4):
                        raise ValueError(
                            f"Battuta {bar}, accordo {slot + 1}: dati non validi"
                        )
                    degree, duration, pause = chord_slot[:3]
                    alteration = chord_slot[3] if len(chord_slot) == 4 else 0
                    if (
                        not isinstance(degree, int)
                        or not 0 <= degree < scale_sizes[bar - 1]
                    ):
                        raise ValueError(
                            f"Battuta {bar}, accordo {slot + 1}: grado non valido"
                        )
                    if not isinstance(alteration, int) or alteration not in (-1, 0, 1):
                        raise ValueError(
                            f"Battuta {bar}, accordo {slot + 1}: alterazione non valida"
                        )
                    try:
                        duration_steps = self.parse_sequencer_chord_steps(
                            duration, bar_steps=steps_per_bar
                        )
                        pause_steps = self.parse_sequencer_chord_steps(
                            pause,
                            allow_none=True,
                            bar_steps=steps_per_bar,
                        )
                    except ValueError as exc:
                        raise ValueError(
                            f"Battuta {bar}, accordo {slot + 1}: durata o pausa "
                            "non valida; usa incrementi di 1/16"
                        ) from exc
                    elapsed_steps += pause_steps + duration_steps
                    if elapsed_steps > steps_per_bar:
                        raise ValueError(
                            f"Battuta {bar}, accordo {slot + 1}: pause e durate "
                            f"superano la battuta ({numerator}/{denominator})"
                        )
                    bar_timings.append((
                        degree,
                        duration_steps / 4.0,
                        pause_steps / 4.0,
                        slot,
                        alteration,
                    ))
                chord_timings.append(bar_timings)
        loop_offset = (loop_bar - 1) * ticks_per_bar if loop_bar is not None else 0
        if loop_bar is not None:
            tempo_track.append(
                MetaMessage("end_of_track", time=loop_bars * ticks_per_bar)
            )
        midi.tracks.append(tempo_track)

        ticks_per_step = self.TPB // 4
        total_ticks = self.sequencer_bars * ticks_per_bar
        loop_end_bar = loop_bar + loop_bars if loop_bar is not None else None
        loop_end_ticks = loop_offset + loop_bars * ticks_per_bar
        chord_metadata = []
        melody_metadata = []
        for track_name in ("Accordi", "Melodia"):
            track = MidiTrack()
            midi.tracks.append(track)
            track.append(MetaMessage("track_name", name=track_name, time=0))
            if track_name == "Accordi":
                chord_output = midi_output_config["Accordi"]
                track.append(
                    Message(
                        "program_change",
                        channel=chord_output.channel,
                        program=chord_output.program,
                        time=0,
                    )
                )
            else:
                for role in MELODY_OUTPUT_ROLES:
                    output = midi_output_config[role]
                    track.append(
                        Message(
                            "program_change",
                            channel=output.channel,
                            program=output.program,
                            time=0,
                        )
                    )
            events = []

            if track_name == "Accordi":
                for bar, bar_timings in enumerate(chord_timings):
                    if loop_bar is not None and not loop_bar <= bar + 1 < loop_end_bar:
                        continue
                    bar_scale = scales_by_bar[bar]
                    bar_start = bar * ticks_per_bar
                    cursor_ticks = 0
                    for (
                        degree,
                        duration_beats,
                        pause_beats,
                        slot,
                        alteration,
                    ) in bar_timings:
                        root_note = bar_scale[degree] + alteration
                        chord_notes = transpose_chord_notes(
                            self.build_chord_notes(
                                bar_scale[degree],
                                armonia,
                                voices,
                                bar_scale,
                                open_voicing=open_voicing,
                            ),
                            alteration,
                        )
                        closed_chord_notes = (
                            transpose_chord_notes(
                                self.build_chord_notes(
                                    bar_scale[degree], armonia, voices, bar_scale
                                ),
                                alteration,
                            )
                            if open_voicing
                            else chord_notes
                        )
                        timing = self.get_phase_alignment_metadata(
                            root_note, bpm, beats_per_chord=duration_beats
                        )
                        gate_ticks = round(
                            timing["gate_ms"]
                            / timing["quarter_ms"]
                            * self.TPB
                        )
                        duration_ticks = round(duration_beats * self.TPB)
                        pause_ticks = round(pause_beats * self.TPB)
                        gate_ticks = min(duration_ticks, max(1, gate_ticks))
                        nominal_start = cursor_ticks + pause_ticks
                        pitch_metadata = []
                        for pitch, closed_pitch in zip(
                            chord_notes, closed_chord_notes
                        ):
                            transposed = pitch != closed_pitch
                            pitch_duration_ticks = (
                                max(1, duration_ticks // 2)
                                if transposed
                                else duration_ticks
                            )
                            pitch_duration_ticks = max(
                                1,
                                round(
                                    pitch_duration_ticks
                                    * self.get_sequencer_rubato_factor(
                                        pitch, bar_scale
                                    )
                                ),
                            )
                            actual_duration_beats = (
                                pitch_duration_ticks / self.TPB
                            )
                            pitch_timing = self.get_note_phase_alignment_metadata(
                                pitch, bpm, actual_duration_beats
                            )
                            pitch_gate_ticks = round(
                                pitch_timing["gate_ms"]
                                / pitch_timing["quarter_ms"]
                                * self.TPB
                            )
                            pitch_gate_ticks = min(
                                pitch_duration_ticks,
                                max(1, pitch_gate_ticks),
                            )
                            pitch_metadata.append({
                                "pitch": pitch,
                                "source_pitch": closed_pitch,
                                "open_voicing": bool(open_voicing),
                                "transposed": transposed,
                                "frequency_hz": pitch_timing["frequency_hz"],
                                "cycles": pitch_timing["cycles"],
                                "duration_beats": actual_duration_beats,
                                "duration_ticks": pitch_duration_ticks,
                                "gate_ms": pitch_timing["gate_ms"],
                                "gate_ticks": pitch_gate_ticks,
                                "shift_ms": pitch_timing["shift_ms"],
                                "shift_ticks": (
                                    pitch_duration_ticks - pitch_gate_ticks
                                ),
                            })
                        root_pitch_metadata = next(
                            item
                            for item in pitch_metadata
                            if item["pitch"] == root_note
                        )
                        chord_start_shift_ticks = min(
                            item["shift_ticks"] for item in pitch_metadata
                        )
                        chord_start_shift_ms = (
                            chord_start_shift_ticks
                            * timing["quarter_ms"]
                            / self.TPB
                        )
                        start = (
                            bar_start
                            + nominal_start
                            + chord_start_shift_ticks
                            - loop_offset
                        )
                        root_name = (
                            self.get_diatonic_pitch_name(
                                root_note % 12, scale[0] % 12, degree
                            )
                            if alteration
                            else None
                        )
                        chord_name = self.get_chord_label(
                            chord_notes,
                            root=root_note,
                            root_name=root_name,
                            open_voicing=open_voicing,
                        )
                        degree_names = (
                            "I",
                            "II",
                            "III",
                            "IV",
                            "V",
                            "VI",
                            "VII",
                        )
                        degree_name = (
                            degree_names[degree]
                            if degree < len(degree_names)
                            else f"Grado {degree + 1}"
                        )
                        degree_accidental = (
                            "#" if alteration > 0 else
                            "b" if alteration < 0 else
                            ""
                        )
                        chord_text = (
                            f"{degree_name}{degree_accidental} Grado - {chord_name}"
                        )
                        if armonia != "terze":
                            harmony_names = {"quarte": "Quarte", "quinte": "Quinte"}
                            chord_text += f" ({harmony_names[armonia]})"
                        chord_metadata.append({
                            "bar": bar + 1,
                            "slot": slot + 1,
                            "degree": degree + 1,
                            "alteration": alteration,
                            "time_signature": f"{numerator}/{denominator}",
                            "name": chord_name,
                            "text": chord_text,
                            "root_note": root_note,
                            "frequency_hz": root_pitch_metadata["frequency_hz"],
                            "cycles_per_quarter": timing["cycles_per_quarter"],
                            "cycles": root_pitch_metadata["cycles"],
                            "gate_ms": root_pitch_metadata["gate_ms"],
                            "shift_ms": root_pitch_metadata["shift_ms"],
                            "chord_start_shift_ms": chord_start_shift_ms,
                            "chord_start_shift_ticks": chord_start_shift_ticks,
                            "duration_beats": duration_beats,
                            "pause_beats": pause_beats,
                            "duration_ticks": duration_ticks,
                            "pause_ticks": pause_ticks,
                            "micro_shift_ticks": root_pitch_metadata["shift_ticks"],
                            "gate_ticks": root_pitch_metadata["gate_ticks"],
                            "shift_ticks": root_pitch_metadata["shift_ticks"],
                            "start_offset_ticks": (
                                nominal_start + chord_start_shift_ticks
                            ),
                            "pitch_metadata": pitch_metadata,
                        })
                        events.append((start, 1, MetaMessage("text", text=chord_text)))
                        for pitch_details in pitch_metadata:
                            pitch = pitch_details["pitch"]
                            _, output = resolve_midi_output(
                                pitch, midi_output_config, role="Accordi"
                            )
                            events.append((
                                start,
                                1,
                                Message(
                                    "note_on",
                                    channel=output.channel,
                                    note=pitch,
                                    velocity=58,
                                ),
                            ))
                            events.append((
                                start + pitch_details["gate_ticks"],
                                0,
                                Message(
                                    "note_off",
                                    channel=output.channel,
                                    note=pitch,
                                    velocity=0,
                                ),
                            ))
                        cursor_ticks = nominal_start + duration_ticks
            else:
                for step, pitch in melody_notes:
                    _, output = resolve_midi_output(
                        pitch, midi_output_config
                    )
                    bar = int(step // self.sequencer_steps_per_bar)
                    if loop_bar is not None and not loop_bar <= bar + 1 < loop_end_bar:
                        continue
                    nominal_start = round(step * ticks_per_step)
                    duration_steps = melody_note_lengths.get(
                        (step, pitch), note_duration_steps
                    )
                    duration_steps *= self.get_sequencer_rubato_factor(
                        pitch, scales_by_bar[bar]
                    )
                    nominal_end = min(
                        round((step + duration_steps) * ticks_per_step),
                        total_ticks,
                    )
                    if loop_bar is not None:
                        nominal_end = min(nominal_end, loop_end_ticks)
                    actual_duration_beats = (nominal_end - nominal_start) / self.TPB
                    timing = self.get_note_phase_alignment_metadata(
                        pitch, bpm, actual_duration_beats
                    )
                    duration_ticks = nominal_end - nominal_start
                    gate_ticks = round(timing["gate_ms"] / timing["quarter_ms"] * self.TPB)
                    gate_ticks = min(duration_ticks, max(1, gate_ticks))
                    shift_ticks = duration_ticks - gate_ticks
                    start = nominal_start + shift_ticks - loop_offset
                    end = nominal_end - loop_offset
                    events.append((
                        start,
                        1,
                        Message(
                            "note_on",
                            channel=output.channel,
                            note=pitch,
                            velocity=96,
                        ),
                    ))
                    events.append((
                        end,
                        0,
                        Message(
                            "note_off",
                            channel=output.channel,
                            note=pitch,
                            velocity=0,
                        ),
                    ))
                    melody_metadata.append({
                        "bar": bar + 1,
                        "step": step,
                        "note": pitch,
                        "frequency_hz": timing["frequency_hz"],
                        "cycles": timing["cycles"],
                        "duration_steps": (nominal_end - nominal_start) / ticks_per_step,
                        "gate_ms": timing["gate_ms"],
                        "shift_ms": timing["shift_ms"],
                        "gate_ticks": gate_ticks,
                        "shift_ticks": shift_ticks,
                    })

            previous_tick = 0
            for tick, _, message in sorted(
                events,
                key=lambda event: (event[0], event[1], getattr(event[2], "note", -1)),
            ):
                message.time = tick - previous_tick
                track.append(message)
                previous_tick = tick
            track_duration = (
                loop_bars * ticks_per_bar if loop_bar is not None else total_ticks
            )
            track.append(
                MetaMessage("end_of_track", time=track_duration - previous_tick)
            )

        self.sequencer_channel_metadata = {
            "Accordi": chord_metadata,
            "Melodia": melody_metadata,
        }
        return midi

    def toggle_sequencer_playback(self, event):
        # Let inputs and controls keep their normal Space key behavior.
        if event.widget.winfo_class() in {
            "Entry", "TEntry", "Text", "Spinbox", "TSpinbox", "TCombobox",
            "Button", "TButton", "Radiobutton", "TRadiobutton", "Checkbutton", "TCheckbutton",
        }:
            return None

        if self.audio_available and pygame.mixer.music.get_busy():
            self.ferma_riproduzione()
            self.sequencer_status.config(text="Riproduzione fermata")
        else:
            self.play_sequencer()
        return "break"

    def play_sequencer(self):
        try:
            midi = self.build_sequencer_midi(
                self.sequencer_key_var.get(),
                self.sequencer_scale_var.get(),
                float(self.sequencer_bpm_var.get()),
                self.get_sequencer_chord_degrees(),
                self.sequencer_notes,
                self.sequencer_harmony_var.get(),
                int(self.sequencer_voices_var.get()),
                self.sequencer_note_duration_var.get(),
                melody_note_lengths=self.sequencer_note_lengths,
                time_signature=self.parse_sequencer_time_signature(
                    self.sequencer_time_signature_var.get()
                )[:2],
                chord_durations=self.get_sequencer_chord_timing()[0],
                chord_pauses=self.get_sequencer_chord_timing()[1],
                chord_slots=self.get_sequencer_chord_slots(),
                open_voicing=self.get_sequencer_open_voicing(),
                bar_scales=[
                    self.get_sequencer_scale(bar)
                    for bar in range(self.sequencer_bars)
                ],
                midi_output_config=self.get_sequencer_midi_output_config(),
            )
            filename = os.path.join(self._temp_directory.name, "sequencer.mid")
            midi.save(filename)
            if self.ascolta_midi(filename):
                self.sequencer_status.config(text="Sequenza in riproduzione", foreground="green")
            else:
                self.sequencer_status.config(text="MIDI pronto; riproduzione non disponibile", foreground="orange")
        except (ValueError, OSError) as exc:
            messagebox.showerror("Errore Sequencer", str(exc))
            self.sequencer_status.config(text="Errore nella sequenza", foreground="red")

    def loop_sequencer_bar(self):
        try:
            bar = int(self.sequencer_loop_bar_var.get())
            loop_bars = int(self.sequencer_loop_bars_var.get())
            if not 1 <= bar <= self.sequencer_bars:
                raise ValueError(f"La battuta deve essere compresa tra 1 e {self.sequencer_bars}")
            if not 1 <= loop_bars <= SEQUENCER_MAX_LOOP_BARS:
                raise ValueError(
                    f"Il loop deve comprendere da 1 a {SEQUENCER_MAX_LOOP_BARS} battute"
                )
            if bar + loop_bars - 1 > self.sequencer_bars:
                raise ValueError("Il loop non può superare l'ultima battuta della sequenza")
            self.sequencer_page = (bar - 1) // self.sequencer_bars_per_page
            self.sequencer_selected_notes.clear()
            self.sequencer_selection_box = None
            self.render_sequencer_progression_page()
            self.refresh_sequencer_chords()
            midi = self.build_sequencer_midi(
                self.sequencer_key_var.get(),
                self.sequencer_scale_var.get(),
                float(self.sequencer_bpm_var.get()),
                self.get_sequencer_chord_degrees(),
                self.sequencer_notes,
                self.sequencer_harmony_var.get(),
                int(self.sequencer_voices_var.get()),
                self.sequencer_note_duration_var.get(),
                loop_bar=bar,
                loop_bars=loop_bars,
                melody_note_lengths=self.sequencer_note_lengths,
                time_signature=self.parse_sequencer_time_signature(
                    self.sequencer_time_signature_var.get()
                )[:2],
                chord_durations=self.get_sequencer_chord_timing()[0],
                chord_pauses=self.get_sequencer_chord_timing()[1],
                chord_slots=self.get_sequencer_chord_slots(),
                open_voicing=self.get_sequencer_open_voicing(),
                bar_scales=[
                    self.get_sequencer_scale(bar)
                    for bar in range(self.sequencer_bars)
                ],
                midi_output_config=self.get_sequencer_midi_output_config(),
            )
            filename = os.path.join(self._temp_directory.name, "sequencer-loop.mid")
            midi.save(filename)
            if self.ascolta_midi(filename, loops=-1):
                last_bar = bar + loop_bars - 1
                self.sequencer_status.config(
                    text=(
                        f"Loop continuo sulla battuta {bar}"
                        if loop_bars == 1
                        else f"Loop continuo sulle battute {bar}–{last_bar}"
                    ),
                    foreground="green",
                )
            else:
                self.sequencer_status.config(
                    text="Loop non avviato: riproduzione audio non disponibile",
                    foreground="orange",
                )
        except (ValueError, OSError) as exc:
            messagebox.showerror("Errore Loop", str(exc))
            self.sequencer_status.config(text="Impossibile avviare il loop", foreground="red")

    def save_sequencer(self):
        try:
            midi = self.build_sequencer_midi(
                self.sequencer_key_var.get(),
                self.sequencer_scale_var.get(),
                float(self.sequencer_bpm_var.get()),
                self.get_sequencer_chord_degrees(),
                self.sequencer_notes,
                self.sequencer_harmony_var.get(),
                int(self.sequencer_voices_var.get()),
                self.sequencer_note_duration_var.get(),
                melody_note_lengths=self.sequencer_note_lengths,
                time_signature=self.parse_sequencer_time_signature(
                    self.sequencer_time_signature_var.get()
                )[:2],
                chord_durations=self.get_sequencer_chord_timing()[0],
                chord_pauses=self.get_sequencer_chord_timing()[1],
                chord_slots=self.get_sequencer_chord_slots(),
                open_voicing=self.get_sequencer_open_voicing(),
                bar_scales=[
                    self.get_sequencer_scale(bar)
                    for bar in range(self.sequencer_bars)
                ],
                midi_output_config=self.get_sequencer_midi_output_config(),
            )
            save_path = filedialog.asksaveasfilename(
                defaultextension=".mid",
                filetypes=[("MIDI", "*.mid"), ("Tutti i file", "*.*")],
                initialfile="composizione.mid",
            )
            if not save_path:
                return
            midi.save(save_path)
            self.sequencer_status.config(text=f"Salvato: {os.path.basename(save_path)}", foreground="green")
            messagebox.showinfo("Esportazione MIDI", f"File salvato:\n{save_path}")
        except (ValueError, OSError) as exc:
            messagebox.showerror("Errore Sequencer", str(exc))
            self.sequencer_status.config(text="Errore nell'esportazione", foreground="red")

    # ===== METODI =====
    def parse_note_input(self, text_input):
        try:
            note_input = text_input.strip().split()
            if not note_input:
                raise ValueError("Inserisci almeno una nota")
            degree_intervals = [0, 2, 4, 5, 7, 9, 11]
            intervalli = []
            for nota in note_input:
                match = re.fullmatch(r"([1-8])([#b]*)", nota)
                if match is None:
                    raise ValueError(f"Nota {nota}: usa un grado da 1 a 8 e alterazioni # o b")

                degree = int(match.group(1))
                semitono = 12 if degree == 8 else degree_intervals[degree - 1]
                for accidental in match.group(2):
                    semitono += 1 if accidental == "#" else -1
                if not 0 <= semitono <= 12:
                    raise ValueError(f"Nota {nota}: fuori dall'ottava della scala")
                intervalli.append(semitono)

            if intervalli[0] != 0:
                raise ValueError("La scala deve iniziare dalla tonica (1)")
            if any(current <= previous for previous, current in zip(intervalli, intervalli[1:])):
                raise ValueError("Le note devono essere in ordine crescente e senza duplicati")
            return intervalli
        except ValueError as e:
            messagebox.showerror("Errore Input", f"Errore nel parsing: {str(e)}")
            return None
    
    def get_scale_da_note(self, tono, intervalli):
        """Crea la scala dal tono base e dagli intervalli"""
        try:
            tono_idx = self.note_names.index(tono)
            base = self.C + tono_idx  # C4 (60) + offset tono
            scala = [base + i for i in intervalli]
            return scala
        except Exception as e:
            messagebox.showerror("Errore Scala", f"Errore nella generazione scala: {str(e)}")
            return None

    def get_note_name(self, midi_note, pitch_names=None):
        pitch_class = midi_note % 12
        note_name = (
            pitch_names.get(pitch_class, self.note_names[pitch_class])
            if pitch_names
            else self.note_names[pitch_class]
        )
        octave = midi_note // 12 - 1
        return f"{note_name}{octave}"

    def get_pitch_name(self, pitch_class):
        names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
        return names[pitch_class % 12]

    def get_diatonic_pitch_name(self, pitch_class, tonic_pitch_class, degree_index):
        letters = ("C", "D", "E", "F", "G", "A", "B")
        natural_pitch_classes = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
        tonic_letter = self.get_pitch_name(tonic_pitch_class)[0]
        letter = letters[(letters.index(tonic_letter) + degree_index) % len(letters)]
        alteration = (pitch_class - natural_pitch_classes[letter] + 6) % 12 - 6
        accidental = "#" * alteration if alteration > 0 else "b" * -alteration
        return f"{letter}{accidental}"

    def semitone_to_degree(self, semitone):
        mapping = {
            0: '1',
            1: '1#',
            2: '2',
            3: '3b',
            4: '3',
            5: '4',
            6: '5b',
            7: '5',
            8: '5#',
            9: '6',
            10: '7b',
            11: '7',
            12: '8',
        }
        return mapping.get(semitone, str(semitone))

    def intervals_to_formula(self, intervals):
        return ' '.join(self.semitone_to_degree(i) for i in intervals)

    def get_chord_formula(self, chord_notes):
        pitch_classes = sorted({n % 12 for n in chord_notes})
        if not pitch_classes:
            return ""
        root = min(chord_notes) % 12
        intervals = tuple(sorted({(pc - root) % 12 for pc in pitch_classes}))
        return self.intervals_to_formula(intervals)

    def get_chord_label(
        self, chord_notes, root=None, root_name=None, open_voicing=False
    ):
        if not chord_notes:
            return ""

        pitch_classes = sorted({n % 12 for n in chord_notes})
        if not pitch_classes:
            return ""

        chord_templates = {
            (0, 4, 7): "{}",
            (0, 3, 7): "{}m",
            (0, 3, 6): "{}dim",
            (0, 4, 8): "{}aug",
            (0, 2, 7): "{}sus2",
            (0, 5, 7): "{}sus4",
            (0, 5, 10): "{}7sus4(no5)",
            (0, 5, 7, 10): "{}7sus4",
            (0, 4, 7, 10): "{}7",
            (0, 3, 7, 10): "{}m7",
            (0, 4, 7, 11): "{}maj7",
            (0, 3, 7, 11): "{}m(maj7)",
            (0, 4, 7, 9): "{}6",
            (0, 3, 7, 9): "{}m6",
            (0, 2, 4, 7, 9): "{}6/9",
            (0, 2, 3, 7, 9): "{}m6/9",
            (0, 2, 4, 7): "{}add9",
            (0, 2, 3, 7): "{}m(add9)",
            (0, 2, 4, 7, 10): "{}9",
            (0, 2, 4, 7, 11): "{}maj9",
            (0, 2, 3, 7, 10): "{}m9",
            (0, 2, 3, 7, 11): "{}m(maj9)",
            (0, 2, 4, 5, 7, 10): "{}11",
            (0, 2, 4, 5, 7, 11): "{}maj11",
            (0, 2, 3, 5, 7, 10): "{}m11",
            (0, 2, 3, 5, 7, 11): "{}m(maj11)",
            (0, 2, 4, 7, 9, 10): "{}13",
            (0, 2, 4, 7, 9, 11): "{}maj13",
            (0, 2, 3, 7, 9, 10): "{}m13",
            (0, 1, 4, 7, 10): "{}7b9",
            (0, 3, 4, 7, 10): "{}7#9",
            (0, 4, 7, 8, 10): "{}7#5",
            (0, 4, 6, 7, 10): "{}7b5",
            (0, 4, 6, 10): "{}7b5",
            (0, 3, 6, 10): "{}m7b5",
            (0, 3, 6, 9): "{}dim7",
        }

        if root is not None:
            root_pc = root % 12
            intervals = tuple(sorted((pc - root_pc) % 12 for pc in pitch_classes))
            display_root = root_name or self.get_pitch_name(root_pc)
            template = chord_templates.get(intervals)
            if template:
                return template.format(display_root)
            return self.get_standard_chord_fallback(
                display_root, intervals, open_voicing=open_voicing
            )

        def candidate_label(root):
            intervals = tuple(sorted((pc - root) % 12 for pc in pitch_classes))
            if not intervals or intervals[0] != 0:
                return None
            return chord_templates.get(intervals)

        for root in pitch_classes:
            template = candidate_label(root)
            if template:
                return template.format(self.get_pitch_name(root))

        root = min(chord_notes) % 12
        root_name = self.get_pitch_name(root)
        intervals = tuple(sorted({(pc - root) % 12 for pc in pitch_classes}))
        return self.get_standard_chord_fallback(
            root_name, intervals, open_voicing=open_voicing
        )

    @staticmethod
    def get_standard_chord_fallback(root_name, intervals, open_voicing=False):
        interval_names = {
            1: "b9",
            2: "9",
            5: "11",
            6: "#11",
            8: "b13",
            9: "6",
        }
        if (
            open_voicing
            and 9 in intervals
            and 3 not in intervals
            and 4 not in intervals
        ):
            interval_names[9] = "13"
        # A pitch-class 9 is a sixth by default. Call it a thirteenth only
        # when the voicing also contains a seventh and the ninth extension.
        has_extended_thirteenth = (
            9 in intervals
            and 2 in intervals
            and (10 in intervals or 11 in intervals)
        )
        if has_extended_thirteenth:
            interval_names[9] = "13"
        has_minor_third = 3 in intervals
        has_major_third = 4 in intervals
        has_fifth = 7 in intervals
        has_flat_seventh = 10 in intervals
        has_major_seventh = 11 in intervals

        if has_major_third and has_minor_third and has_flat_seventh:
            quality = "7#9" if has_fifth else "7#9(no5)"
        elif has_minor_third and 6 in intervals and not has_fifth:
            quality = "dim"
        elif has_minor_third and has_fifth and has_flat_seventh:
            quality = "m7"
        elif has_minor_third and has_fifth and has_major_seventh:
            quality = "m(maj7)"
        elif has_minor_third and has_fifth:
            quality = "m"
        elif has_major_third and has_fifth and has_flat_seventh:
            quality = "7"
        elif has_major_third and has_fifth and has_major_seventh:
            quality = "maj7"
        elif has_major_third and has_fifth:
            quality = ""
        elif not has_minor_third and not has_major_third and 5 in intervals:
            quality = "7sus4" if has_flat_seventh else "maj7sus4" if has_major_seventh else "sus4"
            if not has_fifth:
                quality += "(no5)"
        elif not has_minor_third and not has_major_third and 2 in intervals:
            quality = "7sus2" if has_flat_seventh else "maj7sus2" if has_major_seventh else "sus2"
            if not has_fifth:
                quality += "(no5)"
        elif has_major_third and has_flat_seventh:
            quality = "7(no5)" if not has_fifth else "7"
        elif has_major_third and has_major_seventh:
            quality = "maj7(no5)" if not has_fifth else "maj7"
        elif has_minor_third and has_flat_seventh:
            quality = "m7(no5)" if not has_fifth else "m7"
        elif has_minor_third and has_major_seventh:
            quality = "m(maj7)(no5)" if not has_fifth else "m(maj7)"
        else:
            quality = "no3" if not has_fifth else "5(no3)"

        modifiers = []
        if quality.endswith("(no5)"):
            quality = quality[:-5]
            modifiers.append("no5")

        represented = {0, 3, 4, 7, 10, 11}
        if quality.startswith("7#9"):
            represented.update({2, 3})
        if quality.endswith("sus4"):
            represented.add(5)
        if quality.endswith("sus2"):
            represented.add(2)
        modifiers.extend(
            f"add{interval_names[interval]}"
            for interval in intervals
            if interval not in represented and interval in interval_names
        )
        suffix = quality
        if modifiers:
            suffix += f"({', '.join(modifiers)})"
        return f"{root_name}{suffix}"

    def get_chord_inversions(self, chord_notes, root, root_name=None, pitch_names=None):
        root_pc = root % 12
        notes_by_pitch = {}
        for note in sorted(chord_notes):
            notes_by_pitch.setdefault(note % 12, note)
        if root_pc not in notes_by_pitch:
            return []

        root_note = notes_by_pitch[root_pc]
        intervals = sorted((pc - root_pc) % 12 for pc in notes_by_pitch if pc != root_pc)
        root_position = [root_note] + [root_note + interval for interval in intervals]
        chord_label = self.get_chord_label(chord_notes, root, root_name).partition(" (")[0]
        inversions = []

        for index in range(len(root_position)):
            notes = root_position[index:] + [note + 12 for note in root_position[:index]]
            bass_name = (
                pitch_names.get(notes[0] % 12, self.get_pitch_name(notes[0] % 12))
                if pitch_names
                else self.get_pitch_name(notes[0] % 12)
            )
            position = "Fondamentale" if index == 0 else f"{['I', 'II', 'III', 'IV', 'V', 'VI', 'VII'][index - 1]} rivolto"
            symbol = chord_label if index == 0 else f"{chord_label}/{bass_name}"
            note_names = ", ".join(self.get_note_name(note, pitch_names) for note in notes)
            inversions.append(f"{position}: {symbol} ({note_names})")

        return inversions

    def get_chord_quality_implication(self, chord_label):
        if " (" in chord_label:
            return "Accordo parziale o non standard: la direzione dipende dal contesto."

        root_name = next(
            (name for name in sorted(self.note_names, key=len, reverse=True) if chord_label.startswith(name)),
            "",
        )
        quality = chord_label[len(root_name):]

        if "dim" in quality or quality in ("m7b5", "7b5"):
            return "Sonorità instabile e tesa; in genere richiede una risoluzione."
        if quality.startswith("aug"):
            return "Sonorità instabile e sospesa; tende a muoversi verso un accordo più stabile."
        if quality.startswith("sus"):
            return "Sonorità sospesa; la terza omessa tende spesso a essere esplicitata."
        if quality == "7":
            return "Colore dominante e tensione; spesso tende a risolvere sulla tonica."
        if quality.startswith("m") and not quality.startswith("maj"):
            return "Colore minore; la funzione dipende dal grado e dal contesto."
        if quality.startswith("maj7") or quality.startswith("maj9"):
            return "Colore maggiore e stabile, con una tensione morbida della settima."
        if quality in ("", "add9"):
            return "Sonorità maggiore generalmente stabile; la funzione dipende dal grado."
        return "Funzione e direzione dipendono dal contesto armonico."

    def get_harmonic_implication(self, scale_intervals, degree_index, chord_label):
        scale_pcs = [int(interval) % 12 for interval in scale_intervals]
        if len(scale_pcs) > 1 and scale_pcs[-1] == scale_pcs[0]:
            scale_pcs.pop()
        if not 0 <= degree_index < len(scale_pcs):
            raise ValueError("Il grado deve appartenere alla scala analizzata")

        profile = self.get_diatonic_chord_profile(scale_intervals, degree_index)
        if profile is not None:
            return f"{profile['numeral']} - {profile['role']}: {profile['tendency']}."
        return self.get_chord_quality_implication(chord_label)

    @staticmethod
    def get_triad_quality(chord_intervals):
        return {
            (0, 3, 6): ("diminuita", "dim", "°", "minor"),
            (0, 3, 7): ("minore", "m", "", "minor"),
            (0, 4, 7): ("maggiore", "", "", "major"),
            (0, 4, 8): ("aumentata", "aug", "+", "major"),
        }.get(chord_intervals)

    def get_diatonic_chord_profile(self, scale_intervals, degree_index):
        scale = [int(interval) for interval in scale_intervals]
        if len(scale) > 1 and scale[-1] % 12 == scale[0] % 12:
            scale.pop()
        scale_pcs = [interval % 12 for interval in scale]
        if len(scale_pcs) != 7 or len(set(scale_pcs)) != 7:
            return None
        if not 0 <= degree_index < len(scale):
            raise ValueError("Il grado deve appartenere alla scala analizzata")

        root = scale[degree_index]
        chord_intervals = tuple(
            sorted({
                (scale[(degree_index + offset) % 7]
                 + 12 * ((degree_index + offset) // 7)
                 - root) % 12
                for offset in (0, 2, 4)
            })
        )
        quality = self.get_triad_quality(chord_intervals)
        if quality is None:
            quality_name, _, numeral_suffix, numeral_case = (
                "non standarde",
                "",
                "?",
                "major",
            )
        else:
            quality_name, _, numeral_suffix, numeral_case = quality

        roman = ("I", "II", "III", "IV", "V", "VI", "VII")[degree_index]
        if numeral_case == "minor":
            roman = roman.lower()
        numeral = f"{roman}{numeral_suffix}"

        scale_key = tuple(sorted(scale_pcs))
        functions_by_scale = {
            (0, 2, 4, 5, 7, 9, 11): [
                ("I", "tonica", "stabilità e riposo"),
                ("ii", "predominante", "prepara la dominante V"),
                ("iii", "medianta", "colore di tonica, spesso conduce a IV o vi"),
                ("IV", "sottodominante", "apre il percorso e tende verso V"),
                ("V", "dominante", "crea tensione e tende a risolvere su I"),
                ("vi", "relativa minore", "area di riposo o sostituzione della tonica"),
                ("vii°", "sensibile", "forte tensione, tende a risolvere su I"),
            ],
            (0, 2, 3, 5, 7, 8, 10): [
                ("i", "tonica", "stabilità e riposo"),
                ("ii°", "predominante", "prepara la dominante o il ritorno a i"),
                ("III", "medianta", "relativa maggiore, apre verso altri gradi"),
                ("iv", "sottodominante", "crea movimento verso V o i"),
                ("v", "dominante minore", "tende a i, con meno spinta della dominante maggiore"),
                ("VI", "sopradominante", "colore di passaggio o di sottodominante"),
                ("VII", "sottotonica", "spesso conduce a III; la risoluzione su i e meno forte"),
            ],
            (0, 2, 3, 5, 7, 8, 11): [
                ("i", "tonica", "stabilità e riposo"),
                ("ii°", "predominante", "prepara la dominante V"),
                ("III", "medianta", "colore caratteristico; direzione legata al contesto"),
                ("iv", "sottodominante", "crea movimento verso V o i"),
                ("V", "dominante", "tensione forte, tende a risolvere su i"),
                ("VI", "sopradominante", "colore di passaggio o di sottodominante"),
                ("vii°", "sensibile", "tensione forte, tende a risolvere su i"),
            ],
        }
        functions = functions_by_scale.get(scale_key)
        if functions is not None:
            _, role, tendency = functions[degree_index]
        else:
            role, tendency = self.get_modal_degree_function(
                degree_index,
                chord_intervals,
                scale_pcs,
            )
            if degree_index == 0 and chord_intervals in ((0, 3, 6), (0, 4, 8)):
                tendency = "centro modale, ma la triade ha una sonorità instabile"

        return {
            "numeral": numeral,
            "quality": quality_name,
            "role": role,
            "tendency": tendency,
        }

    @staticmethod
    def get_modal_degree_function(degree_index, chord_intervals, scale_pcs):
        roles = {
            0: ("tonica", "centro di stabilità e riferimento della scala"),
            1: ("sopratonica", "grado di passaggio o di preparazione"),
            2: ("mediante", "colore intermedio tra tonica e sottodominante"),
            3: ("sottodominante", "apre il movimento verso il quinto grado"),
            5: ("sopradominante", "grado di colore, spesso vicino all'area di tonica"),
        }
        if degree_index == 4:
            if chord_intervals == (0, 4, 7) and scale_pcs[6] == 11:
                return "dominante", "la sensibile rafforza la risoluzione verso la tonica"
            return "dominante modale", "la spinta verso la tonica dipende dalla qualità dell'accordo"
        if degree_index == 6:
            if scale_pcs[6] == 11:
                return "sensibile", "la sensibile tende a salire di semitono verso la tonica"
            return "sottotonica", "la risoluzione verso la tonica è meno diretta"
        return roles[degree_index]

    def get_diatonic_harmony(self, scale_notes):
        degrees = list(scale_notes)
        if len(degrees) > 1 and (degrees[-1] - degrees[0]) % 12 == 0:
            degrees.pop()
        if not degrees:
            return []

        scale_intervals = [note - degrees[0] for note in degrees]
        is_heptatonic = len(degrees) == 7 and len({note % 12 for note in degrees}) == 7
        rows = []
        for degree_index, root in enumerate(degrees):
            chord_notes = [
                degrees[(degree_index + offset) % len(degrees)]
                + 12 * ((degree_index + offset) // len(degrees))
                for offset in (0, 2, 4)
            ]
            chord_intervals = tuple(
                sorted({(note - chord_notes[0]) % 12 for note in chord_notes})
            )
            quality = self.get_triad_quality(chord_intervals)
            root_name = (
                self.get_diatonic_pitch_name(root % 12, degrees[0] % 12, degree_index)
                if is_heptatonic
                else self.get_pitch_name(root % 12)
            )
            if quality is None:
                formula = self.intervals_to_formula(chord_intervals)
                chord_name = f"{root_name} ({formula})"
                quality_name = "non standarde"
                if degree_index < 7:
                    roman = ("I", "II", "III", "IV", "V", "VI", "VII")[degree_index]
                    numeral = f"{roman}?" if len(degrees) == 7 else str(degree_index + 1)
                else:
                    numeral = str(degree_index + 1)
            else:
                quality_name, suffix, numeral_suffix, numeral_case = quality
                chord_name = f"{root_name}{suffix}"
                roman = ("I", "II", "III", "IV", "V", "VI", "VII")[degree_index]
                if numeral_case == "minor":
                    roman = roman.lower()
                numeral = (
                    f"{roman}{numeral_suffix}"
                    if len(degrees) == 7
                    else str(degree_index + 1)
                )

            profile = (
                self.get_diatonic_chord_profile(scale_intervals, degree_index)
                if len(degrees) == 7
                else None
            )
            rows.append({
                "degree": degree_index + 1,
                "numeral": profile["numeral"] if profile else numeral,
                "chord": chord_name,
                "root": root_name,
                "quality": quality_name,
                "role": profile["role"] if profile else None,
                "tendency": profile["tendency"] if profile else None,
                "notes": chord_notes,
            })
        return rows

    def build_chord_notes(
        self, root, armonia, voices, scale=None, open_voicing=False
    ):
        if not 1 <= voices <= 8:
            raise ValueError("Il numero di voci deve essere compreso tra 1 e 8")

        # Armonizzazione in termini di gradi di scala, non di semitoni fissi.
        step_map = {
            'seconde': 1,
            'terze': 2,
            'quarte': 3,
            'quinte': 4,
            'seste': 5,
            'settime': 6,
            'ottave': 7,
        }
        scale_step = step_map.get(armonia, 7)
        if scale is None or not scale:
            semitone_map = {
                'seconde': 2,
                'terze': 4,
                'quarte': 5,
                'quinte': 7,
                'seste': 9,
                'settime': 11,
                'ottave': 12,
            }
            step = semitone_map.get(armonia, 12)
            chord_notes = []
            for k in range(voices):
                note = root + k * step
                while note > 127:
                    note -= 12
                while note < 0:
                    note += 12
                chord_notes.append(note)
            return self.apply_open_voicing(root, chord_notes, open_voicing)

        base_scale = scale
        if len(scale) > 1 and scale[-1] - scale[0] == 12:
            base_scale = scale[:-1]

        chord_notes = []
        root_pc = root % 12
        root_octave = root // 12
        base_pcs = [n % 12 for n in base_scale]

        try:
            root_index = base_pcs.index(root_pc)
        except ValueError:
            # Se la root non è nella scala, usa il semitono fisso come fallback.
            return self.build_chord_notes(
                root,
                armonia,
                voices,
                scale=None,
                open_voicing=open_voicing,
            )

        len_base = len(base_scale)
        for k in range(voices):
            degree_index = root_index + k * scale_step
            octave_shift = degree_index // len_base
            scale_pc = base_pcs[degree_index % len_base]
            note = scale_pc + (root_octave + octave_shift) * 12
            while note > 127:
                note -= 12
            while note < 0:
                note += 12
            chord_notes.append(note)
        return self.apply_open_voicing(root, chord_notes, open_voicing)

    @staticmethod
    def apply_open_voicing(root, chord_notes, open_voicing=False):
        """Raise thirds and 2/4/6 tensions an octave without exceeding MIDI 127."""
        if not open_voicing:
            return chord_notes
        root_pitch_class = root % 12
        upper_voice_pitch_classes = {2, 3, 4, 5, 9}
        return [
            note + 12
            if (note - root_pitch_class) % 12 in upper_voice_pitch_classes
            and note + 12 <= 127
            else note
            for note in chord_notes
        ]

    def genera_e_ascolta_note(self):
        try:
            self.label_status_pers.config(text="⏳ Parsing note...", foreground="orange")
            self.root.update()
            
            text_input = self.text_note.get("1.0", tk.END).strip()
            
            if not text_input:
                messagebox.showerror("Errore", "Inserisci le note!")
                self.label_status_pers.config(text="❌ Nessuna nota", foreground="red")
                return
            
            # Parse le note
            intervalli = self.parse_note_input(text_input)
            
            if intervalli is None:
                self.label_status_pers.config(text="❌ Errore parsing", foreground="red")
                return
            
            # Prendi i valori di configurazione
            bpm = int(self.var_bpm_pers.get())
            tono = self.var_tono_pers.get()
            nome = self.var_nome_scala_pers.get()
            armonia = self.var_armonia_pers.get()
            
            # Genera la scala
            scala = self.get_scale_da_note(tono, intervalli)
            
            if scala is None:
                self.label_status_pers.config(text="❌ Errore scala", foreground="red")
                return
            
            # Genera il MIDI
            voices = int(self.var_voci_pers.get()) if hasattr(self, 'var_voci_pers') else 1
            filename = self.genera_midi(tono, scala, nome, bpm, armonia, voices=voices)
            if not filename:
                self.label_status_pers.config(text="❌ Errore generazione MIDI", foreground="red")
                return

            if self.ascolta_midi(filename):
                self.label_status_pers.config(text=f"🎵 Riproducendo: {nome}", foreground="green")
            else:
                self.label_status_pers.config(text="⚠️ MIDI creato, riproduzione non avviata", foreground="orange")
            
        except ValueError as e:
            messagebox.showerror("Errore BPM", f"BPM non valido: {str(e)}")
            self.label_status_pers.config(text="❌ BPM invalido", foreground="red")
        except Exception as e:
            messagebox.showerror("Errore Generale", f"Errore: {str(e)}")
            self.label_status_pers.config(text="❌ Errore", foreground="red")
    
    def salva_note_cartella(self):
        try:
            self.label_status_pers.config(text="⏳ Generando...", foreground="orange")
            self.root.update()
            
            text_input = self.text_note.get("1.0", tk.END).strip()
            
            if not text_input:
                messagebox.showerror("Errore", "Inserisci le note!")
                return
            
            # Parse le note
            intervalli = self.parse_note_input(text_input)
            
            if intervalli is None:
                return
            
            # Prendi i valori
            bpm = int(self.var_bpm_pers.get())
            tono = self.var_tono_pers.get()
            nome = self.var_nome_scala_pers.get()
            armonia = self.var_armonia_pers.get()
            
            # Genera scala
            scala = self.get_scale_da_note(tono, intervalli)
            
            if scala is None:
                return
            
            # Genera MIDI
            voices = int(self.var_voci_pers.get()) if hasattr(self, 'var_voci_pers') else 1
            filename = self.genera_midi(tono, scala, nome, bpm, armonia, voices=voices)
            if not filename:
                self.label_status_pers.config(text="❌ Errore generazione MIDI", foreground="red")
                return
            
            # Dialog salvataggio
            save_path = filedialog.asksaveasfilename(
                defaultextension=".mid",
                filetypes=[("MIDI", "*.mid"), ("All", "*.*")],
                initialfile=os.path.basename(filename)
            )
            
            if save_path:
                shutil.copy(filename, save_path)
                messagebox.showinfo("✓ Successo", f"File salvato!\n{os.path.basename(save_path)}")
                self.label_status_pers.config(text=f"✅ Salvato: {os.path.basename(save_path)}", foreground="green")
        except ValueError as e:
            messagebox.showerror("Errore BPM", f"BPM non valido: {str(e)}")
            self.label_status_pers.config(text="❌ BPM invalido", foreground="red")
        except Exception as e:
            messagebox.showerror("Errore", f"Errore: {str(e)}")
            self.label_status_pers.config(text="❌ Errore", foreground="red")
    
    def ferma_riproduzione(self):
        if self.audio_available:
            try:
                pygame.mixer.music.stop()
            finally:
                pygame.mixer.music.unload()
        else:
            self.label_status_pers.config(text="⚠️ Audio non disponibile", foreground="orange")

    def genera_midi_shepard(
        self,
        start_bar=1,
        end_bar=None,
        start_beat=None,
        end_beat=None,
        source="scala",
        direction="ascendente",
        steps=16,
        step_semitones=1,
        octave_offsets=(-2, -1, 0, 1, 2),
        central_octave=0,
        spread=1.2,
        min_vel=12,
        max_vel=120,
        bpm=90,
        step_ticks=None,
        root_midi=None,
        nome="scala_shepard",
        chord_slots=None,
    ):
        if not 40 <= bpm <= 200:
            raise ValueError("Il BPM deve essere compreso tra 40 e 200")
        if step_ticks is None:
            step_ticks = self.TPB // 4
        if (
            isinstance(step_ticks, bool)
            or not isinstance(step_ticks, int)
            or step_ticks < 1
        ):
            raise ValueError("step_ticks deve essere un intero maggiore di zero")

        extracted = self.extract_shepard_source(
            source=source,
            start_bar=start_bar,
            end_bar=end_bar,
            start_beat=start_beat,
            end_beat=end_beat,
            root_midi=root_midi,
            chord_slots=chord_slots,
        )
        pitch_sources = extracted["pitch_classes"]
        sequence = generate_shepard_sequence(
            extracted["root_midi"],
            pitch_sources,
            steps,
            direction=direction,
            step_semitones=step_semitones,
            octave_offsets=octave_offsets,
            central_octave=central_octave,
            spread=spread,
            min_vel=min_vel,
            max_vel=max_vel,
        )

        mid = MidiFile(type=1, ticks_per_beat=self.TPB)
        tempo_track = MidiTrack()
        tempo_track.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm), time=0))
        tempo_track.append(MetaMessage("track_name", name="Scala Shepard", time=0))
        track = MidiTrack()
        track.append(MetaMessage("track_name", name="Note Shepard", time=0))
        track.append(Message("program_change", program=0, time=0))
        mid.tracks.extend((tempo_track, track))

        for step_notes in sequence:
            for midi_note, velocity in step_notes:
                track.append(
                    Message(
                        "note_on",
                        note=midi_note,
                        velocity=velocity,
                        time=0,
                    )
                )
            if step_notes:
                track.append(
                    Message(
                        "note_off",
                        note=step_notes[0][0],
                        velocity=0,
                        time=step_ticks,
                    )
                )
                for midi_note, _ in step_notes[1:]:
                    track.append(
                        Message(
                            "note_off",
                            note=midi_note,
                            velocity=0,
                            time=0,
                        )
                    )

        safe_name = "".join(
            character if character.isalnum() or character in ("-", "_") else "_"
            for character in str(nome)
        ).strip("_") or "scala_shepard"
        temp_directory = getattr(self, "_temp_directory", None)
        if temp_directory is None:
            temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-shepard-")
            self._temp_directory = temp_directory
        filename = os.path.join(
            temp_directory.name,
            f"{safe_name}_{bpm}_{source}.mid",
        )
        mid.save(filename)
        return filename

    def open_sequencer_shepard_dynamics(self):
        self.sequencer_control_tabs.select(self.sequencer_shepard_controls_tab)

    def update_shepard_velocity_preview(self, *_):
        try:
            steps = int(self.sequencer_shepard_steps_var.get())
            if not 1 <= steps <= 32:
                raise ValueError("Il numero di step deve essere compreso tra 1 e 32")
            step_index = int(self.sequencer_shepard_preview_step_var.get())
            if not 0 <= step_index < steps:
                step_index = min(max(step_index, 0), steps - 1)
                self.sequencer_shepard_preview_step_var.set(step_index)
            self.sequencer_shepard_preview_step_spinbox.configure(to=steps - 1)

            direction = self.sequencer_shepard_direction_var.get()
            direction_sign = 1 if direction == "ascendente" else -1
            preview_root = 60 - direction_sign * step_index
            octave_velocities = dict(
                generate_shepard_step(
                    preview_root,
                    [0],
                    step_index=step_index,
                    direction=direction,
                    octave_offsets=(-2, -1, 0, 1, 2),
                    central_octave=int(self.sequencer_shepard_center_var.get()),
                    spread=float(self.sequencer_shepard_spread_var.get()),
                    min_vel=int(self.sequencer_shepard_min_velocity_var.get()),
                    max_vel=int(self.sequencer_shepard_max_velocity_var.get()),
                )
            )
            base_note = preview_root + direction_sign * step_index
            profile = " · ".join(
                f"{octave:+d}: {octave_velocities[base_note + octave * 12]}"
                for octave in (-2, -1, 0, 1, 2)
            )
            self.sequencer_shepard_velocity_preview_var.set(
                f"Step {step_index + 1}/{steps} — ottave (−2…+2): {profile}"
            )
        except (ValueError, tk.TclError) as exc:
            self.sequencer_shepard_velocity_preview_var.set(
                f"Parametri non validi: {exc}"
            )

    def save_sequencer_shepard_midi(self):
        try:
            source_var = getattr(self, "sequencer_shepard_source_var", None)
            direction_var = getattr(self, "sequencer_shepard_direction_var", None)
            source = source_var.get() if source_var is not None else "scala"
            direction = direction_var.get() if direction_var is not None else "ascendente"
            min_velocity_var = getattr(
                self, "sequencer_shepard_min_velocity_var", None
            )
            max_velocity_var = getattr(
                self, "sequencer_shepard_max_velocity_var", None
            )
            center_var = getattr(self, "sequencer_shepard_center_var", None)
            spread_var = getattr(self, "sequencer_shepard_spread_var", None)
            steps_var = getattr(self, "sequencer_shepard_steps_var", None)
            filename = filedialog.asksaveasfilename(
                defaultextension=".mid",
                filetypes=[("MIDI", "*.mid")],
                initialfile="scala_shepard.mid",
            )
            if not filename:
                return
            generated = self.genera_midi_shepard(
                source=source,
                direction=direction,
                min_vel=int(min_velocity_var.get()) if min_velocity_var is not None else 12,
                max_vel=int(max_velocity_var.get()) if max_velocity_var is not None else 120,
                central_octave=int(center_var.get()) if center_var is not None else 0,
                spread=float(spread_var.get()) if spread_var is not None else 1.2,
                steps=int(steps_var.get()) if steps_var is not None else 16,
                nome=os.path.splitext(os.path.basename(filename))[0],
                bpm=float(self.sequencer_bpm_var.get()),
            )
            if generated:
                shutil.copyfile(generated, filename)
                self.sequencer_status.config(
                    text="Scala Shepard esportata",
                    foreground="green",
                )
        except (OSError, ValueError, tk.TclError) as exc:
            messagebox.showerror("Errore MIDI Shepard", str(exc))

    def genera_midi(self, tono, scala, nome, bpm, armonia, voices=1):
        try:
            if not 40 <= bpm <= 200:
                raise ValueError("Il BPM deve essere compreso tra 40 e 200")
            if not 1 <= voices <= 8:
                raise ValueError("Il numero di voci deve essere compreso tra 1 e 8")

            mid = MidiFile()
            mid.ticks_per_beat = self.TPB
            track = MidiTrack()
            mid.tracks.append(track)

            # Imposta tempo
            tempo = bpm2tempo(bpm)
            track.append(MetaMessage('set_tempo', tempo=tempo, time=0))
            track.append(Message('program_change', program=0, time=0))

            # Durata in ticks (nota di quarto)
            note_duration = int(self.TPB)

            for n in scala:
                chord_notes = self.build_chord_notes(n, armonia, voices, scala)
                # Normalizza le note nell'intervallo MIDI 0-127
                norm_notes = []
                for note in chord_notes:
                    nn = note
                    while nn > 127:
                        nn -= 12
                    while nn < 0:
                        nn += 12
                    norm_notes.append(nn)

                # nota on simultanee
                for idx, nn in enumerate(norm_notes):
                    track.append(Message('note_on', note=nn, velocity=90, time=0))

                # nota off: primo off con durata, gli altri a tempo 0
                for idx, nn in enumerate(norm_notes):
                    if idx == 0:
                        track.append(Message('note_off', note=nn, velocity=0, time=note_duration))
                    else:
                        track.append(Message('note_off', note=nn, velocity=0, time=0))

            safe_name = "".join(
                character if character.isalnum() or character in ("-", "_") else "_"
                for character in str(nome)
            ).strip("_") or "scala"
            filename = os.path.join(self._temp_directory.name, f"{safe_name}_{tono}_{bpm}.mid")
            mid.save(filename)
            return filename
        except Exception as e:
            messagebox.showerror("Errore MIDI", f"Impossibile generare MIDI: {e}")
            return None

    def ascolta_midi(self, filename, loops=0):
        try:
            if not filename or not os.path.exists(filename):
                messagebox.showerror("Errore Riproduzione", "File MIDI non trovato")
                return False

            if not self.audio_available:
                messagebox.showinfo("Riproduzione", f"Audio non disponibile: {self.audio_error}")
                return False

            try:
                pygame.mixer.music.load(filename)
                pygame.mixer.music.play(loops=loops)
                return True
            except Exception:
                if loops != 0:
                    messagebox.showinfo(
                        "Riproduzione",
                        "Il loop continuo richiede il mixer audio interno.",
                    )
                    return False
                # Fallback: apri il file con l'app predefinita del sistema
                try:
                    os.startfile(filename)
                    return True
                except Exception as e:
                    messagebox.showinfo("Riproduzione", f"Impossibile riprodurre il file: {e}")
                    return False
        except Exception as e:
            messagebox.showerror("Errore Riproduzione", str(e))
            return False

    def genera_e_ascolta_predefinita(self):
        try:
            bpm = int(self.var_bpm.get())
            tono = self.var_tono.get()
            scala_name = self.var_scala.get()
            armonia = self.var_armonia.get()

            intervalli = self.scale_map.get(scala_name, self.scale_map['maggiore'])
            scala = self.get_scale_da_note(tono, intervalli)
            if scala is None:
                return

            voices = int(self.var_voci.get()) if hasattr(self, 'var_voci') else 1
            if not self.carica_su_personalizzata(intervalli, tono, scala_name, bpm, armonia, voices):
                return
            filename = self.genera_midi(tono, scala, scala_name, bpm, armonia, voices=voices)
            if filename:
                if self.ascolta_midi(filename):
                    self.label_status.config(text=f"🎵 Riproducendo: {scala_name}", foreground="green")
                else:
                    self.label_status.config(text="⚠️ MIDI creato, riproduzione non avviata", foreground="orange")
            else:
                self.label_status.config(text="❌ Errore generazione MIDI", foreground="red")
        except Exception as e:
            messagebox.showerror("Errore", str(e))
            self.label_status.config(text="❌ Errore", foreground="red")

    def salva_predefinita_cartella(self):
        try:
            bpm = int(self.var_bpm.get())
            tono = self.var_tono.get()
            scala_name = self.var_scala.get()
            armonia = self.var_armonia.get()

            intervalli = self.scale_map.get(scala_name, self.scale_map['maggiore'])
            scala = self.get_scale_da_note(tono, intervalli)
            if scala is None:
                return

            voices = int(self.var_voci.get()) if hasattr(self, 'var_voci') else 1
            if not self.carica_su_personalizzata(intervalli, tono, scala_name, bpm, armonia, voices):
                return
            filename = self.genera_midi(tono, scala, scala_name, bpm, armonia, voices=voices)
            if not filename:
                return

            save_path = filedialog.asksaveasfilename(
                defaultextension=".mid",
                filetypes=[("MIDI", "*.mid"), ("All", "*.*")],
                initialfile=os.path.basename(filename)
            )
            if save_path:
                shutil.copy(filename, save_path)
                messagebox.showinfo("✓ Successo", f"File salvato!\n{os.path.basename(save_path)}")
                self.label_status.config(text=f"✅ Salvato: {os.path.basename(save_path)}", foreground="green")
        except Exception as e:
            messagebox.showerror("Errore", str(e))
            self.label_status.config(text="❌ Errore", foreground="red")

    def seleziona_preset_note(self, valore, nome):
        try:
            self.text_note.delete("1.0", tk.END)
            self.text_note.insert(tk.END, valore)
            self.label_status_pers.config(text=f"Preset: {nome}", foreground="green")
        except Exception as e:
            messagebox.showerror("Errore Preset", str(e))

    def carica_su_personalizzata(self, intervalli, tono, nome, bpm, armonia, voices=1):
        """Copia la scala selezionata nella tab 'Note Musicali' e avvia l'analisi."""
        try:
            degree_text = self.intervals_to_formula(intervalli)

            if hasattr(self, 'var_tono_pers'):
                self.var_tono_pers.set(tono)
            if hasattr(self, 'var_nome_scala_pers'):
                self.var_nome_scala_pers.set(nome)

            self.text_note.delete("1.0", tk.END)
            self.text_note.insert(tk.END, degree_text)

            if hasattr(self, 'var_bpm_pers'):
                self.var_bpm_pers.set(str(bpm))
            if hasattr(self, 'var_armonia_pers'):
                self.var_armonia_pers.set(armonia)
            if hasattr(self, 'var_voci_pers'):
                self.var_voci_pers.set(int(voices))

            if hasattr(self, 'notebook') and hasattr(self, 'frame_personalizzate'):
                self.notebook.select(self.frame_personalizzate)
            if hasattr(self, 'root'):
                self.root.update_idletasks()
            if hasattr(self, 'text_note') and hasattr(self, 'text_analisi'):
                self.analizza_note()
            return True
        except Exception as e:
            messagebox.showerror("Errore", f"Impossibile caricare scala: {e}")
            return False

    def analizza_note(self):
        try:
            text_input = self.text_note.get("1.0", tk.END).strip()
            intervalli = self.parse_note_input(text_input)
            if intervalli is None:
                return
            tono = self.var_tono_pers.get()
            scala = self.get_scale_da_note(tono, intervalli)
            if scala is None:
                return

            armonia = self.var_armonia_pers.get() if hasattr(self, 'var_armonia_pers') else 'terze'
            voices = int(self.var_voci_pers.get()) if hasattr(self, 'var_voci_pers') else 1

            harmony = self.get_diatonic_harmony(scala)
            is_diatonic = len(harmony) == 7 and all(row["role"] is not None for row in harmony)
            scale_name = (
                self.var_nome_scala_pers.get().strip()
                if hasattr(self, 'var_nome_scala_pers')
                else ""
            ) or "Scala personalizzata"
            note_names = " · ".join(
                row["root"] for row in harmony
            )
            report = [
                (f"ANALISI ARMONICA — {scale_name}\n", "title"),
                (f"Tonalità: {tono}   ·   Gradi: {note_names}\n\n", ""),
            ]

            if is_diatonic:
                report.append(("FUNZIONI DIATONICHE · accordi costruiti per terze\n", "section"))
            else:
                report.extend([
                    (f"ARMONIZZAZIONE IN TERZE · {len(harmony)} gradi\n", "section"),
                    ("Scala non eptatonica: le funzioni tonali standard non vengono assegnate.\n", "tendency"),
                ])

            for row in harmony:
                if is_diatonic:
                    report.append((
                        f"{row['numeral']:<5} {row['chord']:<8} {row['quality']} · {row['role']}\n",
                        "degree",
                    ))
                    report.append((f"      {row['tendency']}\n", "tendency"))
                else:
                    report.append((
                        f"Grado {row['degree']} · {row['chord']} · {row['quality']}\n",
                        "degree",
                    ))

            if voices > 1:
                report.append((f"\nVOICING SELEZIONATO · {armonia}, {voices} voci\n", "section"))
                scale_degrees = [row["notes"][0] for row in harmony]
                pitch_names = {
                    row["notes"][0] % 12: row["root"]
                    for row in harmony
                }
                for row in harmony:
                    root = row["notes"][0]
                    chord_notes = self.build_chord_notes(root, armonia, voices, scale_degrees)
                    chord_note_names = [
                        self.get_note_name(note, pitch_names) for note in chord_notes
                    ]
                    chord_label = self.get_chord_label(chord_notes, root, row["root"])
                    degree_label = row["numeral"] if is_diatonic else f"Grado {row['degree']}"
                    report.append((f"{degree_label} · {chord_label}\n", "degree"))
                    report.append((f"      Note: {', '.join(chord_note_names)}\n", ""))
                    inversions = self.get_chord_inversions(
                        chord_notes,
                        root,
                        row["root"],
                        pitch_names,
                    )
                    if inversions:
                        report.append((f"      Rivolti: {'; '.join(inversions)}\n", "tendency"))

            self.text_analisi.config(state=tk.NORMAL)
            self.text_analisi.delete("1.0", tk.END)
            for content, tag in report:
                self.text_analisi.insert(tk.END, content, tag)
            self.text_analisi.config(state=tk.DISABLED)
        except Exception as e:
            messagebox.showerror("Errore Analisi", str(e))

if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    app = MusicHarmonizerApp(root)
    root.deiconify()
    root.update()
    root.lift()
    try:
        root.attributes("-topmost", True)
        root.after(100, lambda: root.attributes("-topmost", False))
    except Exception:
        pass
    root.focus_force()
    root.mainloop()



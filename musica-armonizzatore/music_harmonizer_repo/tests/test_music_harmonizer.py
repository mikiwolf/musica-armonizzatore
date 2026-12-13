import os
import sys
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import music_harmonizer
import pitch_timing
import sequencer_midi


def test_compute_progressive_durations_ms_supports_1_5_and_24_steps():
    assert pitch_timing.compute_progressive_durations_ms(1) == [1.0]
    five_steps = pitch_timing.compute_progressive_durations_ms(5)
    twenty_four_steps = pitch_timing.compute_progressive_durations_ms(24)

    assert five_steps[0] == 1.0
    assert five_steps[-1] == 1.0 / 16.0
    assert len(twenty_four_steps) == 24
    assert twenty_four_steps[0] == 1.0
    assert twenty_four_steps[-1] == 1.0 / 16.0


def test_compute_progressive_durations_ms_is_geometric_and_decreasing():
    durations = pitch_timing.compute_progressive_durations_ms(
        5,
        base_duration_ms=800.0,
        target_ratio=1.0 / 16.0,
    )
    ratios = [durations[index + 1] / durations[index] for index in range(4)]

    assert all(later < earlier for earlier, later in zip(durations, durations[1:]))
    assert all(
        abs(ratio - ratios[0]) < 1e-12
        for ratio in ratios[1:]
    )
    assert durations[0] == 800.0
    assert durations[-1] == 50.0


def test_compute_progressive_durations_ms_rejects_invalid_values():
    invalid_calls = (
        lambda: pitch_timing.compute_progressive_durations_ms(0),
        lambda: pitch_timing.compute_progressive_durations_ms(25),
        lambda: pitch_timing.compute_progressive_durations_ms(True),
        lambda: pitch_timing.compute_progressive_durations_ms(1.5),
        lambda: pitch_timing.compute_progressive_durations_ms("5"),
        lambda: pitch_timing.compute_progressive_durations_ms(
            5, base_duration_ms=0,
        ),
        lambda: pitch_timing.compute_progressive_durations_ms(
            5, target_ratio=0.01,
        ),
        lambda: pitch_timing.compute_progressive_durations_ms(
            5, target_ratio=1.1,
        ),
        lambda: pitch_timing.compute_progressive_durations_ms(
            5, target_ratio=True,
        ),
    )
    for calculate in invalid_calls:
        try:
            calculate()
        except ValueError:
            continue
        raise AssertionError("Invalid progressive timing input was accepted")


class ShepardPureTests(unittest.TestCase):
    def test_shepard_step_is_ascending_and_descending_with_bell_velocities(self):
        ascending = music_harmonizer.generate_shepard_step(
            "C4",
            [0, 4, 7],
            step_index=1,
            direction="ascendente",
            step_semitones=1,
            octave_offsets=(-1, 0, 1),
            central_octave=0,
            spread=1.0,
            min_vel=20,
            max_vel=127,
        )
        descending = music_harmonizer.generate_shepard_step(
            60,
            [0, 4, 7],
            step_index=1,
            direction="discendente",
            step_semitones=1,
            octave_offsets=(-1, 0, 1),
            central_octave=0,
            spread=1.0,
            min_vel=20,
            max_vel=127,
        )

        self.assertTrue(ascending)
        self.assertTrue(descending)
        self.assertTrue(all(0 <= midi_note <= 127 for midi_note, _ in ascending))
        self.assertTrue(all(0 <= velocity <= 127 for _, velocity in ascending))
        self.assertGreater(
            min(midi_note for midi_note, _ in ascending),
            min(midi_note for midi_note, _ in descending),
        )
        velocities = [velocity for _, velocity in ascending]
        self.assertIn(127, velocities)
        self.assertGreater(len(set(velocities)), 1)

    def test_shepard_bell_moves_with_steps_and_dynamics_are_configurable(self):
        parameters = {
            "octave_offsets": (-2, -1, 0, 1, 2),
            "central_octave": 0,
            "spread": 1.2,
            "min_vel": 12,
            "max_vel": 120,
        }
        first_step = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=0, **parameters
            )
        )
        later_step = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=12, **parameters
            )
        )

        self.assertEqual(first_step[60], 120)
        self.assertGreater(first_step[60], first_step[36] + 50)
        self.assertEqual(later_step[60], 120)
        self.assertEqual(later_step[96], 17)
        self.assertNotEqual(first_step, later_step)

        lower_minimum = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=0, **{**parameters, "min_vel": 20}
            )
        )
        lower_maximum = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=0, **{**parameters, "max_vel": 100}
            )
        )
        narrower_bell = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=0, **{**parameters, "spread": 0.7}
            )
        )
        shifted_center = dict(
            music_harmonizer.generate_shepard_step(
                60, [0], step_index=0,
                **{**parameters, "central_octave": -1},
            )
        )

        self.assertNotEqual(first_step, lower_minimum)
        self.assertNotEqual(first_step, lower_maximum)
        self.assertNotEqual(first_step, narrower_bell)
        self.assertEqual(shifted_center[48], 120)
        self.assertGreater(shifted_center[48], shifted_center[60])

    def test_shepard_sequence_rejects_invalid_parameters(self):
        invalid_calls = (
            lambda: music_harmonizer.generate_shepard_sequence(60, [0, 7], 0),
            lambda: music_harmonizer.generate_shepard_step(60, [0, 7], step_semitones=0),
            lambda: music_harmonizer.generate_shepard_step(60, [0, 7], min_vel=128),
            lambda: music_harmonizer.generate_shepard_step(60, [0, 7], min_vel=90, max_vel=80),
            lambda: music_harmonizer.generate_shepard_step(60, [0, 7], spread=0),
            lambda: music_harmonizer.generate_shepard_step(60, [0, 7], direction="laterale"),
        )
        for calculate in invalid_calls:
            with self.subTest(calculate=calculate), self.assertRaises(ValueError):
                calculate()

    def test_shepard_scale_weights_cover_a_fractional_bar(self):
        result = music_harmonizer.extract_shepard_scale_weights(
            [[0, 2, 4, 7, 12], [0, 3, 5, 7, 12]],
            "C4",
            beats_per_bar=4,
            start_bar=1,
            end_bar=1,
            start_beat=1,
            end_beat=2.5,
        )

        self.assertEqual(result["root_midi"], 60)
        self.assertEqual(result["pitch_classes"], [0, 2, 4, 7])
        self.assertEqual(result["weights"][0], 1.5)

    def test_shepard_chord_weights_use_slot_overlap_and_duration(self):
        result = music_harmonizer.extract_shepard_chord_weights(
            [
                [(0, "1/2", "Nessuna"), (4, "1/2", "Nessuna")],
            ],
            [[60, 62, 64, 65, 67, 69, 71, 72]],
            beats_per_bar=4,
            start_bar=1,
            end_bar=1,
            start_beat=1.5,
            end_beat=3.5,
            chord_notes_by_slot={
                (0, 0): [60, 64, 67],
                (0, 1): [67, 71, 74],
            },
        )

        self.assertEqual(result["root_midi"], 60)
        self.assertEqual(result["weights"][0], 1.5)
        self.assertEqual(result["weights"][7], 2.0)
        self.assertEqual(result["weights"][11], 0.5)


class PitchTimingTests(unittest.TestCase):
    def test_reference_points_match_equal_tempered_octaves(self):
        self.assertTrue(pitch_timing.validate_pitch_timing_reference_points())

        a3 = pitch_timing.calculate_pitch_timing(-12)
        a4 = pitch_timing.calculate_pitch_timing(0)
        a5 = pitch_timing.calculate_pitch_timing(midi_note=81)

        self.assertEqual((a3["nota_midi"], a3["frequenza_hz"], a3["bpm"]), (57, 220.0, 50.15))
        self.assertEqual((a4["nota_midi"], a4["frequenza_hz"], a4["bpm"]), (69, 440.0, 100.3))
        self.assertEqual((a5["nota_midi"], a5["frequenza_hz"], a5["bpm"]), (81, 880.0, 200.6))

    def test_subdivisions_and_cumulative_drift_use_note_quarter(self):
        result = pitch_timing.calculate_pitch_timing(
            12,
            beats_without_realign=8,
        )
        quarter_ms = 60000.0 / 200.6
        self.assertEqual(
            set(result["suddivisioni_ms"]),
            {"1/4", "1/8.", "1/8", "1/8T", "1/16", "1/32"},
        )

        self.assertAlmostEqual(result["suddivisioni_ms"]["1/4"], quarter_ms)
        self.assertAlmostEqual(result["suddivisioni_ms"]["1/8."], quarter_ms * 3.0 / 4.0)
        self.assertAlmostEqual(result["suddivisioni_ms"]["1/8"], quarter_ms / 2.0)
        self.assertAlmostEqual(result["suddivisioni_ms"]["1/8T"], quarter_ms / 3.0)
        self.assertAlmostEqual(result["suddivisioni_ms"]["1/16"], quarter_ms / 4.0)
        self.assertAlmostEqual(result["suddivisioni_ms"]["1/32"], quarter_ms / 8.0)
        self.assertAlmostEqual(
            result["deriva_totale_ms"],
            result["offset_singolo_ms"] * 8,
        )
        self.assertLess(result["offset_singolo_ms"], 0.0)
        self.assertEqual(pitch_timing.calculate_pitch_timing(0)["offset_singolo_ms"], 0.0)
        self.assertGreater(pitch_timing.calculate_pitch_timing(-12)["offset_singolo_ms"], 0.0)

    def test_invalid_pitch_and_reference_inputs_are_rejected(self):
        invalid_calls = (
            lambda: pitch_timing.calculate_pitch_timing(),
            lambda: pitch_timing.calculate_pitch_timing(0, midi_note=69),
            lambda: pitch_timing.calculate_pitch_timing(0.5),
            lambda: pitch_timing.calculate_pitch_timing(59),
            lambda: pitch_timing.calculate_pitch_timing(midi_note=128),
            lambda: pitch_timing.calculate_pitch_timing(0, ref_bpm=float("nan")),
            lambda: pitch_timing.calculate_pitch_timing(0, beats_without_realign=-1),
            lambda: pitch_timing.calculate_pitch_timing(0, ref_bpm=5e-324),
            lambda: pitch_timing.calculate_pitch_timing(1, beats_without_realign=10**1000),
        )
        for calculate in invalid_calls:
            with self.subTest(calculate=calculate), self.assertRaises(ValueError):
                calculate()


class MusicHarmonizerAppTests(unittest.TestCase):
    def make_app_without_tk(self):
        app = music_harmonizer.MusicHarmonizerApp.__new__(music_harmonizer.MusicHarmonizerApp)
        app.note_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
        return app

    def test_init_continues_when_pygame_audio_fails(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        try:
            with patch("music_harmonizer.pygame.mixer.init", side_effect=Exception("audio unavailable")):
                app = music_harmonizer.MusicHarmonizerApp(root)
            self.assertFalse(app.audio_available)
            self.assertIn("audio unavailable", app.audio_error)
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_main_sections_use_resizable_panes(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        try:
            with patch("music_harmonizer.pygame.mixer.init", side_effect=Exception("audio unavailable")):
                app = music_harmonizer.MusicHarmonizerApp(root)

            self.assertEqual(len(app.predefined_sections.panes()), 4)
            self.assertEqual(len(app.personal_sections.panes()), 3)
            self.assertEqual(len(app.personal_input_sections.panes()), 4)
            self.assertEqual(len(app.sequencer_sections.panes()), 3)
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_chord_inversions_include_slash_notation_and_voicings(self):
        app = self.make_app_without_tk()

        inversions = app.get_chord_inversions([60, 64, 67], 60)

        self.assertEqual(len(inversions), 3)
        self.assertIn("Fondamentale: C (C4, E4, G4)", inversions[0])
        self.assertIn("I rivolto: C/E (E4, G4, C5)", inversions[1])
        self.assertIn("II rivolto: C/G (G4, C5, E5)", inversions[2])

    def test_chord_labels_use_standard_international_symbols(self):
        app = self.make_app_without_tk()

        self.assertEqual(app.get_chord_label([69, 72, 76], root=69), "Am")
        self.assertEqual(app.get_chord_label([62, 65, 69, 72, 76], root=62), "Dm9")
        self.assertEqual(app.get_chord_label([60, 64, 67, 71, 74], root=60), "Cmaj9")
        self.assertEqual(app.get_chord_label([60, 65, 70], root=60), "C7sus4(no5)")
        self.assertEqual(app.get_chord_label([60, 64, 65, 70], root=60), "C7(no5, add11)")
        self.assertEqual(app.get_chord_label([60, 62, 64, 65, 67, 71], root=60), "Cmaj11")
        self.assertEqual(app.get_chord_label([60, 62, 63, 65, 67, 71], root=60), "Cm(maj11)")

    def test_chord_labels_recognize_dominant_sharp_nine_without_fifth(self):
        app = self.make_app_without_tk()

        self.assertEqual(
            app.get_chord_label([60, 62, 63, 64, 67, 70], root=60),
            "C7#9",
        )
        self.assertEqual(
            app.get_chord_label([60, 62, 63, 64, 70], root=60),
            "C7#9(no5)",
        )

    def test_sus_chords_mark_missing_fifth_and_recognize_six_nine(self):
        app = self.make_app_without_tk()

        for notes, expected in (
            ([60, 62], "Csus2(no5)"),
            ([60, 62, 70], "C7sus2(no5)"),
            ([60, 65], "Csus4(no5)"),
            ([60, 65, 70], "C7sus4(no5)"),
            ([60, 62, 67, 70], "C7sus2"),
            ([60, 65, 67, 70], "C7sus4"),
            ([60, 62, 64, 67, 69], "C6/9"),
            ([60, 62, 63, 67, 69], "Cm6/9"),
        ):
            with self.subTest(notes=notes):
                self.assertEqual(app.get_chord_label(notes, root=60), expected)

    def test_chord_labels_distinguish_sixths_from_thirteenths(self):
        app = self.make_app_without_tk()

        self.assertEqual(app.get_chord_label([60, 69], root=60), "Cno3(add6)")
        self.assertEqual(
            app.get_chord_label([60, 69], root=60, open_voicing=True),
            "Cno3(add13)",
        )
        self.assertEqual(app.get_chord_label([60, 64, 67, 69], root=60), "C6")
        self.assertEqual(app.get_chord_label([60, 63, 67, 69], root=60), "Cm6")
        self.assertEqual(
            app.get_chord_label(
                [60, 64, 67, 69], root=60, open_voicing=True
            ),
            "C6",
        )
        self.assertEqual(
            app.get_chord_label(
                [60, 63, 67, 69], root=60, open_voicing=True
            ),
            "Cm6",
        )
        self.assertEqual(
            app.get_chord_label([60, 64, 70, 62, 69], root=60),
            "C7(no5, add9, add13)",
        )
        for notes, expected in (
            ([60, 62, 64, 67, 69, 70], "C13"),
            ([60, 62, 64, 67, 69, 71], "Cmaj13"),
            ([60, 62, 63, 67, 69, 70], "Cm13"),
        ):
            with self.subTest(notes=notes):
                self.assertEqual(app.get_chord_label(notes, root=60), expected)

    def test_harmonic_implication_identifies_major_dominant(self):
        app = self.make_app_without_tk()

        implication = app.get_harmonic_implication(
            [0, 2, 4, 5, 7, 9, 11, 12],
            4,
            "G",
        )

        self.assertEqual(implication, "V - dominante: crea tensione e tende a risolvere su I.")

    def test_diatonic_triads_match_major_and_minor_scales(self):
        app = self.make_app_without_tk()
        cases = (
            (
                [60, 62, 64, 65, 67, 69, 71, 72],
                [("I", "C"), ("ii", "Dm"), ("iii", "Em"), ("IV", "F"),
                 ("V", "G"), ("vi", "Am"), ("vii°", "Bdim")],
            ),
            (
                [69, 71, 72, 74, 76, 77, 79, 81],
                [("i", "Am"), ("ii°", "Bdim"), ("III", "C"), ("iv", "Dm"),
                 ("v", "Em"), ("VI", "F"), ("VII", "G")],
            ),
            (
                [60, 62, 63, 65, 67, 68, 70, 72],
                [("i", "Cm"), ("ii°", "Ddim"), ("III", "Eb"), ("iv", "Fm"),
                 ("v", "Gm"), ("VI", "Ab"), ("VII", "Bb")],
            ),
        )

        for scale, expected in cases:
            with self.subTest(scale=scale):
                rows = app.get_diatonic_harmony(scale)
                self.assertEqual(
                    [(row["numeral"], row["chord"]) for row in rows],
                    expected,
                )

    def test_diatonic_triads_detect_harmonic_minor_augmented_and_dorian(self):
        app = self.make_app_without_tk()
        harmonic_minor = app.get_diatonic_harmony([69, 71, 72, 74, 76, 77, 80, 81])
        dorian = app.get_diatonic_harmony([62, 64, 65, 67, 69, 71, 72, 74])

        self.assertEqual(
            [(row["numeral"], row["chord"]) for row in harmonic_minor],
            [("i", "Am"), ("ii°", "Bdim"), ("III+", "Caug"), ("iv", "Dm"),
             ("V", "E"), ("VI", "F"), ("vii°", "G#dim")],
        )
        self.assertEqual(
            [(row["numeral"], row["chord"]) for row in dorian],
            [("i", "Dm"), ("ii", "Em"), ("III", "F"), ("IV", "G"),
             ("v", "Am"), ("vi°", "Bdim"), ("VII", "C")],
        )

    def test_diatonic_harmony_excludes_octave_and_marks_non_heptatonic_scales(self):
        app = self.make_app_without_tk()
        pentatonic = app.get_diatonic_harmony([60, 63, 65, 67, 70, 72])
        hexatonic = app.get_diatonic_harmony([60, 62, 64, 66, 68, 70, 72])

        self.assertEqual(len(app.get_diatonic_harmony([60, 62, 64, 65, 67, 69, 71, 72])), 7)
        self.assertEqual(len(pentatonic), 5)
        self.assertEqual(len(hexatonic), 6)
        for rows in (pentatonic, hexatonic):
            self.assertTrue(all(row["role"] is None for row in rows))
            self.assertTrue(all(row["numeral"].isdigit() for row in rows))

    def test_harmonic_implication_rejects_degree_outside_scale(self):
        app = self.make_app_without_tk()

        with self.assertRaises(ValueError):
            app.get_harmonic_implication([0, 2, 4, 5, 7, 9, 11, 12], 7, "C")

    def test_analysis_report_lists_functions_without_duplicate_tonic(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.text_note = Mock()
        app.text_note.get.return_value = "1 2 3 4 5 6 7 8"
        app.text_analisi = Mock()
        app.var_tono_pers = Mock()
        app.var_tono_pers.get.return_value = "C"
        app.var_nome_scala_pers = Mock()
        app.var_nome_scala_pers.get.return_value = "Maggiore"
        app.var_armonia_pers = Mock()
        app.var_armonia_pers.get.return_value = "terze"
        app.var_voci_pers = Mock()
        app.var_voci_pers.get.return_value = 3

        app.analizza_note()

        report = "".join(call.args[1] for call in app.text_analisi.insert.call_args_list)
        self.assertIn("FUNZIONI DIATONICHE", report)
        self.assertIn("tonica", report)
        self.assertIn("sottodominante", report)
        self.assertEqual(report.count("vii°"), 2)
        self.assertNotIn("Grado 8", report)

    def test_analysis_report_preserves_diatonic_flat_spellings(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.text_note = Mock()
        app.text_note.get.return_value = "1 2 3b 4 5 6b 7b 8"
        app.text_analisi = Mock()
        app.var_tono_pers = Mock()
        app.var_tono_pers.get.return_value = "C"
        app.var_nome_scala_pers = Mock()
        app.var_nome_scala_pers.get.return_value = "Minore naturale"
        app.var_armonia_pers = Mock()
        app.var_armonia_pers.get.return_value = "terze"
        app.var_voci_pers = Mock()
        app.var_voci_pers.get.return_value = 3

        app.analizza_note()

        report = "".join(call.args[1] for call in app.text_analisi.insert.call_args_list)
        self.assertIn("III   Eb", report)
        self.assertIn("Eb4, G4, Bb4", report)

    def test_chord_inversions_support_seven_distinct_tones(self):
        app = self.make_app_without_tk()

        inversions = app.get_chord_inversions([60, 62, 64, 65, 67, 69, 71, 72], 60)

        self.assertEqual(len(inversions), 7)
        self.assertTrue(inversions[-1].startswith("VI rivolto:"))

    def test_unknown_scale_reports_chord_quality_implication(self):
        app = self.make_app_without_tk()

        implication = app.get_harmonic_implication([0, 1, 4, 7, 8], 0, "Cdim")
        half_diminished = app.get_chord_quality_implication("Cm7b5")

        self.assertIn("instabile e tesa", implication)
        self.assertIn("instabile e tesa", half_diminished)

    def test_scale_formula_round_trips_every_predefined_scale(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            for name, intervals in app.scale_map.items():
                formula = app.intervals_to_formula(intervals)
                with patch("music_harmonizer.messagebox.showerror") as showerror:
                    self.assertEqual(app.parse_note_input(formula), intervals, name)
                    showerror.assert_not_called()
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_space_starts_or_stops_playback(self):
        app = self.make_app_without_tk()
        app.audio_available = True
        app.play_sequencer = Mock()
        app.ferma_riproduzione = Mock()
        app.sequencer_status = Mock()
        event = SimpleNamespace(widget=Mock())
        event.widget.winfo_class.return_value = "Canvas"

        with patch("music_harmonizer.pygame.mixer.music.get_busy", side_effect=[False, True]):
            self.assertEqual(app.toggle_sequencer_playback(event), "break")
            self.assertEqual(app.toggle_sequencer_playback(event), "break")

        app.play_sequencer.assert_called_once_with()
        app.ferma_riproduzione.assert_called_once_with()

    def test_space_preserves_text_input_and_button_activation(self):
        app = self.make_app_without_tk()
        app.play_sequencer = Mock()
        app.ferma_riproduzione = Mock()
        event = SimpleNamespace(widget=Mock())
        for widget_class in ("TEntry", "Text", "TSpinbox", "TCombobox", "TButton"):
            with self.subTest(widget_class=widget_class):
                event.widget.winfo_class.return_value = widget_class
                self.assertIsNone(app.toggle_sequencer_playback(event))
        app.play_sequencer.assert_not_called()
        app.ferma_riproduzione.assert_not_called()

    def test_sequencer_ui_applies_custom_scale_and_paginates_progression(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            control_tabs = app.sequencer_control_tabs
            tab_ids = control_tabs.tabs()
            self.assertEqual(
                [control_tabs.tab(tab_id, "text") for tab_id in tab_ids],
                [
                    "Impostazioni",
                    "Timing rubato",
                    "Scale in uso",
                    "Output MIDI",
                    "Dinamica Shepard",
                ],
            )
            self.assertEqual(
                app.get_sequencer_midi_output_config(),
                sequencer_midi.DEFAULT_MIDI_OUTPUTS,
            )
            top_level_panes = app.sequencer_sections.panes()
            self.assertIn(str(control_tabs), top_level_panes)
            self.assertIn(str(app.sequencer_progression_page.master), top_level_panes)
            self.assertIn(str(app.sequencer_grid_frame.master), top_level_panes)
            packed_frames = app.sequencer_grid_frame.master.pack_slaves()
            self.assertLess(
                packed_frames.index(app.sequencer_actions_frame),
                packed_frames.index(app.sequencer_grid_frame),
            )
            self.assertEqual(len(app.sequencer_chord_vars), 32)
            self.assertEqual(len(app.sequencer_chord_combos), 4)
            self.assertEqual(app.sequencer_note_duration_var.get(), "1/16")
            self.assertEqual(
                app.sequencer_custom_scale_var.get(), "1 2 3 4 5 6 7"
            )
            self.assertEqual(len(app.sequencer_scale_vars), 4)
            self.assertEqual(
                [len(value.get().split()) for value in app.sequencer_scale_structure_vars],
                [7, 7, 7, 7],
            )
            self.assertTrue(
                all(
                    "personale" not in combo["values"]
                    for combo in app.sequencer_scale_combos
                )
            )
            app.sequencer_scale_var.set("dorica")
            self.assertEqual(
                app.sequencer_custom_scale_var.get(),
                "1 2 3b 4 5 6 7b",
            )
            self.assertEqual(
                app.sequencer_scale_structure_vars[0].get(),
                "1 2 3b 4 5 6 7b",
            )
            app.apply_sequencer_custom_scale()
            self.assertEqual(app.sequencer_scale_var.get(), "dorica")
            self.assertNotIn("personale", app.sequencer_scale_combos[0]["values"])

            app.sequencer_custom_scale_var.set("1 2 3b 4 5 6b 7b")
            app.apply_sequencer_custom_scale()

            self.assertEqual(app.sequencer_scale_var.get(), "personale")
            self.assertEqual(app.sequencer_custom_scale_intervals, [0, 2, 3, 5, 7, 8, 10])
            self.assertEqual(len(app.get_sequencer_scale()), 8)
            self.assertIn("personale", app.sequencer_scale_combos[0]["values"])

            app.change_sequencer_page(1)
            self.assertEqual(app.sequencer_page, 1)
            self.assertEqual(app.sequencer_page_label.cget("text"), "Battute 5–8 / 32")
            for _ in range(6):
                app.change_sequencer_page(1)
            self.assertEqual(app.sequencer_page, 7)
            self.assertEqual(app.sequencer_page_label.cget("text"), "Battute 29–32 / 32")
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_shepard_dynamics_tab_has_controls_and_live_preview(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            tab_ids = app.sequencer_control_tabs.tabs()
            tab_labels = [
                app.sequencer_control_tabs.tab(tab_id, "text")
                for tab_id in tab_ids
            ]
            self.assertIn("Dinamica Shepard", tab_labels)
            self.assertEqual(app.sequencer_shepard_min_velocity_var.get(), 12)
            self.assertEqual(app.sequencer_shepard_max_velocity_var.get(), 120)
            self.assertEqual(app.sequencer_shepard_center_var.get(), 0)
            self.assertEqual(app.sequencer_shepard_spread_var.get(), "1.2")
            self.assertEqual(
                app.sequencer_shepard_min_velocity_spinbox.winfo_class(),
                "TSpinbox",
            )
            self.assertEqual(
                app.sequencer_shepard_direction_combo.winfo_class(),
                "TCombobox",
            )
            self.assertIn("Step 1/16", app.sequencer_shepard_velocity_preview_var.get())

            first_preview = app.sequencer_shepard_velocity_preview_var.get()
            app.sequencer_shepard_max_velocity_var.set(100)
            self.assertNotEqual(
                app.sequencer_shepard_velocity_preview_var.get(),
                first_preview,
            )
            app.sequencer_shepard_preview_step_var.set(12)
            self.assertIn("Step 13/16", app.sequencer_shepard_velocity_preview_var.get())
            app.sequencer_shepard_steps_var.set(8)
            self.assertEqual(app.sequencer_shepard_preview_step_var.get(), 7)
            self.assertIn("Step 8/8", app.sequencer_shepard_velocity_preview_var.get())
            self.assertEqual(
                app.sequencer_shepard_export_button.winfo_class(),
                "TButton",
            )
            app.open_sequencer_shepard_dynamics()
            self.assertEqual(
                app.sequencer_control_tabs.select(),
                str(app.sequencer_shepard_controls_tab),
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_scale_assignments_apply_ranges_and_last_rule_wins(self):
        assignments = music_harmonizer.MusicHarmonizerApp.parse_sequencer_scale_assignments(
            "sc1 1 2 3 4; sc2 4t8 sc0 4",
            32,
        )
        self.assertEqual(
            assignments,
            {1: 1, 2: 1, 3: 1, 4: 0, 5: 2, 6: 2, 7: 2, 8: 2},
        )
        with self.assertRaises(ValueError):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_scale_assignments(
                "sc1 1t33", 32
            )
        with self.assertRaises(ValueError):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_scale_assignments(
                "sc1 1t4 sc2", 32
            )

    def test_sequencer_scale_structures_always_have_seven_degree_slots(self):
        major = music_harmonizer.MusicHarmonizerApp.format_sequencer_scale_degrees(
            [0, 2, 4, 5, 7, 9, 11, 12]
        )
        pentatonic = music_harmonizer.MusicHarmonizerApp.format_sequencer_scale_degrees(
            [0, 2, 4, 7, 9, 12]
        )
        bebop = music_harmonizer.MusicHarmonizerApp.format_sequencer_scale_degrees(
            [0, 2, 4, 5, 7, 9, 10, 11, 12]
        )
        self.assertEqual(major, "1 2 3 4 5 6 7")
        self.assertEqual(pentatonic, "1 2 3 — 5 6 —")
        self.assertEqual(bebop, "1 2 3 4 5 6 7b/7")
        self.assertTrue(all(len(scale.split()) == 7 for scale in (
            major, pentatonic, bebop
        )))

    def test_sequencer_text_chords_use_the_assigned_scale_and_accidentals(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_scale_assignment_id_var.set("sc1")
            app.sequencer_scale_assignment_bars_var.set("1")
            app.add_sequencer_scale_assignment_rule()
            self.assertIn(
                "1: sc1",
                app.sequencer_scale_assignment_preview_var.get(),
            )
            self.assertIn(
                "sc1 · Minore Naturale · 1 2 3b 4 5 6b 7b",
                app.sequencer_scale_assignment_preview_var.get(),
            )
            app.apply_sequencer_scale_assignments()
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(3#)",
            ):
                app.enter_sequencer_text_progression()

            self.assertEqual(app.get_sequencer_scale_name(0), "minore_naturale")
            self.assertIn(
                "sc1 · Minore Naturale · 1 2 3b 4 5 6b 7b",
                app.sequencer_bar_scale_labels[0].cget("text"),
            )
            progression = app.get_sequencer_chord_slots()
            self.assertEqual((progression[0][0][0], progression[0][0][3]), (2, 1))
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                app.get_sequencer_chord_degrees(),
                set(),
                chord_slots=progression,
                bar_scales=[
                    app.get_sequencer_scale(bar)
                    for bar in range(app.sequencer_bars)
                ],
            )
            first_chord = app.sequencer_channel_metadata["Accordi"][0]
            self.assertEqual(first_chord["root_note"], 64)
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_rock_mixolydian_preset_selects_its_mode(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_preset_var.set("Rock mixolidio: I–♭VII–IV–I")
            app.apply_sequencer_harmonic_preset()
            self.assertEqual(app.sequencer_scale_var.get(), "misolidia")
            self.assertEqual(app.get_sequencer_chord_degrees()[:4], [0, 6, 3, 0])
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_cadence_presets_open_the_text_prompt(self):
        expected = [
            "1(1 4 2 5b 1)",
            "1(2 5 5b 1) 2(1)",
            "1(1 6 2 5b) 2(1 4 2 5b)",
            "1(1 4 5 5b 1)",
            "2(2 4# 1)",
            "1(1 6 4# 5) 2(1)",
            "1(1 5# 6 2) 2(5 1)",
            "1(1 2# 3 4 4# 5 5b 1)",
        ]
        self.assertEqual(
            list(music_harmonizer.SEQUENCER_CADENCE_PRESETS.values()),
            expected,
        )

        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            preset_name = "Tritono: ii–V–bII–I"
            app.sequencer_cadence_var.set(preset_name)
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value=None,
            ) as prompt:
                app.enter_sequencer_cadence_preset()

            prompt.assert_called_once()
            self.assertEqual(prompt.call_args.kwargs["initialvalue"], expected[1])
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_applies_harmonic_preset_once_and_preserves_later_bars(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            original_degrees = app.get_sequencer_chord_degrees()
            app.sequencer_preset_var.set("Jazz: ii–V–I")

            app.apply_sequencer_harmonic_preset()

            self.assertEqual(app.get_sequencer_chord_degrees()[:3], [1, 4, 0])
            self.assertEqual(
                app.get_sequencer_chord_degrees()[3:],
                original_degrees[3:],
            )
            self.assertEqual(app.sequencer_page, 0)
            self.assertIn("altre 29 battute non sono state modificate", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_applies_harmonic_preset_at_selected_bar(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            original_degrees = app.get_sequencer_chord_degrees()
            app.sequencer_preset_var.set("Jazz: ii–V–I")
            app.sequencer_preset_start_bar_var.set("10")

            app.apply_sequencer_harmonic_preset_here()

            updated_degrees = app.get_sequencer_chord_degrees()
            self.assertEqual(updated_degrees[9:12], [1, 4, 0])
            self.assertEqual(updated_degrees[:9], original_degrees[:9])
            self.assertEqual(updated_degrees[12:], original_degrees[12:])
            self.assertEqual(app.sequencer_page, 2)
            self.assertEqual(app.sequencer_page_label.cget("text"), "Battute 9–12 / 32")
            self.assertIn("battute 10–12", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_rejects_harmonic_preset_that_will_not_fit_at_selected_bar(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            original_degrees = app.get_sequencer_chord_degrees()
            app.sequencer_preset_var.set("Jazz: ii–V–I–vi")
            app.sequencer_preset_start_bar_var.set("30")

            app.apply_sequencer_harmonic_preset_here()

            self.assertEqual(app.get_sequencer_chord_degrees(), original_degrees)
            self.assertIn("richiede 4 battute", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_rejects_harmonic_preset_incompatible_with_scale(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_scale_var.set("pentatonica_mag")
            original_degrees = app.get_sequencer_chord_degrees()
            app.sequencer_preset_var.set("Jazz: ii–V–I–vi")

            app.apply_sequencer_harmonic_preset()

            self.assertEqual(app.get_sequencer_chord_degrees(), original_degrees)
            self.assertIn("richiede almeno 6 gradi", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_meter_selector_updates_grid_and_keeps_notes_in_their_bars(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_notes.update({(3, 60), (17, 62)})
            app.sequencer_note_lengths.update({(3, 60): 4, (17, 62): 2})
            app.sequencer_time_signature_var.set("3/4")
            app.update_sequencer_time_signature()

            self.assertEqual(app.sequencer_steps_per_bar, 12)
            self.assertEqual(app.sequencer_notes, {(3, 60), (13, 62)})
            self.assertEqual(app.sequencer_note_lengths, {(3, 60): 4, (13, 62): 2})

            app.sequencer_time_signature_var.set("8/16")
            app.update_sequencer_time_signature()
            self.assertEqual(app.sequencer_steps_per_bar, 8)
            self.assertEqual(app.sequencer_notes, {(3, 60), (9, 62)})
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_loop_plays_selected_bar_repeatedly(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_loop_bar_var.set("5")
            app.sequencer_loop_bars_var.set("2")
            with patch.object(app, "ascolta_midi", return_value=True) as play:
                app.loop_sequencer_bar()

            self.assertEqual(app.sequencer_page, 1)
            play.assert_called_once()
            self.assertEqual(play.call_args.kwargs["loops"], -1)
            self.assertEqual(
                [
                    item["bar"]
                    for item in app.sequencer_channel_metadata["Accordi"]
                ],
                [5, 6],
            )
            self.assertIn("battute 5–6", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_octave_control_limits_grid_to_two_octaves(self):
        app = self.make_app_without_tk()
        app.sequencer_octave_var = Mock()
        app.sequencer_octave_var.get.return_value = "5"
        app.sequencer_selected_notes = {(0, 60)}
        app.sequencer_selection_box = (0, 60, 0, 60)

        with patch.object(app, "redraw_sequencer_grid") as redraw:
            app.change_sequencer_octave()

        self.assertEqual(app.sequencer_octave, 5)
        self.assertEqual(app.sequencer_low_note, 72)
        self.assertEqual(app.sequencer_high_note, 95)
        self.assertEqual(app.sequencer_high_note - app.sequencer_low_note + 1, 24)
        self.assertFalse(app.sequencer_selected_notes)
        self.assertIsNone(app.sequencer_selection_box)
        redraw.assert_called_once()

        app.sequencer_octave_var.get.return_value = "-1"
        with patch.object(app, "redraw_sequencer_grid"):
            app.change_sequencer_octave()
        self.assertEqual((app.sequencer_low_note, app.sequencer_high_note), (0, 23))

        app.sequencer_octave_var.get.return_value = "8"
        with patch.object(app, "redraw_sequencer_grid"):
            app.change_sequencer_octave()
        self.assertEqual((app.sequencer_low_note, app.sequencer_high_note), (108, 127))

    def test_sequencer_mouse_selection_copies_and_pastes_notes(self):
        app = self.make_app_without_tk()
        app.sequencer_canvas = Mock()
        app.sequencer_canvas.canvasx.side_effect = lambda value: value
        app.sequencer_canvas.canvasy.side_effect = lambda value: value
        app.sequencer_low_note = 48
        app.sequencer_high_note = 71
        app.sequencer_cell_width = 14
        app.sequencer_cell_height = 22
        app.sequencer_page = 0
        app.sequencer_bars = 32
        app.sequencer_bars_per_page = 4
        app.sequencer_steps_per_bar = 16
        app.sequencer_notes = {(0, 60), (1, 59), (3, 55)}
        app.sequencer_note_lengths = {(0, 60): 4, (1, 59): 0.5, (3, 55): 2}
        app.sequencer_note_duration_var = Mock()
        app.sequencer_note_duration_var.get.return_value = "1/16"
        app.sequencer_selected_notes = set()
        app.sequencer_selection_box = None
        app.sequencer_selection_start = None
        app.sequencer_selection_current = None
        app.sequencer_clipboard = ()
        app.sequencer_paste_armed = False
        app.sequencer_status = Mock()

        def mouse_event(step, pitch):
            return Mock(
                x=44 + step * app.sequencer_cell_width + 7,
                y=(
                    (app.sequencer_high_note - pitch)
                    * app.sequencer_cell_height
                    + 11
                ),
            )

        with patch.object(app, "redraw_sequencer_grid"):
            app.begin_sequencer_mouse_action(mouse_event(0, 60))
            app.drag_sequencer_selection(mouse_event(1, 59))
            app.finish_sequencer_mouse_action(mouse_event(1, 59))
            app.copy_sequencer_notes()
            app.arm_sequencer_paste()
            app.paste_sequencer_notes((4, 62))

        self.assertEqual(app.sequencer_clipboard, ((0, 0, 4), (1, 1, 0.5)))
        self.assertEqual(app.sequencer_notes, {(0, 60), (1, 59), (3, 55), (4, 62), (5, 61)})
        self.assertEqual(app.sequencer_note_lengths[(4, 62)], 4)
        self.assertEqual(app.sequencer_note_lengths[(5, 61)], 0.5)
        self.assertFalse(app.sequencer_paste_armed)

    def test_sequencer_text_copy_paste_copies_notes_and_altered_chords(self):
        app = self.make_app_without_tk()
        app.sequencer_bars = 8
        app.sequencer_bars_per_page = 4
        app.sequencer_steps_per_bar = 16
        app.sequencer_notes = {
            (2, 60), (17, 64), (33, 70), (65, 55), (50, 72), (98, 70),
        }
        app.sequencer_note_lengths = {
            (2, 60): 4, (17, 64): 0.5, (33, 70): 2,
            (50, 72): 1, (98, 70): 8,
        }
        app.sequencer_note_duration_var = Mock()
        app.sequencer_note_duration_var.get.return_value = "1/16"
        app.sequencer_selected_notes = {(50, 72)}
        app.sequencer_paste_armed = True
        app.sequencer_selection_box = (1, 2)
        app.sequencer_selection_start = (1, 60)
        app.sequencer_selection_current = (2, 60)
        app.sequencer_status = Mock()
        app.sequencer_page = 0
        app.sequencer_bar_scales = {1: 1, 2: 2, 3: 3, 5: 2, 8: 3}

        class TestVariable:
            def __init__(self, value):
                self.value = value

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

        app.sequencer_chord_slot_vars = [
            [
                TestVariable(
                    "5b - Gb" if slot == 0 and bar == 0 else
                    "4# - F#" if slot == 0 and bar == 1 else
                    "1 - C" if bar in (1, 2, 3) and slot == 0 else "—"
                )
                for bar in range(app.sequencer_bars)
            ]
            for slot in range(music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        app.sequencer_chord_duration_slot_vars = [
            [
                TestVariable(
                    "1/2" if slot == 0 and bar == 0 else
                    "1/4" if slot == 0 and bar == 1 else "1/1"
                )
                for bar in range(app.sequencer_bars)
            ]
            for slot in range(music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        app.sequencer_chord_pause_slot_vars = [
            [
                TestVariable(
                    "1/16" if slot == 0 and bar == 1 else "Nessuna"
                )
                for bar in range(app.sequencer_bars)
            ]
            for slot in range(music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR)
        ]
        app.render_sequencer_progression_page = Mock()
        app.refresh_sequencer_chords = Mock()
        app.validate_sequencer_chord_timing = Mock()

        self.assertEqual(
            app.parse_sequencer_copy_paste_command("c1t2 v3t4", 8),
            ((1, 2), (3, 4)),
        )
        self.assertEqual(
            app.parse_sequencer_copy_paste_command("c1t2 v2t4", 8),
            ((1, 2), (2, 4)),
        )
        app.copy_paste_sequencer_bars((1, 2), (2, 4))

        self.assertEqual(
            app.sequencer_bar_scales,
            {1: 1, 2: 1, 3: 2, 4: 1, 5: 2, 8: 3},
        )
        self.assertEqual(
            app.sequencer_notes,
            {(2, 60), (18, 60), (33, 64), (50, 60), (65, 55), (98, 70)},
        )
        self.assertEqual(app.sequencer_note_lengths[(18, 60)], 4)
        self.assertEqual(app.sequencer_note_lengths[(33, 64)], 0.5)
        self.assertNotIn((50, 72), app.sequencer_note_lengths)
        self.assertEqual(
            app.sequencer_chord_slot_vars[0][1].get(), "5b - Gb"
        )
        self.assertEqual(
            app.sequencer_chord_slot_vars[0][2].get(), "4# - F#"
        )
        self.assertEqual(
            app.sequencer_chord_slot_vars[0][3].get(), "5b - Gb"
        )
        self.assertEqual(app.sequencer_chord_duration_slot_vars[0][3].get(), "1/2")
        self.assertEqual(app.sequencer_chord_pause_slot_vars[0][2].get(), "1/16")
        self.assertEqual(app.sequencer_selected_notes, {(18, 60), (33, 64), (50, 60)})
        self.assertFalse(app.sequencer_paste_armed)
        self.assertIsNone(app.sequencer_selection_box)
        self.assertIsNone(app.sequencer_selection_start)
        self.assertIsNone(app.sequencer_selection_current)
        self.assertEqual(app.sequencer_page, 0)
        app.render_sequencer_progression_page.assert_called_once()
        app.refresh_sequencer_chords.assert_called_once()
        app.validate_sequencer_chord_timing.assert_called_once()

        app.copy_paste_sequencer_bars((1, 2), (7, 7))
        self.assertIn((98, 60), app.sequencer_notes)
        self.assertNotIn((98, 70), app.sequencer_notes)
        self.assertEqual(app.sequencer_chord_slot_vars[0][6].get(), "5b - Gb")
        self.assertEqual(app.sequencer_bar_scales[7], 1)
        app.copy_paste_sequencer_bars((6, 6), (8, 8))
        self.assertNotIn(8, app.sequencer_bar_scales)
        with self.assertRaises(ValueError):
            app.parse_sequencer_copy_paste_command("c0t2 v3t4", 8)
        with self.assertRaises(ValueError):
            app.parse_sequencer_copy_paste_command("c1t2", 8)

        single_bar_ranges = app.parse_sequencer_copy_paste_command("c1 v2", 8)
        self.assertEqual(single_bar_ranges, ((1, 1), (2, 2)))
        app.sequencer_notes = {
            note for note in app.sequencer_notes if not 16 <= note[0] < 32
        }
        app.sequencer_note_lengths = {
            note: length
            for note, length in app.sequencer_note_lengths.items()
            if not 16 <= note[0] < 32
        }
        app.sequencer_chord_slot_vars[0][1].set("—")
        app.sequencer_bar_scales.pop(2, None)
        app.copy_paste_sequencer_bars(*single_bar_ranges)
        self.assertIn((18, 60), app.sequencer_notes)
        self.assertEqual(app.sequencer_chord_slot_vars[0][1].get(), "5b - Gb")
        self.assertEqual(app.sequencer_bar_scales[2], 1)

    def test_note_parser_rejects_malformed_or_out_of_order_input(self):
        app = self.make_app_without_tk()

        with patch("music_harmonizer.messagebox.showerror") as showerror:
            self.assertIsNone(app.parse_note_input("1 2x 3"))
            self.assertIsNone(app.parse_note_input("1 8 7"))
            self.assertIsNone(app.parse_note_input("1 2 2"))
            showerror.assert_called()

        self.assertEqual(app.parse_note_input("1 2 3"), [0, 2, 4])
        self.assertEqual(app.parse_note_input("1 2 3 4 5 6 7 8"), [0, 2, 4, 5, 7, 9, 11, 12])

    def test_chord_builder_rejects_invalid_voice_count(self):
        app = self.make_app_without_tk()

        for voices in (0, 9):
            with self.subTest(voices=voices):
                with self.assertRaises(ValueError):
                    app.build_chord_notes(60, "terze", voices, [60, 62, 64, 65, 67, 69, 71, 72])

    def test_open_voicing_raises_thirds_and_tensions_without_midi_wrap(self):
        app = self.make_app_without_tk()
        scale = [60, 62, 64, 65, 67, 69, 71, 72]

        close = app.build_chord_notes(60, "terze", 3, scale)
        opened = app.build_chord_notes(
            60, "terze", 3, scale, open_voicing=True
        )
        self.assertEqual(close, [60, 64, 67])
        self.assertEqual(opened, [60, 76, 67])

        fallback_close = app.build_chord_notes(60, "terze", 3, scale=None)
        fallback_open = app.build_chord_notes(
            60, "terze", 3, scale=None, open_voicing=True
        )
        self.assertEqual(fallback_open, [60, 76, 68])
        self.assertEqual(fallback_close, [60, 64, 68])

        near_ceiling_scale = [120, 122, 124, 125, 127, 129, 131, 132]
        near_ceiling = app.build_chord_notes(
            120, "terze", 3, near_ceiling_scale, open_voicing=True
        )
        self.assertEqual(near_ceiling, [120, 124, 127])
        self.assertTrue(all(0 <= note <= 127 for note in near_ceiling))

        transposed_to_limit = app.build_chord_notes(
            111,
            "terze",
            3,
            [111, 113, 115, 116, 118, 120, 122, 123],
            open_voicing=True,
        )
        self.assertEqual(transposed_to_limit, [111, 127, 118])
        self.assertTrue(all(0 <= note <= 127 for note in transposed_to_limit))

    def test_midi_generation_rejects_invalid_options(self):
        app = self.make_app_without_tk()
        app.TPB = 480
        app._temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-test-")
        try:
            with patch("music_harmonizer.messagebox.showerror") as showerror:
                self.assertIsNone(app.genera_midi("C", [60], "test", 0, "terze"))
                self.assertIsNone(app.genera_midi("C", [60], "test", 90, "terze", voices=0))
                self.assertEqual(showerror.call_count, 2)
        finally:
            app._temp_directory.cleanup()

    def test_custom_playback_status_does_not_claim_failed_playback(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.root = Mock()
        app.text_note = Mock()
        app.text_note.get.return_value = "1 2 3 4 5 6 7 8"
        app.label_status_pers = Mock()
        app.var_bpm_pers = Mock()
        app.var_bpm_pers.get.return_value = "90"
        app.var_tono_pers = Mock()
        app.var_tono_pers.get.return_value = "C"
        app.var_nome_scala_pers = Mock()
        app.var_nome_scala_pers.get.return_value = "Test"
        app.var_armonia_pers = Mock()
        app.var_armonia_pers.get.return_value = "terze"
        app.var_voci_pers = Mock()
        app.var_voci_pers.get.return_value = 2
        app.genera_midi = Mock(return_value="test.mid")
        app.ascolta_midi = Mock(return_value=False)

        app.genera_e_ascolta_note()

        status = app.label_status_pers.config.call_args.kwargs["text"]
        self.assertIn("riproduzione non avviata", status)
        self.assertNotIn("Riproducendo", status)

    def test_unavailable_audio_reports_playback_failure(self):
        app = self.make_app_without_tk()
        app.audio_available = False
        app.audio_error = "audio unavailable"
        with tempfile.NamedTemporaryFile(suffix=".mid") as midi_file:
            with patch("music_harmonizer.messagebox.showinfo"):
                self.assertFalse(app.ascolta_midi(midi_file.name))

    def test_predefined_scale_loader_reports_success(self):
        app = self.make_app_without_tk()
        app.text_note = Mock()
        app.var_tono_pers = Mock()
        app.var_nome_scala_pers = Mock()
        app.var_bpm_pers = Mock()
        app.var_armonia_pers = Mock()
        app.var_voci_pers = Mock()

        self.assertTrue(app.carica_su_personalizzata([0, 2, 4, 5, 7, 9, 11, 12], "C", "maggiore", 90, "terze", 2))
        app.text_note.insert.assert_called_once_with(tk.END, "1 2 3 4 5 6 7 8")

    def test_sequencer_exports_chords_and_melody_on_separate_tracks(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            {(0, 72), (17, 74)},
        )

        self.assertEqual(len(midi.tracks), 3)
        chord_events = [message for message in midi.tracks[1] if message.type in ("note_on", "note_off")]
        melody_events = [message for message in midi.tracks[2] if message.type in ("note_on", "note_off")]
        self.assertEqual(sum(message.type == "note_on" for message in chord_events), 12)
        self.assertEqual(sum(message.type == "note_off" for message in chord_events), 12)
        self.assertEqual(sum(message.type == "note_on" for message in melody_events), 2)
        self.assertEqual(sum(message.type == "note_off" for message in melody_events), 2)

        melody_start_ticks = []
        absolute_tick = 0
        for message in midi.tracks[2]:
            absolute_tick += message.time
            if message.type == "note_on":
                melody_start_ticks.append(absolute_tick)
        melody_metadata = app.sequencer_channel_metadata["Melodia"]
        expected_starts = [
            item["step"] * (app.TPB // 4) + item["shift_ticks"]
            for item in melody_metadata
        ]
        self.assertEqual(melody_start_ticks, sorted(expected_starts))
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "sequencer.mid")
            midi.save(path)
            saved_midi = music_harmonizer.MidiFile(path)
            self.assertEqual(len(saved_midi.tracks), 3)
            self.assertEqual(saved_midi.ticks_per_beat, 480)

    def test_sequencer_midi_output_resolves_roles_and_fallback(self):
        outputs = sequencer_midi.DEFAULT_MIDI_OUTPUTS
        expected = (
            (21, "Basso", 1, 33),
            (60, "Chitarra", 2, 27),
            (72, "Fiati", 3, 56),
            (84, "Archi", 4, 40),
            (127, "Chitarra", 2, 27),
        )
        for note, expected_role, expected_channel, expected_program in expected:
            with self.subTest(note=note):
                role, output = sequencer_midi.resolve_midi_output(note, outputs)
                self.assertEqual(role, expected_role)
                self.assertEqual(output.channel, expected_channel)
                self.assertEqual(output.program, expected_program)

        chord_role, chord_output = sequencer_midi.resolve_midi_output(
            21, outputs, role="Accordi"
        )
        self.assertEqual(chord_role, "Accordi")
        self.assertEqual(chord_output.channel, 0)
        self.assertEqual(len({output.channel for output in outputs.values()}), 5)
        self.assertNotIn(9, {output.channel for output in outputs.values()})
        with self.assertRaisesRegex(ValueError, "0 e 127"):
            sequencer_midi.resolve_midi_output(128, outputs)

        invalid_outputs = dict(outputs)
        invalid_outputs["Fiati"] = sequencer_midi.MidiOutputConfig(
            channel=9,
            program=56,
            octave_min=5,
            octave_max=5,
        )
        with self.assertRaisesRegex(ValueError, "escluso il 10"):
            sequencer_midi.validate_midi_output_config(invalid_outputs)

    def test_general_midi_instrument_map_supports_lookup_and_formatting(self):
        self.assertEqual(len(sequencer_midi.GENERAL_MIDI_INSTRUMENTS), 128)
        self.assertEqual(len(set(sequencer_midi.GENERAL_MIDI_INSTRUMENTS)), 128)
        self.assertEqual(len(sequencer_midi.GENERAL_MIDI_PROGRAMS), 128)
        for program in range(128):
            with self.subTest(program=program):
                instrument = sequencer_midi.get_general_midi_instrument_name(
                    program
                )
                self.assertEqual(
                    sequencer_midi.get_general_midi_program(instrument),
                    program,
                )
                self.assertEqual(
                    sequencer_midi.get_general_midi_program(
                        sequencer_midi.format_general_midi_program(program)
                    ),
                    program,
                )
        self.assertEqual(
            sequencer_midi.get_general_midi_program("Acoustic Grand Piano"),
            0,
        )
        self.assertEqual(
            sequencer_midi.get_general_midi_program("127 - Gunshot"),
            127,
        )
        self.assertEqual(
            sequencer_midi.get_general_midi_instrument_name(73),
            "Flute",
        )
        self.assertEqual(
            sequencer_midi.format_general_midi_program(40),
            "40 - Violin",
        )
        self.assertEqual(
            sequencer_midi.get_general_midi_program(
                sequencer_midi.format_general_midi_program(56)
            ),
            56,
        )
        with self.assertRaisesRegex(ValueError, "0 e 127"):
            sequencer_midi.validate_general_midi_program(128)
        with self.assertRaises(ValueError):
            sequencer_midi.get_general_midi_program("Not a GM instrument")

    def test_sequencer_output_midi_selects_instrument_per_role(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            selections = {
                "Accordi": 40,
                "Basso": 32,
                "Chitarra": 24,
                "Fiati": 73,
                "Archi": 48,
            }
            for role, program in selections.items():
                app.sequencer_midi_output_vars[role]["program"].set(
                    sequencer_midi.format_general_midi_program(program)
                )
            config = app.get_sequencer_midi_output_config()
            self.assertEqual(
                {role: output.program for role, output in config.items()},
                selections,
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_midi_uses_role_programs_and_balanced_channels(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        selected_programs = {
            "Accordi": 40,
            "Basso": 32,
            "Chitarra": 24,
            "Fiati": 73,
            "Archi": 48,
        }
        selected_outputs = {
            role: sequencer_midi.MidiOutputConfig(
                channel=output.channel,
                program=selected_programs[role],
                octave_min=output.octave_min,
                octave_max=output.octave_max,
            )
            for role, output in sequencer_midi.DEFAULT_MIDI_OUTPUTS.items()
        }
        melody_notes = {
            (0, 21),
            (1, 60),
            (2, 72),
            (3, 84),
            (4, 127),
        }

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            melody_notes,
            midi_output_config=selected_outputs,
        )

        chord_programs = [
            message
            for message in midi.tracks[1]
            if message.type == "program_change"
        ]
        self.assertEqual(
            [(message.channel, message.program) for message in chord_programs],
            [(0, selected_programs["Accordi"])],
        )
        melody_programs = [
            message
            for message in midi.tracks[2]
            if message.type == "program_change"
        ]
        self.assertEqual(
            {message.channel: message.program for message in melody_programs},
            {
                selected_outputs[role].channel: selected_programs[role]
                for role in ("Basso", "Chitarra", "Fiati", "Archi")
            },
        )

        chord_events = [
            message
            for message in midi.tracks[1]
            if message.type in ("note_on", "note_off")
        ]
        self.assertTrue(all(message.channel == 0 for message in chord_events))
        expected_channels = {21: 1, 60: 2, 72: 3, 84: 4, 127: 2}
        melody_events = [
            message
            for message in midi.tracks[2]
            if message.type in ("note_on", "note_off")
        ]
        for pitch, channel in expected_channels.items():
            matching_events = [
                message
                for message in melody_events
                if message.note == pitch and message.channel == channel
            ]
            self.assertEqual(
                [message.type for message in matching_events].count("note_on"),
                1,
            )
            self.assertEqual(
                [message.type for message in matching_events].count("note_off"),
                1,
            )

    def test_phase_alignment_metadata_uses_a4_reference_and_integer_cycles(self):
        app = self.make_app_without_tk()

        a4 = app.get_phase_alignment_metadata(69, 100)
        c4 = app.get_phase_alignment_metadata(60, 100)

        self.assertEqual(a4["frequency_hz"], 440.0)
        self.assertEqual(a4["cycles_per_quarter"], 264)
        self.assertEqual(a4["gate_ms"], 2400.0)
        self.assertEqual(a4["shift_ms"], 0.0)
        self.assertEqual(c4["cycles_per_quarter"], 156)
        self.assertAlmostEqual(c4["gate_ms"] + c4["shift_ms"], 2400.0)
        self.assertEqual(c4["cycles"], c4["cycles_per_quarter"] * 4)

    def test_sequencer_rubato_sets_tonic_bpm_and_scales_chord_and_melody(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        try:
            with patch(
                "music_harmonizer.pygame.mixer.init",
                side_effect=Exception("audio unavailable"),
            ):
                app = music_harmonizer.MusicHarmonizerApp(root)
            app.sequencer_key_var.set("A")
            app.sequencer_rubato_target_var.set("1/4")
            app.sequencer_rubato_degrees_var.set("5")
            app.apply_sequencer_rubato()

            self.assertEqual(app.sequencer_bpm_var.get(), "100.3")
            app.sequencer_key_var.set("C")
            app.apply_sequencer_rubato()
            self.assertEqual(
                float(app.sequencer_bpm_var.get()),
                round(
                    pitch_timing.calculate_pitch_timing(midi_note=60)["bpm"],
                    2,
                ),
            )
            scale = app.get_sequencer_scale()
            self.assertEqual(app.get_sequencer_rubato_factor(60, scale), 1.0)
            self.assertAlmostEqual(app.get_sequencer_rubato_factor(64, scale), 0.5)
            self.assertEqual(app.get_sequencer_rubato_factor(67, scale), 0.25)

            app.build_sequencer_midi(
                "C",
                "maggiore",
                float(app.sequencer_bpm_var.get()),
                app.get_sequencer_chord_degrees(),
                {(0, 60), (4, 64), (8, 67)},
                note_value="1/4",
            )
            chord_durations = {
                item["pitch"]: item["duration_beats"]
                for item in app.sequencer_channel_metadata["Accordi"][0][
                    "pitch_metadata"
                ]
            }
            self.assertEqual(chord_durations[60], 4.0)
            self.assertEqual(chord_durations[64], 2.0)
            self.assertEqual(chord_durations[67], 1.0)
            melody_durations = {
                item["note"]: item["duration_steps"]
                for item in app.sequencer_channel_metadata["Melodia"]
                if item["bar"] == 1
            }
            self.assertEqual(melody_durations, {60: 4.0, 64: 2.0, 67: 1.0})
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_sequencer_applies_phase_gate_and_configurable_chord_voicing(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            armonia="quarte",
            voices=5,
        )

        metadata = app.sequencer_channel_metadata["Accordi"][0]
        self.assertEqual(metadata["root_note"], 60)
        self.assertEqual(metadata["cycles_per_quarter"], 156)
        self.assertEqual(metadata["cycles"], 627)
        self.assertGreater(metadata["shift_ms"], 0)
        self.assertEqual(len(app.sequencer_channel_metadata["Accordi"]), 4)
        self.assertEqual(app.sequencer_channel_metadata["Melodia"], [])

        track_events = list(self._absolute_events(midi.tracks[1]))
        events = [
            message for _, message in track_events
            if message.type in ("note_on", "note_off")
        ]
        self.assertEqual(sum(message.type == "note_on" for message in events), 20)
        first_note_on_tick = next(
            tick
            for tick, message in track_events
            if message.type == "note_on"
        )
        self.assertEqual(
            first_note_on_tick, metadata["chord_start_shift_ticks"]
        )
        first_note_off_tick = next(
            tick
            for tick, message in track_events
            if message.type == "note_off" and message.note == metadata["root_note"]
        )
        root_pitch_metadata = next(
            item
            for item in metadata["pitch_metadata"]
            if item["pitch"] == metadata["root_note"]
        )
        self.assertEqual(
            first_note_off_tick - first_note_on_tick,
            root_pitch_metadata["gate_ticks"],
        )
        self.assertLessEqual(first_note_off_tick, app.TPB * 4)
        chord_text = next(
            (tick, message.text)
            for tick, message in track_events
            if message.type == "text"
        )
        self.assertEqual(chord_text[0], first_note_on_tick)
        self.assertEqual(chord_text[1], metadata["text"])
        self.assertIn("I Grado - C", chord_text[1])
        self.assertTrue(chord_text[1].endswith("(Quarte)"))
        self.assertEqual(
            first_note_off_tick - first_note_on_tick,
            metadata["gate_ticks"],
        )
        self.assertEqual(
            next(message.name for message in midi.tracks[1] if message.type == "track_name"),
            "Accordi",
        )
        self.assertEqual(
            next(message.name for message in midi.tracks[2] if message.type == "track_name"),
            "Melodia",
        )
        first_chord_pitches = [
            message.note
            for tick, message in track_events
            if tick == first_note_on_tick and message.type == "note_on"
        ]
        label_from_midi_pitches = app.get_chord_label(
            first_chord_pitches,
            root=metadata["root_note"],
        )
        self.assertEqual(metadata["name"], label_from_midi_pitches)
        self.assertEqual(
            chord_text[1],
            f"I Grado - {label_from_midi_pitches} (Quarte)",
        )

    def test_open_voicing_midi_timing_metadata_and_roundtrip(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            open_voicing=True,
        )
        chord_metadata = app.sequencer_channel_metadata["Accordi"][0]
        pitch_metadata = next(
            item
            for item in chord_metadata["pitch_metadata"]
            if item["transposed"]
        )
        self.assertEqual(pitch_metadata["pitch"], 76)
        self.assertEqual(pitch_metadata["source_pitch"], 64)
        self.assertTrue(pitch_metadata["open_voicing"])
        self.assertEqual(
            pitch_metadata["frequency_hz"],
            440.0 * 2 ** ((64 - 69) / 12) * 2,
        )
        self.assertEqual(
            pitch_metadata["duration_ticks"],
            max(1, chord_metadata["duration_ticks"] // 2),
        )
        expected_timing = app.get_note_phase_alignment_metadata(
            76,
            100,
            pitch_metadata["duration_ticks"] / app.TPB,
        )
        expected_gate = round(
            expected_timing["gate_ms"]
            / expected_timing["quarter_ms"]
            * app.TPB
        )
        self.assertEqual(pitch_metadata["gate_ticks"], expected_gate)
        root_pitch_metadata = next(
            item
            for item in chord_metadata["pitch_metadata"]
            if item["pitch"] == 60
        )
        self.assertEqual(root_pitch_metadata["cycles"], 627)
        for item in chord_metadata["pitch_metadata"]:
            timing = app.get_note_phase_alignment_metadata(
                item["pitch"],
                100,
                item["duration_ticks"] / app.TPB,
            )
            self.assertEqual(item["cycles"], timing["cycles"])
            self.assertAlmostEqual(item["gate_ms"], timing["gate_ms"])
            self.assertEqual(
                item["shift_ticks"] + item["gate_ticks"],
                item["duration_ticks"],
            )
        self.assertTrue({
                "open_voicing",
                "transposed",
                "frequency_hz",
                "cycles",
                "duration_ticks",
                "gate_ticks",
                "shift_ticks",
            } <= pitch_metadata.keys())

        chord_events = list(self._absolute_events(midi.tracks[1]))
        note_on_ticks = {
            tick
            for tick, message in chord_events
            if message.type == "note_on"
        }
        text_ticks = {
            tick for tick, message in chord_events if message.type == "text"
        }
        self.assertEqual(len(note_on_ticks), 4)
        self.assertEqual(len(text_ticks), 4)
        self.assertEqual(min(text_ticks), min(note_on_ticks))
        first_chord_start = min(note_on_ticks)
        first_chord_note_on_ticks = {
            tick
            for tick, message in chord_events
            if tick == first_chord_start and message.type == "note_on"
        }
        self.assertEqual(first_chord_note_on_ticks, {first_chord_start})
        first_chord_pitches = {
            message.note
            for tick, message in chord_events
            if tick == first_chord_start and message.type == "note_on"
        }
        self.assertEqual(first_chord_pitches, {60, 67, 76})
        opened_note_off_tick = next(
            tick
            for tick, message in chord_events
            if message.type == "note_off" and message.note == 76
        )
        self.assertEqual(
            opened_note_off_tick - first_chord_start,
            pitch_metadata["gate_ticks"],
        )
        text_event = next(
            (tick, message.text)
            for tick, message in chord_events
            if message.type == "text"
        )
        self.assertEqual(text_event[0], first_chord_start)
        self.assertEqual(text_event[1], chord_metadata["text"])

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "open-voicing.mid")
            midi.save(path)
            loaded = music_harmonizer.MidiFile(path)
            loaded_events = list(self._absolute_events(loaded.tracks[1]))
            loaded_text = next(
                (tick, message.text)
                for tick, message in loaded_events
                if message.type == "text"
            )
            loaded_notes = {
                (tick, message.note)
                for tick, message in loaded_events
                if message.type == "note_on"
            }
            self.assertEqual(loaded_text, text_event)
            self.assertIn((first_chord_start, 76), loaded_notes)

    def test_open_voicing_midi_label_uses_add13_without_third(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {}
        app.sequencer_custom_scale_intervals = [0, 2, 9, 10, 11, 12]

        midi = app.build_sequencer_midi(
            "C",
            "personale",
            100,
            [0, 0, 0, 0],
            set(),
            open_voicing=True,
        )
        metadata = app.sequencer_channel_metadata["Accordi"][0]
        self.assertIn("add13", metadata["name"])
        self.assertNotIn("add6", metadata["name"])
        self.assertEqual(metadata["name"], "Cno3(add13)")

        first_start = min(
            tick
            for tick, message in self._absolute_events(midi.tracks[1])
            if message.type == "note_on"
        )
        first_chord_notes = [
            message.note
            for tick, message in self._absolute_events(midi.tracks[1])
            if tick == first_start and message.type == "note_on"
        ]
        self.assertEqual(
            metadata["name"],
            app.get_chord_label(
                first_chord_notes,
                root=metadata["root_note"],
                open_voicing=True,
            ),
        )

    def test_chord_duration_and_preceding_pause_are_applied_to_midi_timing(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        durations = ["1/2", "1/1", "1/1", "1/2"]
        pauses = ["1/8", "Nessuna", "Nessuna", "Nessuna"]

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            chord_durations=durations,
            chord_pauses=pauses,
        )

        metadata = app.sequencer_channel_metadata["Accordi"][0]
        events = list(self._absolute_events(midi.tracks[1]))
        note_on_tick = next(tick for tick, message in events if message.type == "note_on")
        note_off_tick = next(
            tick
            for tick, message in events
            if message.type == "note_off" and message.note == metadata["root_note"]
        )
        self.assertEqual(metadata["duration_beats"], 2.0)
        self.assertEqual(metadata["pause_beats"], 0.5)
        self.assertEqual(metadata["duration_ticks"], 2 * app.TPB)
        self.assertEqual(metadata["pause_ticks"], app.TPB // 2)
        self.assertEqual(
            note_on_tick,
            metadata["pause_ticks"] + metadata["chord_start_shift_ticks"],
        )
        self.assertEqual(metadata["shift_ticks"], metadata["micro_shift_ticks"])
        self.assertEqual(metadata["start_offset_ticks"], note_on_tick)
        self.assertGreaterEqual(note_on_tick, metadata["pause_ticks"])
        self.assertEqual(note_off_tick - note_on_tick, metadata["gate_ticks"])
        self.assertEqual(
            sum(message.time for message in midi.tracks[1]),
            app.sequencer_bars * app.TPB * 4,
        )

    def test_sixteenth_chord_timing_is_applied_to_midi(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            chord_durations=["3/16", "1/1", "1/1", "1/1"],
            chord_pauses=["1/16", "Nessuna", "Nessuna", "Nessuna"],
        )

        metadata = app.sequencer_channel_metadata["Accordi"][0]
        self.assertEqual(metadata["duration_beats"], 0.75)
        self.assertEqual(metadata["pause_beats"], 0.25)
        self.assertEqual(metadata["duration_ticks"], 360)
        self.assertEqual(metadata["pause_ticks"], 120)
        with self.assertRaisesRegex(ValueError, "incrementi di 1/16"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3],
                set(),
                chord_durations=["1/32", "1/1", "1/1", "1/1"],
            )

    def test_chord_timing_rejects_overlong_combinations_and_missing_bars(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        with self.assertRaisesRegex(ValueError, "Battuta 1"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3],
                set(),
                chord_durations=["1/1", "1/1", "1/1", "1/1"],
                chord_pauses=["1/8", "Nessuna", "Nessuna", "Nessuna"],
            )
        with self.assertRaisesRegex(ValueError, "per ogni battuta"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3],
                set(),
                chord_durations=["1/2"],
            )

    def test_sequencer_midi_exports_four_chords_with_individual_timing(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        chord_slots = [
            [
                (0, "1/4", "Nessuna"),
                (2, "3/16", "1/16"),
                (4, "1/4", "Nessuna"),
                (3, "3/16", "1/16"),
            ],
            [(4, "1/1", "Nessuna"), None, None, None],
            [(5, "1/1", "Nessuna"), None, None, None],
            [(3, "1/1", "Nessuna"), None, None, None],
        ]

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            chord_slots=chord_slots,
        )

        metadata = app.sequencer_channel_metadata["Accordi"]
        first_bar = [item for item in metadata if item["bar"] == 1]
        self.assertEqual([item["slot"] for item in first_bar], [1, 2, 3, 4])
        self.assertEqual(len(metadata), 7)
        cursor = 0
        for item in first_bar:
            self.assertEqual(
                item["start_offset_ticks"],
                cursor
                + item["pause_ticks"]
                + item["chord_start_shift_ticks"],
            )
            cursor += item["pause_ticks"] + item["duration_ticks"]
        self.assertEqual(cursor, app.TPB * 4)

        events = list(self._absolute_events(midi.tracks[1]))
        chord_text_ticks = [
            tick for tick, message in events if message.type == "text"
        ]
        self.assertEqual(
            chord_text_ticks[:4],
            [item["start_offset_ticks"] for item in first_bar],
        )
        self.assertEqual(
            sum(message.type == "note_on" for _, message in events),
            21,
        )

    def test_sequencer_midi_exports_eight_chords_in_one_bar(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        chord_slots = [
            [(slot % 7, "1/16", "Nessuna") for slot in range(8)],
            [(4, "1/1", "Nessuna")] + [None] * 7,
            [(5, "1/1", "Nessuna")] + [None] * 7,
            [(3, "1/1", "Nessuna")] + [None] * 7,
        ]

        app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            chord_slots=chord_slots,
        )

        first_bar = [
            item
            for item in app.sequencer_channel_metadata["Accordi"]
            if item["bar"] == 1
        ]
        self.assertEqual(len(first_bar), 8)
        self.assertEqual([item["slot"] for item in first_bar], list(range(1, 9)))
        self.assertEqual([item["duration_ticks"] for item in first_bar], [120] * 8)
        self.assertEqual(sum(item["duration_ticks"] for item in first_bar), 960)

    def test_sequencer_midi_rejects_overlong_multi_chord_bar(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        chord_slots = [
            [
                (0, "1/2", "Nessuna"),
                (2, "1/2", "Nessuna"),
                (4, "1/16", "Nessuna"),
                None,
            ],
            [(4, "1/1", "Nessuna"), None, None, None],
            [(5, "1/1", "Nessuna"), None, None, None],
            [(3, "1/1", "Nessuna"), None, None, None],
        ]

        with self.assertRaisesRegex(ValueError, "Battuta 1, accordo 3"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3],
                set(),
                chord_slots=chord_slots,
            )

    def test_whole_bar_chord_duration_matches_non_four_four_meter(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 12
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        chord_slots = [
            [(0, "1/1", "Nessuna"), None, None, None],
            [(4, "1/1", "Nessuna"), None, None, None],
            [(5, "1/1", "Nessuna"), None, None, None],
            [(3, "1/1", "Nessuna"), None, None, None],
        ]

        app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            time_signature=(3, 4),
            chord_slots=chord_slots,
        )

        self.assertEqual(
            app.sequencer_channel_metadata["Accordi"][0]["duration_ticks"],
            app.TPB * 3,
        )

    def test_sequencer_loop_includes_all_chords_in_selected_bar(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        chord_slots = [
            [(0, "1/1", "Nessuna"), None, None, None],
            [(1, "1/2", "Nessuna"), (4, "1/2", "Nessuna"), None, None],
            [(5, "1/1", "Nessuna"), None, None, None],
            [(3, "1/1", "Nessuna"), None, None, None],
        ]

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            set(),
            loop_bar=2,
            chord_slots=chord_slots,
        )

        metadata = app.sequencer_channel_metadata["Accordi"]
        self.assertEqual([item["bar"] for item in metadata], [2, 2])
        self.assertEqual([item["slot"] for item in metadata], [1, 2])
        self.assertEqual(
            sum(message.time for message in midi.tracks[1]),
            app.TPB * 4,
        )

    def test_sequencer_text_progression_distributes_bar_in_sixteenth_steps(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value=(
                    "1(1 2 3 4 5 6 7 1) 2(5 6) 8(4 3 4) 9()"
                ),
            ):
                app.enter_sequencer_text_progression()

            progression = app.get_sequencer_chord_slots()
            self.assertEqual(
                [slot[0] for slot in progression[0][:8]],
                [0, 1, 2, 3, 4, 5, 6, 0],
            )
            self.assertEqual(
                [slot[1] for slot in progression[0][:8]],
                ["1/8"] * 8,
            )
            self.assertTrue(all(slot is None for slot in progression[0][8:]))
            self.assertEqual(
                [
                    combo.get().split(" - ", 1)[0]
                    for combo in (
                        app.sequencer_chord_slot_combos[slot][0]
                        for slot in range(8)
                    )
                ],
                ["1", "2", "3", "4", "5", "6", "7", "1"],
            )
            for slot in range(8):
                self.assertTrue(
                    app.sequencer_chord_timeline_canvas.find_withtag(
                        f"chord_slot_0_{slot}"
                    )
                )
            self.assertEqual(
                [slot[0] for slot in progression[1][:2]],
                [4, 5],
            )
            self.assertEqual(
                [slot[1] for slot in progression[1][:2]],
                ["1/2", "1/2"],
            )
            self.assertEqual(
                [slot[0] for slot in progression[7][:3]],
                [3, 2, 3],
            )
            self.assertEqual(
                [slot[1] for slot in progression[7][:3]],
                ["3/8", "5/16", "5/16"],
            )
            self.assertTrue(all(slot is None for slot in progression[8]))
            self.assertEqual(
                [slot[0] for slot in progression[2] if slot is not None],
                [5],
            )

            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                app.get_sequencer_chord_degrees(),
                set(),
                chord_slots=progression,
            )
            self.assertFalse(
                any(
                    item["bar"] == 9
                    for item in app.sequencer_channel_metadata["Accordi"]
                )
            )
            self.assertEqual(
                len(
                    [
                        item
                        for item in app.sequencer_channel_metadata["Accordi"]
                        if item["bar"] == 1
                    ]
                ),
                8,
            )
            self.assertIn("Importati 13 accordi in 4 battute", app.sequencer_status.cget("text"))
            all_bars = " ".join(
                f"{bar} (1)" for bar in range(1, app.sequencer_bars + 1)
            )
            self.assertEqual(
                len(app.parse_sequencer_text_progression(all_bars)),
                app.sequencer_bars,
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_cadence_altered_notes_use_saturated_green_per_page(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_cadence_var.set("Approccio cromatico misto: # e b")
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(1 2# 3 4 4# 5 5b 1)",
            ):
                app.enter_sequencer_cadence_preset()
            app.sequencer_notes.update({(0, 66), (1, 67)})
            app.sequencer_note_lengths.update({(0, 66): 1, (1, 67): 1})
            app.redraw_sequencer_grid()

            def note_color(step, pitch):
                item = app.sequencer_canvas.find_withtag(f"note_{step}_{pitch}")
                self.assertTrue(item)
                return app.sequencer_canvas.itemcget(item[0], "fill")

            self.assertEqual(note_color(0, 66), "#14532d")
            self.assertEqual(note_color(1, 67), "#35966a")

            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="5(1 5b)",
            ):
                app.enter_sequencer_text_progression()
            app.sequencer_notes.update({(64, 66), (65, 67)})
            app.sequencer_note_lengths.update({(64, 66): 1, (65, 67): 1})
            app.redraw_sequencer_grid()
            self.assertEqual(app.sequencer_page, 1)
            self.assertEqual(note_color(64, 66), "#14532d")
            self.assertEqual(note_color(65, 67), "#35966a")
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_text_progression_supports_alterations_and_clear(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_key_var.set("C")
            app.sequencer_scale_var.set("maggiore")
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1t2(5 5b 6#) 3()",
            ):
                app.enter_sequencer_text_progression()

            progression = app.get_sequencer_chord_slots()
            first_bar = progression[0][:3]
            second_bar = progression[1][:3]
            self.assertEqual(
                [(slot[0], slot[3]) for slot in first_bar],
                [(4, 0), (4, -1), (5, 1)],
            )
            self.assertEqual(
                [(slot[0], slot[3]) for slot in second_bar],
                [(4, 0), (4, -1), (5, 1)],
            )
            self.assertEqual(
                [slot[1] for slot in first_bar],
                ["3/8", "5/16", "5/16"],
            )
            self.assertTrue(all(slot is None for slot in progression[2]))
            self.assertIn("5b - Gb", app.sequencer_chord_slot_vars[1][0].get())

            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                app.get_sequencer_chord_degrees(),
                set(),
                voices=4,
                chord_slots=progression,
            )
            chords = [
                item
                for item in app.sequencer_channel_metadata["Accordi"]
                if item["bar"] == 1
            ]
            self.assertEqual([item["name"] for item in chords], ["G7", "Gb7", "A#m7"])
            second_bar_chords = [
                item
                for item in app.sequencer_channel_metadata["Accordi"]
                if item["bar"] == 2
            ]
            self.assertEqual(
                [item["name"] for item in second_bar_chords],
                ["G7", "Gb7", "A#m7"],
            )
            self.assertEqual(
                [note["pitch"] for note in chords[1]["pitch_metadata"]],
                [note["pitch"] - 1 for note in chords[0]["pitch_metadata"]],
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_text_progression_accepts_eight_chords_and_rejects_more(self):
        accepted = " ".join(["1"] * 8)
        parsed = music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
            f"1({accepted})"
        )
        self.assertEqual(len(parsed[0][1]), 8)
        rejected = " ".join(["1"] * 9)
        with self.assertRaisesRegex(ValueError, "supera il limite"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
                f"1({rejected})"
            )

    def test_sequencer_text_progression_expands_inclusive_ranges(self):
        parsed = music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
            "1t4(2 4 5) 8t16(2 4 3 5 1)"
        )
        self.assertEqual(
            [bar for bar, _ in parsed],
            [1, 2, 3, 4, *range(8, 17)],
        )
        self.assertTrue(all(degrees == parsed[0][1] for _, degrees in parsed[:4]))
        self.assertTrue(
            all(degrees == parsed[4][1] for _, degrees in parsed[4:])
        )
        with self.assertRaisesRegex(ValueError, "battuta 3"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
                "1t3(1) 3(2)"
            )
        with self.assertRaisesRegex(ValueError, "Intervallo battute"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
                "5t2(1)"
            )
        with self.assertRaisesRegex(ValueError, "Intervallo battute"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_progression(
                "1t33(1)"
            )

    def test_sequencer_text_melody_parser_limits_and_accidentals(self):
        parsed = music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
            "2(1 3 4# 5 6b)"
        )
        self.assertEqual(
            parsed,
            [(2, [(1, 0), (3, 0), (4, 1), (5, 0), (6, -1)])],
        )
        accepted = " ".join(["1"] * music_harmonizer.SEQUENCER_MAX_NOTES_PER_BAR)
        self.assertEqual(
            len(
                music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
                    f"1({accepted})"
                )[0][1]
            ),
            32,
        )
        rejected = " ".join(
            ["1"] * (music_harmonizer.SEQUENCER_MAX_NOTES_PER_BAR + 1)
        )
        with self.assertRaisesRegex(ValueError, "supera il limite"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
                f"1({rejected})"
            )
        with self.assertRaisesRegex(ValueError, "tra 1 e 24"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
                "1(25)"
            )

    def test_sequencer_text_melody_expands_inclusive_ranges(self):
        parsed = music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
            "1t6(6 14 18 22) 7t10(1 3 5 7)"
        )
        self.assertEqual(
            [bar for bar, _ in parsed],
            [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        )
        self.assertTrue(all(notes == parsed[0][1] for _, notes in parsed[:6]))
        self.assertTrue(all(notes == parsed[6][1] for _, notes in parsed[6:]))
        with self.assertRaisesRegex(ValueError, "battuta 2"):
            music_harmonizer.MusicHarmonizerApp.parse_sequencer_text_melody(
                "1t2(1) 2(3)"
            )

    def test_sequencer_text_melody_uses_selected_octave_and_midi_limits(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        try:
            with patch(
                "music_harmonizer.pygame.mixer.init",
                side_effect=Exception("audio unavailable"),
            ):
                app = music_harmonizer.MusicHarmonizerApp(root)

            app.sequencer_octave_var.set("0")
            app.change_sequencer_octave()
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(1 6 8)",
            ):
                app.enter_sequencer_text_melody()
            pitches = sorted(pitch for _, pitch in app.sequencer_notes)
            self.assertEqual(pitches, [12, 21, 24])
            self.assertEqual((app.sequencer_low_note, app.sequencer_high_note), (12, 35))
            self.assertEqual(
                [app.get_note_name(pitch) for pitch in pitches],
                ["C0", "A0", "C1"],
            )

            app.sequencer_octave_var.set("-1")
            app.change_sequencer_octave()
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(1)",
            ):
                app.enter_sequencer_text_melody()
            self.assertEqual(app.sequencer_notes, {(0, 0)})
            self.assertEqual(app.get_note_name(0), "C-1")

            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(1b)",
            ):
                app.enter_sequencer_text_melody()
            self.assertEqual(app.sequencer_notes, {(0, 0)})
            self.assertIn("fuori dall'intervallo MIDI", app.sequencer_status.cget("text"))

            app.sequencer_octave_var.set("8")
            app.change_sequencer_octave()
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(1 12)",
            ):
                app.enter_sequencer_text_melody()
            self.assertEqual(app.sequencer_notes, {(0, 108), (8, 127)})
            self.assertEqual((app.sequencer_low_note, app.sequencer_high_note), (108, 127))

            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1(13)",
            ):
                app.enter_sequencer_text_melody()
            self.assertEqual(app.sequencer_notes, {(0, 108), (8, 127)})
            self.assertIn("fuori dall'intervallo MIDI", app.sequencer_status.cget("text"))
            self.assertTrue(all(0 <= pitch <= 127 for _, pitch in app.sequencer_notes))
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_sequencer_text_melody_repeats_bebop_degrees_across_octaves(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        try:
            with patch(
                "music_harmonizer.pygame.mixer.init",
                side_effect=Exception("audio unavailable"),
            ):
                app = music_harmonizer.MusicHarmonizerApp(root)
            app.sequencer_scale_var.set("bebop_dominante")
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value="1t2(1 8 9 13 13b 24)",
            ):
                app.enter_sequencer_text_melody()

            first_bar = sorted(
                note
                for note in app.sequencer_notes
                if 0 <= note[0] < app.sequencer_steps_per_bar
            )
            self.assertEqual(
                [pitch for _, pitch in first_bar],
                [48, 59, 60, 67, 66, 83],
            )
            second_bar = sorted(
                note
                for note in app.sequencer_notes
                if app.sequencer_steps_per_bar
                <= note[0]
                < app.sequencer_steps_per_bar * 2
            )
            self.assertEqual(
                [pitch for _, pitch in second_bar],
                [48, 59, 60, 67, 66, 83],
            )

            app.build_sequencer_midi(
                "C",
                "bebop_dominante",
                100,
                app.get_sequencer_chord_degrees(),
                app.sequencer_notes,
                melody_note_lengths=app.sequencer_note_lengths,
            )
            first_bar_metadata = sorted(
                (
                    item
                    for item in app.sequencer_channel_metadata["Melodia"]
                    if item["bar"] == 1
                ),
                key=lambda item: item["step"],
            )
            self.assertEqual(
                [item["note"] for item in first_bar_metadata],
                [48, 59, 60, 67, 66, 83],
            )
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_sequencer_text_melody_maps_scale_and_fills_each_bar(self):
        root = tk.Tk()
        root.withdraw()
        app = None
        note_tokens = ["1", "3", "4#", "5", "6b"] * 6 + ["1", "3"]
        expected_pitches = [48, 52, 54, 55, 56] * 6 + [48, 52]
        try:
            with patch(
                "music_harmonizer.pygame.mixer.init",
                side_effect=Exception("audio unavailable"),
            ):
                app = music_harmonizer.MusicHarmonizerApp(root)
            app.sequencer_notes.update({(1, 55), (32, 55), (48, 77)})
            app.sequencer_note_lengths.update(
                {(1, 55): 1, (32, 55): 1, (48, 77): 2}
            )
            app.sequencer_selected_notes.add((1, 55))

            prompt = (
                f"1({' '.join(note_tokens)}) "
                "2(1 3 4# 5 6b) 3()"
            )
            with patch(
                "music_harmonizer.simpledialog.askstring",
                return_value=prompt,
            ):
                app.enter_sequencer_text_melody()

            first_bar = sorted(
                note
                for note in app.sequencer_notes
                if 0 <= note[0] < app.sequencer_steps_per_bar
            )
            self.assertEqual([pitch for _, pitch in first_bar], expected_pitches)
            self.assertEqual(len(first_bar), 32)
            for index, (step, pitch) in enumerate(first_bar):
                self.assertAlmostEqual(step, index * 0.5)
                self.assertAlmostEqual(app.sequencer_note_lengths[(step, pitch)], 0.5)

            second_bar = sorted(
                note
                for note in app.sequencer_notes
                if app.sequencer_steps_per_bar
                <= note[0]
                < app.sequencer_steps_per_bar * 2
            )
            self.assertEqual([pitch for _, pitch in second_bar], [48, 52, 54, 55, 56])
            self.assertTrue(
                all(
                    abs(app.sequencer_note_lengths[note] - 3.2) < 1e-9
                    for note in second_bar
                )
            )
            self.assertNotIn((32, 55), app.sequencer_notes)
            self.assertNotIn((32, 55), app.sequencer_note_lengths)
            self.assertNotIn((1, 55), app.sequencer_selected_notes)
            self.assertIn((48, 77), app.sequencer_notes)

            midi = app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                app.get_sequencer_chord_degrees(),
                app.sequencer_notes,
                melody_note_lengths=app.sequencer_note_lengths,
            )
            first_bar_metadata = [
                item
                for item in app.sequencer_channel_metadata["Melodia"]
                if item["bar"] == 1
            ]
            self.assertEqual(len(first_bar_metadata), 32)
            self.assertTrue(
                all(item["duration_steps"] == 0.5 for item in first_bar_metadata)
            )
            self.assertTrue(
                all(
                    isinstance(message.time, int)
                    for message in midi.tracks[2]
                )
            )
            self.assertEqual(
                sum(message.time for message in midi.tracks[2]),
                app.TPB * 4 * app.sequencer_bars,
            )
            self.assertIn("Importate 37 note in 3 battute", app.sequencer_status.cget("text"))
        finally:
            if app is None:
                root.destroy()
            else:
                app.close()

    def test_sequencer_exposes_eight_per_bar_chord_duration_and_pause_controls(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            self.assertEqual(len(app.sequencer_chord_duration_vars), 32)
            self.assertEqual(len(app.sequencer_chord_pause_vars), 32)
            self.assertEqual(
                len(app.sequencer_chord_slot_vars),
                music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR,
            )
            self.assertTrue(
                all(len(slot_vars) == 32 for slot_vars in app.sequencer_chord_slot_vars)
            )
            self.assertEqual(
                len(app.sequencer_chord_slot_combos),
                music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR,
            )
            self.assertTrue(
                all(len(combos) == 4 for combos in app.sequencer_chord_slot_combos)
            )
            eighth_slot_frame = app.sequencer_chord_slot_combos[7][0].master
            self.assertEqual(int(eighth_slot_frame.grid_info()["row"]), 1)
            self.assertEqual(int(eighth_slot_frame.grid_info()["column"]), 4)
            self.assertEqual(app.sequencer_chord_slot_vars[1][0].get(), "—")
            self.assertEqual(len(app.sequencer_chord_duration_combos), 4)
            self.assertEqual(len(app.sequencer_chord_pause_combos), 4)
            self.assertEqual(
                app.sequencer_chord_duration_combos[0].cget("values"),
                app.get_sequencer_chord_duration_options(),
            )
            self.assertTrue(
                {"1/1", "1/2", "1/4", "1/8", "3/16", "1/16"}.issubset(
                    set(app.sequencer_chord_duration_combos[0].cget("values"))
                )
            )

            app.sequencer_chord_duration_vars[0].set("1/2")
            app.sequencer_chord_pause_vars[0].set("1/8")
            self.assertTrue(app.validate_sequencer_chord_timing())
            app.sequencer_chord_duration_vars[0].set("1/1")
            self.assertFalse(app.validate_sequencer_chord_timing())
            self.assertIn("Battuta 1", app.sequencer_status.cget("text"))
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_chord_timeline_drag_moves_and_trims_on_sixteenth_grid(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_chord_duration_vars[0].set("1/2")
            app.sequencer_chord_pause_vars[0].set("1/8")
            root.update_idletasks()
            self.assertTrue(
                app.sequencer_chord_timeline_canvas.find_withtag("chord_block")
            )

            left = app.sequencer_chord_timeline_left
            top = app.sequencer_chord_timeline_top
            step_width = app.sequencer_chord_timeline_step_width
            middle_y = top + app.sequencer_chord_timeline_row_height // 2
            center_x = left + (2 + 4) * step_width
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=center_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=center_x + 2 * step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=center_x + 2 * step_width, y=middle_y)
            )
            self.assertEqual(app.sequencer_chord_pause_vars[0].get(), "1/4")
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "1/2")

            left_edge_x = left + 4 * step_width + 2
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=left_edge_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=left_edge_x - step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=left_edge_x - step_width, y=middle_y)
            )
            self.assertEqual(app.sequencer_chord_pause_vars[0].get(), "3/16")
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "9/16")

            right_edge_x = left + (3 + 9) * step_width - 2
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=right_edge_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=right_edge_x + step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=right_edge_x + step_width, y=middle_y)
            )
            self.assertEqual(app.sequencer_chord_pause_vars[0].get(), "3/16")
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "5/8")

            right_edge_x = left + (3 + 10) * step_width - 2
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=right_edge_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=right_edge_x + 20 * step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=right_edge_x + 20 * step_width, y=middle_y)
            )
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "13/16")

            left_edge_x = left + 3 * step_width + 2
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=left_edge_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=left_edge_x + 20 * step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=left_edge_x + 20 * step_width, y=middle_y)
            )
            self.assertEqual(app.sequencer_chord_pause_vars[0].get(), "15/16")
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "1/16")
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_chord_timeline_drag_targets_a_secondary_chord(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_chord_duration_vars[0].set("1/2")
            app.sequencer_chord_slot_vars[1][0].set("5 - G")
            app.sequencer_chord_duration_slot_vars[1][0].set("1/4")
            app.refresh_sequencer_chords()
            root.update_idletasks()

            left = app.sequencer_chord_timeline_left
            top = app.sequencer_chord_timeline_top
            step_width = app.sequencer_chord_timeline_step_width
            middle_y = top + app.sequencer_chord_timeline_row_height // 2
            center_x = left + (8 + 2) * step_width
            app.begin_sequencer_mouse_action(
                SimpleNamespace(x=center_x, y=middle_y)
            )
            app.drag_sequencer_selection(
                SimpleNamespace(x=center_x + step_width, y=middle_y)
            )
            app.finish_sequencer_mouse_action(
                SimpleNamespace(x=center_x + step_width, y=middle_y)
            )

            self.assertEqual(
                app.sequencer_chord_pause_slot_vars[1][0].get(),
                "1/16",
            )
            self.assertEqual(
                app.sequencer_chord_duration_slot_vars[1][0].get(),
                "1/4",
            )
            self.assertEqual(app.sequencer_chord_duration_vars[0].get(), "1/2")
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_note_values_apply_frequency_based_gate_and_microshift(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        for note_value, duration_steps in (
            ("1/1", 16),
            ("1/2", 8),
            ("1/4", 4),
            ("1/8", 2),
            ("1/16", 1),
            ("1/32", 0.5),
        ):
            with self.subTest(note_value=note_value):
                midi = app.build_sequencer_midi(
                    "C",
                    "maggiore",
                    100,
                    [0, 4, 5, 3],
                    {(0, 72)},
                    note_value=note_value,
                )
                metadata = app.sequencer_channel_metadata["Melodia"][0]
                track_events = list(self._absolute_events(midi.tracks[2]))
                on_tick = next(tick for tick, message in track_events if message.type == "note_on")
                off_tick = next(tick for tick, message in track_events if message.type == "note_off")
                nominal_end = duration_steps * (app.TPB // 4)

                self.assertEqual(metadata["duration_steps"], duration_steps)
                self.assertEqual(off_tick, nominal_end)
                self.assertEqual(off_tick - on_tick, metadata["gate_ticks"])
                self.assertAlmostEqual(
                    metadata["gate_ms"] + metadata["shift_ms"],
                    duration_steps * 150.0,
                )
                self.assertEqual(
                    metadata["cycles"],
                    round(metadata["frequency_hz"] * metadata["gate_ms"] / 1000),
                )

    def test_sequencer_vertical_scroll_keeps_chord_timeline_fixed(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            root.update_idletasks()
            timeline_view = app.sequencer_chord_timeline_canvas.yview()
            app.sequencer_canvas.yview_moveto(1)
            root.update_idletasks()

            self.assertGreater(app.sequencer_canvas.yview()[0], 0)
            self.assertEqual(
                app.sequencer_chord_timeline_canvas.yview(),
                timeline_view,
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_note_entry_uses_selected_duration_and_draws_note_length(self):
        root = tk.Tk()
        root.withdraw()
        app = music_harmonizer.MusicHarmonizerApp(root)
        try:
            app.sequencer_note_duration_var.set("1/8")
            event = Mock(
                x=44 + 2 * app.sequencer_cell_width + 3,
                y=(
                    (app.sequencer_high_note - 60)
                    * app.sequencer_cell_height
                    + 3
                ),
            )
            with patch.object(app, "redraw_sequencer_grid"):
                app.begin_sequencer_mouse_action(event)
                app.finish_sequencer_mouse_action(event)

            self.assertIn((2, 60), app.sequencer_notes)
            self.assertEqual(app.sequencer_note_lengths[(2, 60)], 2)

            with patch.object(app.sequencer_canvas, "create_rectangle", wraps=app.sequencer_canvas.create_rectangle) as draw:
                app.redraw_sequencer_grid()
            note_rectangles = [
                call for call in draw.call_args_list
                if "melody_note" in call.kwargs.get("tags", ())
            ]
            self.assertEqual(len(note_rectangles), 1)
            self.assertEqual(
                note_rectangles[0].args[2] - note_rectangles[0].args[0],
                2 * app.sequencer_cell_width,
            )
        finally:
            with patch("music_harmonizer.pygame.mixer.music.stop"), patch(
                "music_harmonizer.pygame.mixer.music.unload"
            ), patch("music_harmonizer.pygame.mixer.quit"):
                app.close()

    def test_sequencer_loop_contains_only_selected_bar_and_one_bar_duration(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3],
            {(0, 72), (16, 74), (32, 76)},
            note_value="1/4",
            loop_bar=2,
        )

        chord_events = list(self._absolute_events(midi.tracks[1]))
        melody_events = list(self._absolute_events(midi.tracks[2]))
        chord_notes = [message for _, message in chord_events if message.type == "note_on"]
        melody_notes = [message for _, message in melody_events if message.type == "note_on"]
        self.assertEqual(len(chord_notes), 3)
        self.assertEqual([message.note for message in melody_notes], [74])
        self.assertEqual(
            app.sequencer_channel_metadata["Accordi"][0]["bar"],
            2,
        )
        self.assertEqual(
            app.sequencer_channel_metadata["Melodia"][0]["bar"],
            2,
        )
        self.assertEqual(
            next(tick for tick, message in melody_events if message.type == "note_off"),
            app.TPB,
        )
        for track in midi.tracks:
            absolute_tick = sum(message.time for message in track)
            self.assertEqual(absolute_tick, app.TPB * 4)

    def test_sequencer_loop_contains_consecutive_bars_and_checks_range(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 5
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 4, 5, 3, 0],
            {(0, 72), (16, 74), (32, 76), (48, 77), (64, 79)},
            note_value="1/4",
            loop_bar=2,
            loop_bars=3,
        )

        self.assertEqual(
            [item["bar"] for item in app.sequencer_channel_metadata["Accordi"]],
            [2, 3, 4],
        )
        self.assertEqual(
            sorted(item["bar"] for item in app.sequencer_channel_metadata["Melodia"]),
            [2, 3, 4],
        )
        for track in midi.tracks:
            self.assertEqual(
                sum(message.time for message in track),
                app.TPB * 4 * 3,
            )
        with self.assertRaisesRegex(ValueError, "ultima battuta"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3, 0],
                set(),
                loop_bar=5,
                loop_bars=2,
            )
        with self.assertRaisesRegex(ValueError, "da 1 a 4"):
            app.build_sequencer_midi(
                "C",
                "maggiore",
                100,
                [0, 4, 5, 3, 0],
                set(),
                loop_bar=1,
                loop_bars=5,
            )

    def test_sequencer_exports_selected_time_signatures_with_correct_bar_lengths(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        for signature, steps_per_bar, beats_per_bar in (
            ((4, 4), 16, 4),
            ((3, 4), 12, 3),
            ((5, 4), 20, 5),
            ((8, 16), 8, 2),
        ):
            with self.subTest(signature=signature):
                app.sequencer_steps_per_bar = steps_per_bar
                midi = app.build_sequencer_midi(
                    "C",
                    "maggiore",
                    100,
                    [0, 4, 5, 3],
                    set(),
                    time_signature=signature,
                )
                signature_event = next(
                    message
                    for message in midi.tracks[0]
                    if message.type == "time_signature"
                )
                self.assertEqual(
                    (signature_event.numerator, signature_event.denominator),
                    signature,
                )
                timing = app.sequencer_channel_metadata["Accordi"][0]
                expected_bar_ticks = round(app.TPB * beats_per_bar)
                self.assertEqual(timing["gate_ticks"] + timing["shift_ticks"], expected_bar_ticks)
                self.assertEqual(
                    timing["gate_ms"] + timing["shift_ms"],
                    beats_per_bar * 600.0,
                )

    def test_sequencer_midi_text_events_round_trip_with_chord_names(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        midi = app.build_sequencer_midi(
            "C",
            "maggiore",
            100,
            [0, 3, 4, 0],
            set(),
        )

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "chord-text.mid")
            midi.save(path)
            imported = music_harmonizer.MidiFile(path)

        events = list(self._absolute_events(imported.tracks[1]))
        text_events = [(tick, message.text) for tick, message in events if message.type == "text"]
        note_on_ticks = [tick for tick, message in events if message.type == "note_on"]
        self.assertEqual(len(text_events), 4)
        self.assertEqual([tick for tick, _ in text_events], [
            next(
                note_tick
                for note_tick, message in events
                if message.type == "note_on" and note_tick >= previous_tick
            )
            for previous_tick, _ in text_events
        ])
        self.assertIn("I Grado - C", text_events[0][1])
        self.assertIn("IV Grado - F", text_events[1][1])
        self.assertEqual(len(note_on_ticks), 12)

    def test_sequencer_supports_personal_scales_and_thirty_two_bars(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 32
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        app.sequencer_custom_scale_intervals = [0, 2, 3, 5, 7, 8, 10]

        midi = app.build_sequencer_midi(
            "C",
            "personale",
            100,
            [0] * app.sequencer_bars,
            {(511, 72)},
        )

        self.assertEqual(len(app.sequencer_channel_metadata["Accordi"]), 32)
        self.assertEqual(app.sequencer_channel_metadata["Accordi"][0]["root_note"], 60)
        chord_events = [
            message for message in midi.tracks[1]
            if message.type in ("note_on", "note_off")
        ]
        self.assertEqual(sum(message.type == "note_on" for message in chord_events), 32 * 3)
        melody_starts = []
        absolute_tick = 0
        for message in midi.tracks[2]:
            absolute_tick += message.time
            if message.type == "note_on":
                melody_starts.append(absolute_tick)
        melody_metadata = app.sequencer_channel_metadata["Melodia"]
        self.assertEqual(
            melody_starts,
            [
                511 * (app.TPB // 4) + melody_metadata[0]["shift_ticks"]
            ],
        )

    def test_sequencer_scale_intervals_add_octave_when_personal_formula_omits_it(self):
        app = self.make_app_without_tk()
        app.scale_map = {}
        app.sequencer_custom_scale_intervals = [0, 3, 5, 7, 10]

        self.assertEqual(
            app.get_sequencer_scale_intervals("personale"),
            [0, 3, 5, 7, 10, 12],
        )

    @staticmethod
    def _absolute_events(events):
        absolute_tick = 0
        for message in events:
            absolute_tick += message.time
            yield absolute_tick, message

    def test_sequencer_rejects_bad_progression_and_notes(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 4
        app.sequencer_steps_per_bar = 16
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}

        with self.assertRaises(ValueError):
            app.build_sequencer_midi("C", "maggiore", 90, [0, 1], set())
        with self.assertRaises(ValueError):
            app.build_sequencer_midi("C", "maggiore", 90, [0, 1, 2, 99], set())
        with self.assertRaises(ValueError):
            app.build_sequencer_midi("C", "maggiore", 90, [0, 1, 2, 3], {(64, 60)})

    def test_shepard_extraction_from_sequencer_scale_and_chords(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 2
        app.sequencer_steps_per_bar = 16
        app.sequencer_bar_scales = {}
        app.sequencer_extra_scale_vars = []
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        app.sequencer_scale_var = SimpleNamespace(get=lambda: "maggiore")
        app.sequencer_key_var = SimpleNamespace(get=lambda: "C")
        app._temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-shepard-test-")
        self.addCleanup(app._temp_directory.cleanup)

        chord_slots = [
            [(0, "1/2", "Nessuna"), (4, "1/2", "Nessuna")],
            [None] * music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR,
        ]

        scale_result = app.extract_shepard_source(
            source="scala",
            start_bar=1,
            end_bar=1,
            start_beat=1,
            end_beat=2.5,
        )
        chord_result = app.extract_shepard_source(
            source="accordi",
            start_bar=1,
            end_bar=1,
            start_beat=1.5,
            end_beat=3.5,
            chord_slots=chord_slots,
        )

        self.assertEqual(scale_result["pitch_classes"], [0, 2, 4, 5, 7, 9, 11])
        self.assertEqual(scale_result["weights"][0], 1.5)
        self.assertEqual(chord_result["root_midi"], 60)
        self.assertIn(67 % 12, chord_result["pitch_classes"])

    def test_shepard_midi_export_uses_steps_note_events_and_variable_velocity(self):
        app = self.make_app_without_tk()
        app.C = 60
        app.TPB = 480
        app.sequencer_bars = 1
        app.sequencer_steps_per_bar = 16
        app.sequencer_bar_scales = {}
        app.sequencer_extra_scale_vars = []
        app.scale_map = {"maggiore": [0, 2, 4, 5, 7, 9, 11, 12]}
        app.sequencer_scale_var = SimpleNamespace(get=lambda: "maggiore")
        app.sequencer_key_var = SimpleNamespace(get=lambda: "C")
        app._temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-shepard-test-")
        self.addCleanup(app._temp_directory.cleanup)

        chord_slots = [
            [(0, "1/1", "Nessuna")] + [None] * (
                music_harmonizer.SEQUENCER_MAX_CHORDS_PER_BAR - 1
            ),
        ]
        filename = app.genera_midi_shepard(
            source="accordi",
            direction="ascendente",
            steps=4,
            step_semitones=2,
            octave_offsets=(-1, 0, 1),
            central_octave=0,
            spread=1.2,
            min_vel=12,
            max_vel=120,
            bpm=90,
            step_ticks=120,
            chord_slots=chord_slots,
        )

        midi = music_harmonizer.MidiFile(filename)
        note_ons = [message for message in midi.tracks[1] if message.type == "note_on"]
        note_offs = [message for message in midi.tracks[1] if message.type == "note_off"]
        extracted = app.extract_shepard_source(
            source="accordi",
            chord_slots=chord_slots,
        )
        expected_sequence = music_harmonizer.generate_shepard_sequence(
            extracted["root_midi"],
            extracted["pitch_classes"],
            4,
            direction="ascendente",
            step_semitones=2,
            octave_offsets=(-1, 0, 1),
            central_octave=0,
            spread=1.2,
            min_vel=12,
            max_vel=120,
        )
        expected_note_events = [
            note_event
            for step_notes in expected_sequence
            for note_event in step_notes
        ]
        self.assertTrue(note_ons)
        self.assertTrue(note_offs)
        self.assertGreaterEqual(len(note_ons), 4)
        self.assertGreater(len(set(message.velocity for message in note_ons)), 1)
        self.assertEqual(
            [(message.note, message.velocity) for message in note_ons],
            expected_note_events,
        )
        self.assertEqual(
            [message.note for message in note_offs],
            [message.note for message in note_ons],
        )
        self.assertTrue(all(message.velocity == 0 for message in note_offs))
        self.assertTrue(all(12 <= message.velocity <= 120 for message in note_ons))

    def test_shepard_export_passes_dynamic_controls_to_midi_generator(self):
        app = self.make_app_without_tk()
        app.sequencer_shepard_source_var = SimpleNamespace(get=lambda: "scala")
        app.sequencer_shepard_direction_var = SimpleNamespace(
            get=lambda: "discendente"
        )
        app.sequencer_shepard_min_velocity_var = SimpleNamespace(get=lambda: 16)
        app.sequencer_shepard_max_velocity_var = SimpleNamespace(get=lambda: 118)
        app.sequencer_shepard_center_var = SimpleNamespace(get=lambda: -1)
        app.sequencer_shepard_spread_var = SimpleNamespace(get=lambda: "1.4")
        app.sequencer_shepard_steps_var = SimpleNamespace(get=lambda: 24)
        app.sequencer_bpm_var = SimpleNamespace(get=lambda: "96")
        app.sequencer_status = Mock()
        app.genera_midi_shepard = Mock(return_value="generated.mid")

        with (
            patch(
                "music_harmonizer.filedialog.asksaveasfilename",
                return_value="chosen.mid",
            ),
            patch("music_harmonizer.shutil.copyfile"),
        ):
            app.save_sequencer_shepard_midi()

        options = app.genera_midi_shepard.call_args.kwargs
        self.assertEqual(options["direction"], "discendente")
        self.assertEqual(options["min_vel"], 16)
        self.assertEqual(options["max_vel"], 118)
        self.assertEqual(options["central_octave"], -1)
        self.assertEqual(options["spread"], 1.4)
        self.assertEqual(options["steps"], 24)

    def test_generated_midi_is_removed_when_app_closes(self):
        app = self.make_app_without_tk()
        app.TPB = 480
        app.audio_available = True
        app._closed = False
        app._temp_directory = tempfile.TemporaryDirectory(prefix="music-harmonizer-test-")
        app.root = Mock()
        temp_directory = app._temp_directory.name

        filename = app.genera_midi("C", [60], "..\\Test", 90, "terze")

        self.assertTrue(os.path.isfile(filename))
        self.assertEqual(os.path.dirname(filename), temp_directory)
        self.assertNotIn("..", os.path.basename(filename))

        with patch("music_harmonizer.pygame.mixer.music.stop") as stop, patch(
            "music_harmonizer.pygame.mixer.music.unload"
        ) as unload, patch("music_harmonizer.pygame.mixer.quit") as quit_mixer:
            app.close()
            app.close()

        self.assertFalse(os.path.exists(temp_directory))
        app.root.destroy.assert_called_once()
        stop.assert_called_once()
        unload.assert_called_once()
        quit_mixer.assert_called_once()


if __name__ == "__main__":
    unittest.main()

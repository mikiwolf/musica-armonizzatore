# Music Harmonizer

Standalone repository containing the `music_harmonizer.py` application and the `pitch_timing.py` mathematical module.

## Requirements

- Python 3.13+
- pygame
- mido

On the **Musical Notes** tab, **Analyze** displays triads built in thirds on the scale degrees. For seven-note scales, it shows chord quality, Roman numerals, and harmonic function/tendency, including for modal scales; scales with a different number of notes are described without assigning standard tonal functions. The `8` note, when present, indicates the octave and is not counted as an additional degree. The chords and inversions for the selected voicing are also shown below the analysis.

Custom formulas must start with `1` and list the degrees in ascending order; `8` explicitly indicates the upper octave and is optional.

The **Sequencer** tab lets you choose the key, scale, BPM, meter (`4/4`, `3/4`, `5/4`, `8/16`, and other common meters), harmonization in thirds/fourths/fifths, a three- to five-note voicing, working octave, and melody-note duration: whole (`1/1`), half (`1/2`), quarter (`1/4`), eighth (`1/8`), sixteenth (`1/16`), or thirty-second (`1/32`). The **Chord progression** menu offers pop, rock, heavy metal, darkwave, reggae, reggaeton, 12-bar blues, jazz, turnaround, and doo-wop presets. **Applica dall'inizio** inserts a single progression starting at the first bar; use **Battuta** and **Applica qui** to choose where to insert it. In either case, only the bars occupied by the progression are changed; the remaining bars stay unchanged. A preset is not applied if there is not enough room for the entire progression or if the scale does not contain the required degrees. For example, to get the ♭VII in the Mixolydian rock progression, choose a Mixolydian scale. Presets provide chord sequences, not the rhythmic or performance characteristics of the genres (such as reggae's offbeat or reggaeton's dembow). The selected duration determines both the note's visible length in the grid and its MIDI Gate; the Note-On is micro-shifted so that the Gate corresponds to whole frequency cycles. Frequencies use equal temperament with A4=440 Hz; at 100 BPM, a quarter note lasts 600 ms. Chords use standard international chord symbols (for example, `Am`, `Dm9`, `Cmaj9`, `G7`); extended and suspended voicings use conventional suffixes and alterations. **Battuta loop** and **Battute loop** select the first bar and loop length (one to four consecutive bars); **Loop** repeats the selection until **Ferma** is pressed. Looping is supported by the internal audio mixer. The grid displays two octaves at a time, selectable from C2 to C7. Scale notes are dark blue and chord notes are light green. Drag across the grid to select a group of notes; use **Copia**/**Incolla** or `Ctrl+C`/`Ctrl+V` (after arming Incolla, click the destination's starting cell). A custom scale can be entered in degree format (for example, `1 2 3b 4 5 6b 7b 8`) and applied from the sequencer; if no octave is specified, one is added automatically. The progression and melody support up to 32 bars, displayed in four-bar pages with navigation. For each chord, the app calculates the fundamental frequency in equal temperament (A4=440 Hz), the Gate corresponding to whole cycles over the bar duration, and the Micro-shift that keeps the Note-Off on the bar boundary. MIDI Type 1 includes a text event synchronized with each chord onset in the chord track, containing the degree and chord name; Note-Off events use the Gate duration converted to ticks. Timing metadata is available in `sequencer_channel_metadata`, per track. The sequence can be played back or exported as MIDI with separate chord and melody tracks.

### Shepard scale and MIDI dynamics

In the sequencer, open the **Dinamica Shepard** tab (or click **Dinamica** beside the export controls) to configure and preview a Shepard scale. Choose the source (**scala**, **accordi**, or **entrambe**), ascending or descending direction, and number of steps (1–32; default 16). **Step in anteprima** selects the step displayed in the preview.

The bell curve calculates a distinct velocity for each active octave; its center moves with the steps and direction so dynamics change as the notes advance. The tab updates a live velocity preview for octave offsets -2 through +2. Defaults are minimum velocity `12`, maximum `120`, center `0`, and spread `1.2` octaves. Velocity accepts MIDI values from `1` to `127`; the selectable center ranges from `-2` to `+2`, and spread from `0.3` to `3.0` octaves. **Esporta scala Shepard con questa dinamica** applies the selected values to the MIDI file: each `note_on` retains its calculated per-octave velocity and its matching `note_off` uses velocity `0`.

The `generate_shepard_step` and `generate_shepard_sequence` functions expose `min_vel`, `max_vel`, `central_octave`, and `spread`; the `genera_midi_shepard` method uses them for export as well. The default layers span five octaves (`-2`…`+2`) and advance by one semitone per step.

The **Open Voicing (Anti-battimenti)** toggle is off by default and preserves the standard close voicing. When enabled, compatible thirds and tensions are moved up an octave, within the 0-127 range; transposed notes use a doubled frequency, proportionally halved duration, and recalculated Gate/Micro-shift timing. The timeline, MIDI text, and exported notes all use the same open voicing.

In the **Scala attiva in gradi** section, the field always shows the selected scale in degree notation (for example, `1 2 3b 4 5 6 7b 8`) and remains editable. To use a custom scale, edit the degrees and click **Applica scala personale**.

The **Copia/incolla battute** button copies and replaces complete sequencer bar ranges, including notes, durations, chords (including altered chords), chord durations, and pauses. Enter `c<start>t<end> v<start>t<end>` (for example, `c1t4 v8t12`); ranges include both endpoints and must fit within the 32 bars. If the destination is longer, the source pattern repeats cyclically; if it is shorter, the pattern is truncated. The source range is captured before any changes, so overlapping ranges are handled correctly.

The piano roll's upper lane displays the chord timeline, aligned with the bars and rhythmic grid. The dotted area indicates the initial rest; each block shows the chord name, offset, and duration. Drag the center to move the onset while keeping the duration, the left edge to change both onset and duration, or the right edge to change only the duration. Dragging snaps to sixteenths, stays within the bar, and enforces a minimum duration of 1/16. Changes update the menus and are applied to playback and MIDI export; conversely, editing the menus immediately redraws the timeline.

For each bar, you can set the **chord duration** from 1/16 up to the full bar and the **rest before the chord** from no rest up to a full bar, in 1/16 increments. If the rest and chord together exceed the selected meter's bar length, the sequencer reports the incompatibility and does not generate MIDI. The phase micro-shift can slightly delay the onset to keep the chord's Gate at the selected duration.

You can enter up to **16 chords per bar** using the graphical controls or **Inserisci progressione (testo)**, specifying up to **32 bars** at once with space-separated scale degrees, for example `1t4(2 4 5) 8t16(2 4 3 5 1)`. The inclusive `start t end` range repeats the chord list in every specified bar. The `b` and `#` suffixes lower or raise all notes of the chord built on that degree by one semitone, preserving its quality. Bars not specified remain unchanged; empty parentheses (`4()` or `1t5()`) clear the chords from the specified bars. The prompt automatically distributes each bar's duration among its chords in sixteenth-note increments (durations differ by at most one sixteenth) and inserts no rests. The effective limit also depends on the meter: each chord occupies at least one sixteenth note. The graphical controls let you adjust the selection, duration, and rest for each slot; the timeline displays the blocks and lets you move or resize them in sixteenth-note increments. Playback, looping, and MIDI export include all entered chords; a bar without chords remains silent.

### Tritone and service cadences

In the **Progressione** panel, choose an item from **Cadenza** and click **Apri nel prompt**. The text is prefilled so you can edit it, add other bars, or use `2()` to clear bar 2; confirm the prompt to apply it.

- **Tritone: 5b → 1**: `1(1 4 2 5b 1)`
- **Tritone: ii–V–bII–I**: `1(2 5 5b 1) 2(1)`
- **Two-bar tritone cadence**: `1(1 6 2 5b) 2(1 4 2 5b)`
- **Double chromatic approach**: `1(1 4 5 5b 1)`
- **Service approach 4# → 1**: `2(2 4# 1)`
- **4# → 5 → 1 approach**: `1(1 6 4# 5) 2(1)`
- **5# → 6 → ii → V approach**: `1(1 5# 6 2) 2(5 1)`
- **Mixed chromatic approach**: `1(1 2# 3 4 4# 5 5b 1)`

The **Giro armonico** selector and modal presets such as **Rock mixolidio** remain separate and unchanged.

A chord progression preset can also be applied from a specific bar using the **Battuta** field and **Applica qui** button. The progression is inserted once and is never truncated: if there are not enough free bars to the end of the sequence, the operation is rejected without changing the progression.

MIDI files generated for playback or saving are kept in a session temporary folder and removed when the application closes; the audio mixer is also released.

## Pitch/timing synchronization

The `pitch_timing.py` module exposes `calculate_pitch_timing`, a GUI-independent function. Given a semitone offset from A4 or an absolute MIDI note number, it relates frequency and BPM using equal temperament (default A4=440 Hz and master tempo=100.3 BPM), calculates the requested subdivisions, and returns the offset/drift relative to the master grid. For example:

```python
from pitch_timing import calculate_pitch_timing

result = calculate_pitch_timing(-12, beats_without_realign=8)
print(result["frequenza_hz"], result["bpm"], result["deriva_totale_ms"])
```

The result includes the `1/4`, `1/8.`, `1/8`, `1/8T`, `1/16`, and `1/32` subdivisions, expressed in milliseconds. The single offset is the note's quarter-note duration minus the master quarter-note duration; drift is the offset multiplied by the number of beats without realignment. The function rejects non-finite inputs, MIDI notes outside the supported range, and fractional values that do not correspond to a whole MIDI note. `validate_pitch_timing_reference_points()` verifies the A3, A4, and A5 reference points.

## Change history

- 2026-12-13: Added the **Dinamica Shepard** tab with a configurable MIDI bell curve, per-step preview, and export integration.
- 2026-11-18: Added up to four sequential chords per bar, with independent duration and rest, an interactive timeline, and multi-chord MIDI/loop support.
- 2026-11-16: Integrated the chord timeline into the piano roll, with visible rest and duration and mouse-based movement/resizing quantized to 1/16.
- 2026-11-16: Compacted the sequencer layout and repositioned the recording, copy/paste, and loop controls above the piano roll.
- 2026-11-15: Added the independent module for mapping semitones/frequencies to BPM, rhythmic subdivisions, and drift relative to the master grid.
- 2026-11-15: Added chord progression presets for pop, rock, heavy metal, darkwave, reggae, reggaeton, blues, jazz, turnaround, and doo-wop, applied once without changing subsequent bars.
- 2026-11-15: Added per-bar controls for chord duration (whole note to eighth note) and preceding rest (none to half note), with meter validation and support in playback, looping, and MIDI export.
- 2026-11-15: Added the option to apply chord progressions starting from a selected bar, preserving chords outside the progression and checking that the preset fits in the sequence.

## Installation

```bash
pip install -r requirements.txt
```

## Visual Studio Code

The workspace recommends Microsoft's **Python** and **Python Debugger** extensions. If you have **Python Preview** installed, you can remove it: it is deprecated and not required to run the project. To launch the app using the VS Code button, open **Run and Debug** and select the **Music Harmonizer** configuration. If you have not selected a Python interpreter yet, choose the workspace virtual environment or install the dependencies listed above.

## License

Copyright (C) 2026 Mikiwolf. This project is distributed under the terms of the **GNU General Public License, version 3 or later** (GPL-3.0-or-later). See [LICENSE](./LICENSE) for the full text.

## Usage

```bash
python music_harmonizer.py
```

On the **Predefined Scales**, **Musical Notes**, and **Sequencer** tabs, drag the visible dividers between sections to adjust their space. In the sequencer, the playback controls remain attached to the grid.

In the **Sequencer**, use **Note (testo)** to enter the melody by bar, for example `1t6(6 14 18 22) 7t10(1 3 5 7)`. The inclusive `start t end` range repeats the notes in every specified bar. Degrees 1 through 24 follow the selected scale and continue into higher octaves when needed; `#` and `b` raise or lower a degree by one semitone. Up to 32 notes per bar are allowed; they are distributed evenly across the bar and adapted to the selected meter. Omitted bars remain unchanged; `3()` clears the melody from the third bar.

The **Timing rubato** panel sets the target and number of degrees: the global BPM is derived from the selected tonic using A4=440 Hz and 100.3 BPM; the durations of individual chord and melody tones scale geometrically from 1/1 to the target at degree N and remain at the target beyond N.

## Building a Windows executable

```bash
pip install pyinstaller
pyinstaller --onefile --windowed music_harmonizer.py
```

The executable is created in the `dist/` folder. A prebuilt executable is available at `releases/music_harmonizer.exe`.

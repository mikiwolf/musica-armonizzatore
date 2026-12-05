# Music Harmonizer

Music Harmonizer is an open-source Python and Tkinter desktop application for exploring scales, building chords, composing with a piano-roll sequencer, and exporting multitrack MIDI.

## Features

- Explore predefined and custom scales, analyze scale degrees, and build chord voicings.
- Compose chord progressions and melodies in the sequencer, edit notes in the piano roll, and use playback and looping.
- Export separate chord and melody tracks as MIDI Type 1.
- Set the global tempo and apply internal rubato to chord and melody notes. The timing reference is A4 (MIDI 69) = 440 Hz = 100.3 BPM; frequency and BPM scale by `2^(semitone_offset / 12.0)`, so each octave doubles or halves the BPM. Durations scale geometrically across 1–24 active scale degrees, from 1/1 (1.0) to a selected target such as 1/2, 1/4, 1/8, or 1/16 (0.0625). The same scale factor is used by sequencer rendering and MIDI note durations.

## Requirements

- Python 3.13 or later
- pygame
- mido

## Run from source

From the `musica-armonizzatore/music_harmonizer_repo` directory, install the dependencies and start the application:

```bash
pip install -r requirements.txt
python music_harmonizer.py
```

Prebuilt executables are available in the repository's `releases/` directory. To build a Windows executable from source:

```bash
pip install pyinstaller
pyinstaller --onefile --windowed music_harmonizer.py
```

## Notation and MIDI workflow

Export a MIDI file and open it in a notation program such as MuseScore to create sheet music or tablature. MIDI export provides the musical events; review the imported notation and instrument settings in your notation software.

## Contributing

Contributions are welcome. Fork the repository, create a branch for your change, run the relevant tests, and open a pull request describing the change.

## License

This project is distributed under the GNU General Public License, version 3 or later (GPL-3.0-or-later). See [LICENSE](./LICENSE) for details.

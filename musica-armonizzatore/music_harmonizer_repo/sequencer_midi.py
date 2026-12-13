from collections.abc import Mapping
from dataclasses import dataclass


MIDI_OUTPUT_ROLES = ("Accordi", "Basso", "Chitarra", "Fiati", "Archi")
MELODY_OUTPUT_ROLES = ("Basso", "Chitarra", "Fiati", "Archi")
MIDI_OUTPUT_CHANNELS = tuple(channel for channel in range(16) if channel != 9)
GENERAL_MIDI_INSTRUMENTS = (
    "Acoustic Grand Piano",
    "Bright Acoustic Piano",
    "Electric Grand Piano",
    "Honky-tonk Piano",
    "Electric Piano 1",
    "Electric Piano 2",
    "Harpsichord",
    "Clavi",
    "Celesta",
    "Glockenspiel",
    "Music Box",
    "Vibraphone",
    "Marimba",
    "Xylophone",
    "Tubular Bells",
    "Dulcimer",
    "Drawbar Organ",
    "Percussive Organ",
    "Rock Organ",
    "Church Organ",
    "Reed Organ",
    "Accordion",
    "Harmonica",
    "Tango Accordion",
    "Acoustic Guitar (nylon)",
    "Acoustic Guitar (steel)",
    "Electric Guitar (jazz)",
    "Electric Guitar (clean)",
    "Electric Guitar (muted)",
    "Overdriven Guitar",
    "Distortion Guitar",
    "Guitar harmonics",
    "Acoustic Bass",
    "Electric Bass (finger)",
    "Electric Bass (pick)",
    "Fretless Bass",
    "Slap Bass 1",
    "Slap Bass 2",
    "Synth Bass 1",
    "Synth Bass 2",
    "Violin",
    "Viola",
    "Cello",
    "Contrabass",
    "Tremolo Strings",
    "Pizzicato Strings",
    "Orchestral Harp",
    "Timpani",
    "String Ensemble 1",
    "String Ensemble 2",
    "SynthStrings 1",
    "SynthStrings 2",
    "Choir Aahs",
    "Voice Oohs",
    "Synth Voice",
    "Orchestra Hit",
    "Trumpet",
    "Trombone",
    "Tuba",
    "Muted Trumpet",
    "French Horn",
    "Brass Section",
    "SynthBrass 1",
    "SynthBrass 2",
    "Soprano Sax",
    "Alto Sax",
    "Tenor Sax",
    "Baritone Sax",
    "Oboe",
    "English Horn",
    "Bassoon",
    "Clarinet",
    "Piccolo",
    "Flute",
    "Recorder",
    "Pan Flute",
    "Blown Bottle",
    "Shakuhachi",
    "Whistle",
    "Ocarina",
    "Lead 1 (square)",
    "Lead 2 (sawtooth)",
    "Lead 3 (calliope)",
    "Lead 4 (chiff)",
    "Lead 5 (charang)",
    "Lead 6 (voice)",
    "Lead 7 (fifths)",
    "Lead 8 (bass + lead)",
    "Pad 1 (new age)",
    "Pad 2 (warm)",
    "Pad 3 (polysynth)",
    "Pad 4 (choir)",
    "Pad 5 (bowed)",
    "Pad 6 (metallic)",
    "Pad 7 (halo)",
    "Pad 8 (sweep)",
    "FX 1 (rain)",
    "FX 2 (soundtrack)",
    "FX 3 (crystal)",
    "FX 4 (atmosphere)",
    "FX 5 (brightness)",
    "FX 6 (goblins)",
    "FX 7 (echoes)",
    "FX 8 (sci-fi)",
    "Sitar",
    "Banjo",
    "Shamisen",
    "Koto",
    "Kalimba",
    "Bag pipe",
    "Fiddle",
    "Shanai",
    "Tinkle Bell",
    "Agogo",
    "Steel Drums",
    "Woodblock",
    "Taiko Drum",
    "Melodic Tom",
    "Synth Drum",
    "Reverse Cymbal",
    "Guitar Fret Noise",
    "Breath Noise",
    "Seashore",
    "Bird Tweet",
    "Telephone Ring",
    "Helicopter",
    "Applause",
    "Gunshot",
)
GENERAL_MIDI_PROGRAMS = {
    name: program for program, name in enumerate(GENERAL_MIDI_INSTRUMENTS)
}
GENERAL_MIDI_PROGRAM_NAMES = {
    program: name for program, name in enumerate(GENERAL_MIDI_INSTRUMENTS)
}


def validate_general_midi_program(program):
    if (
        isinstance(program, bool)
        or not isinstance(program, int)
        or not 0 <= program <= 127
    ):
        raise ValueError("Il programma GM deve essere compreso tra 0 e 127")
    return program


def get_general_midi_program(instrument):
    if isinstance(instrument, int) and not isinstance(instrument, bool):
        return validate_general_midi_program(instrument)
    if not isinstance(instrument, str):
        raise ValueError("Seleziona uno strumento General MIDI valido")
    value = instrument.strip()
    if value in GENERAL_MIDI_PROGRAMS:
        return GENERAL_MIDI_PROGRAMS[value]
    if " - " in value:
        number, name = value.split(" - ", 1)
        if number.isdecimal():
            program = validate_general_midi_program(int(number))
            if GENERAL_MIDI_PROGRAM_NAMES[program] == name:
                return program
    raise ValueError(f"Strumento General MIDI non valido: {instrument}")


def get_general_midi_instrument_name(program):
    return GENERAL_MIDI_PROGRAM_NAMES[validate_general_midi_program(program)]


def format_general_midi_program(program):
    program = validate_general_midi_program(program)
    return f"{program} - {GENERAL_MIDI_PROGRAM_NAMES[program]}"


GENERAL_MIDI_PROGRAM_CHOICES = tuple(
    format_general_midi_program(program) for program in range(128)
)


@dataclass(frozen=True)
class MidiOutputConfig:
    channel: int
    program: int
    octave_min: int
    octave_max: int


DEFAULT_MIDI_OUTPUTS = {
    "Accordi": MidiOutputConfig(0, 0, -1, 8),
    "Basso": MidiOutputConfig(1, 33, -1, 1),
    "Chitarra": MidiOutputConfig(2, 27, 2, 4),
    "Fiati": MidiOutputConfig(3, 56, 5, 5),
    "Archi": MidiOutputConfig(4, 40, 6, 8),
}


def validate_midi_output_config(outputs):
    if not isinstance(outputs, Mapping) or set(outputs) != set(MIDI_OUTPUT_ROLES):
        raise ValueError("Configurare un'uscita MIDI per ciascun ruolo")

    channels = set()
    for role in MIDI_OUTPUT_ROLES:
        config = outputs[role]
        if not isinstance(config, MidiOutputConfig):
            raise ValueError(f"Configurazione MIDI non valida per {role}")
        if (
            isinstance(config.channel, bool)
            or not isinstance(config.channel, int)
            or config.channel not in MIDI_OUTPUT_CHANNELS
        ):
            raise ValueError(
                f"Il canale di {role} deve essere MIDI 1-16, escluso il 10"
            )
        if config.channel in channels:
            raise ValueError("Ogni ruolo deve usare un canale MIDI dedicato")
        channels.add(config.channel)
        if (
            isinstance(config.program, bool)
            or not isinstance(config.program, int)
            or not 0 <= config.program <= 127
        ):
            raise ValueError(f"Il programma GM di {role} deve essere tra 0 e 127")
        if (
            isinstance(config.octave_min, bool)
            or not isinstance(config.octave_min, int)
            or isinstance(config.octave_max, bool)
            or not isinstance(config.octave_max, int)
            or not -1 <= config.octave_min <= config.octave_max <= 8
        ):
            raise ValueError(f"La fascia d'ottava di {role} deve essere tra -1 e 8")
    return outputs


def resolve_midi_output(note, outputs, role=None):
    validate_midi_output_config(outputs)
    if isinstance(note, bool) or not isinstance(note, int) or not 0 <= note <= 127:
        raise ValueError("La nota MIDI deve essere compresa tra 0 e 127")

    if role is not None:
        if role not in MIDI_OUTPUT_ROLES:
            raise ValueError(f"Ruolo MIDI non valido: {role}")
        return role, outputs[role]

    octave = note // 12 - 1
    for candidate in MELODY_OUTPUT_ROLES:
        config = outputs[candidate]
        if config.octave_min <= octave <= config.octave_max:
            return candidate, config
    return "Chitarra", outputs["Chitarra"]

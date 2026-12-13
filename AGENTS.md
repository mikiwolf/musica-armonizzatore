# Mappa del progetto

## Architettura
- Python 3.13+; app desktop con Tkinter/ttk.
- Audio e riproduzione: pygame.
- MIDI: mido; calcoli di pitch e timing in modulo Python dedicato.

## File chiave
- `musica-armonizzatore/music_harmonizer_repo/music_harmonizer.py` — GUI, armonizzazione e analisi, sequencer, riproduzione ed export MIDI.
- `musica-armonizzatore/music_harmonizer_repo/sequencer_midi.py` — configurazione e risoluzione pura dei canali/programmi MIDI del sequencer.
- `musica-armonizzatore/music_harmonizer_repo/pitch_timing.py` — calcolo e validazione del timing basato sulle frequenze.
- `musica-armonizzatore/music_harmonizer_repo/tests/test_music_harmonizer.py` — test unitari di app e calcoli musicali.
- `musica-armonizzatore/music_harmonizer_repo/requirements.txt` — dipendenze runtime (`pygame`, `mido`).
- `musica-armonizzatore/music_harmonizer_repo/README.md` — requisiti, uso e istruzioni di distribuzione.
- `musica-armonizzatore/music_harmonizer_repo/README.en.md` — English project overview, setup, MIDI workflow, and contribution guide.
- `.vscode/launch.json` — configurazione VS Code per avviare l'app.

## Comandi rapidi
Eseguire dalla cartella `musica-armonizzatore/music_harmonizer_repo`:
- Build: `pyinstaller --onefile --windowed music_harmonizer.py`
- Lint: `python -m ruff check .` (Ruff non è configurato tra le dipendenze del progetto).
- Test: `python -m unittest discover -s tests`

## Regole operative
- Non leggere l'intero codebase né cartelle irrilevanti (es. `node_modules`, `dist`, `build`).
- Prima di aprire un file, usa grep o la ricerca simboli per individuare solo le righe interessate.
- Per file oltre 150 righe, leggi solo gli intervalli necessari.
- Dopo ogni modifica, aggiorna questo file solo se aggiungi/sposti file o cambia l'architettura.

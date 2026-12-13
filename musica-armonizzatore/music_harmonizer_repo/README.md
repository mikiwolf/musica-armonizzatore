# Music Harmonizer

Repository standalone contenente l'applicazione `music_harmonizer.py` e il modulo matematico `pitch_timing.py`.

## Requisiti

- Python 3.13+
- pygame
- mido

Nella scheda **Note Musicali**, il pulsante **Analizza** mostra le triadi costruite per terze sui gradi della scala. Per le scale di sette note indica qualità, numeri romani e funzione/tendenza armonica, comprese le scale modali; le scale con un diverso numero di note sono descritte senza attribuire loro funzioni tonali standard. La nota `8`, se presente, indica l'ottava e non viene contata come un grado aggiuntivo. Sotto l'analisi sono riportati anche gli accordi e i rivolti del voicing selezionato.

Le formule personalizzate devono iniziare da `1` e inserire i gradi in ordine crescente; `8` indica esplicitamente l'ottava superiore ed è facoltativo.

La scheda **Sequencer** consente di scegliere tonalità, scala, BPM, metro (`4/4`, `3/4`, `5/4`, `8/16` e altri comuni), armonizzazione per terze/quarte/quinte, voicing da tre a cinque note, ottava di lavoro e durata delle note melodiche: intera (`1/1`), minima (`1/2`), semiminima (`1/4`), croma (`1/8`), semicroma (`1/16`) o biscroma (`1/32`). Il menu **Giro armonico** offre preset pop, rock, heavy metal, darkwave, reggae, reggaeton, blues a 12 battute, jazz, turnaround e doo-wop. **Applica dall'inizio** inserisce un solo giro dalla prima battuta; con **Battuta** e **Applica qui** puoi scegliere il punto di inserimento. In entrambi i casi vengono modificate solo le battute occupate dal giro e le altre restano invariate; il preset non viene applicato se non c'è spazio per tutto il giro o se la scala non contiene i gradi necessari. Per esempio, per ottenere il ♭VII del giro rock mixolidio scegli una scala misolidia. I preset forniscono sequenze di accordi, non le caratteristiche ritmiche o di esecuzione dei generi (come il levare reggae o il dembow reggaeton). La durata selezionata determina sia la lunghezza visibile della nota nella griglia sia il Gate MIDI; il Note-On viene micro-shiftato per lasciare il Gate corrispondente a cicli interi della frequenza. Le frequenze sono temperate equabilmente con riferimento A4=440 Hz; a 100 BPM un quarto dura 600 ms. Gli accordi sono denominati con sigle internazionali standard (per esempio `Am`, `Dm9`, `Cmaj9`, `G7`); i voicing estesi e sospesi usano suffissi e alterazioni convenzionali. I menu **Battuta loop** e **Battute loop** selezionano la prima battuta e la lunghezza del loop (da una a quattro battute consecutive); il pulsante **Loop** ripete la selezione finché non si preme **Ferma**. Il loop è supportato dal mixer audio interno. La griglia mostra due ottave per volta, selezionabili da C2 a C7. Le note della scala sono blu scuro e quelle dell'accordo verde chiaro. Trascina il mouse sulla griglia per selezionare un gruppo di note; usa i pulsanti **Copia**/**Incolla** o `Ctrl+C`/`Ctrl+V` (dopo aver armato Incolla, clicca la cella iniziale della destinazione). La scala personale si può scrivere nel formato dei gradi (per esempio `1 2 3b 4 5 6b 7b 8`) e applicare dal sequencer; se non si specifica l'ottava, viene aggiunta automaticamente. La progressione e la melodia supportano fino a 32 battute, visualizzate in pagine da quattro battute con navigazione. Per ciascun accordo calcola la frequenza della fondamentale in temperamento equabile (A4=440 Hz), il Gate corrispondente a cicli interi per la durata della battuta e il Micro-shift che mantiene il Note-Off sul suo confine. Il MIDI Type 1 include nella traccia degli accordi un evento di testo sincronizzato a ogni attacco, con grado e nome dell'accordo; i Note-Off usano la durata Gate convertita in tick. I metadati temporali sono disponibili in `sequencer_channel_metadata`, per traccia. La sequenza può essere ascoltata o esportata come MIDI con tracce separate per accordi e melodia.

### Scala di Shepard e dinamica MIDI

Nel sequencer, apri la scheda **Dinamica Shepard** (oppure usa il pulsante **Dinamica** accanto ai comandi di esportazione) per configurare e visualizzare in anteprima la scala di Shepard. Puoi scegliere la sorgente (**scala**, **accordi** o **entrambe**), la direzione ascendente/discendente e il numero di step (da 1 a 32; predefinito 16). Il campo **Step in anteprima** seleziona lo step mostrato.

La curva a campana calcola una velocity distinta per ogni ottava attiva; il centro si sposta con gli step e la direzione, così la dinamica cambia mentre le note avanzano. La scheda mostra in tempo reale le velocity di anteprima per gli offset d'ottava da -2 a +2. I parametri predefiniti sono velocity minima `12`, massima `120`, centro `0` e ampiezza `1.2` ottave. La velocity accetta valori MIDI da `1` a `127`; il centro selezionabile va da `-2` a `+2` e l'ampiezza da `0.3` a `3.0` ottave. Il pulsante **Esporta scala Shepard con questa dinamica** applica i valori selezionati al file MIDI: ogni `note_on` conserva la velocity calcolata per la propria ottava e il relativo `note_off` ha velocity `0`.

Le funzioni `generate_shepard_step` e `generate_shepard_sequence` espongono i parametri `min_vel`, `max_vel`, `central_octave` e `spread`; il metodo `genera_midi_shepard` li usa anche nell'esportazione. Gli intervalli predefiniti sono cinque ottave (`-2`…`+2`) con un semitono di avanzamento per step.

Il toggle **Open Voicing (Anti-battimenti)** è disattivato per default e preserva il voicing close standard. Quando è attivo, terze e tensioni compatibili vengono spostate di un'ottava verso l'alto nel limite 0-127; le note trasposte usano frequenza raddoppiata, durata proporzionalmente dimezzata e timing Gate/Micro-shift ricalcolato. Timeline, testualità MIDI e note esportate condividono lo stesso voicing aperto.

Nel riquadro **Scala attiva in gradi**, il campo mostra sempre la scala selezionata in notazione a gradi (per esempio `1 2 3b 4 5 6 7b 8`) ed è modificabile. Per usare una scala personalizzata, modifica i gradi e premi **Applica scala personale**.

Il pulsante **Copia/incolla battute** copia e sostituisce intervalli completi del sequencer, includendo note, durate, accordi (anche alterati), durate degli accordi e pause. Inserisci `c<inizio>t<fine> v<inizio>t<fine>` (per esempio `c1t4 v8t12`); gli intervalli includono entrambe le battute e devono rientrare nelle 32 battute. Se la destinazione è più lunga, il pattern sorgente viene ripetuto ciclicamente; se è più corta, viene troncato. L'intervallo sorgente viene acquisito prima della modifica, quindi anche intervalli sovrapposti sono gestiti correttamente.

La corsia superiore del piano roll mostra la timeline degli accordi, allineata alle battute e alla griglia ritmica. Lo spazio tratteggiato indica la pausa iniziale; il blocco mostra nome, offset e durata dell'accordo. Trascina il centro per spostare l'attacco mantenendo la durata, il bordo sinistro per cambiare insieme attacco e durata, oppure il bordo destro per modificare solo la durata. Il trascinamento si aggancia ai sedicesimi, non esce dai limiti della battuta e mantiene una durata minima di 1/16. I cambiamenti aggiornano i menu e sono applicati alla riproduzione e all'esportazione MIDI; viceversa, modificare i menu ridisegna subito la timeline.

Per ogni battuta puoi impostare la **durata dell'accordo** da 1/16 fino alla durata della battuta e la **pausa prima dell'accordo** da nessuna pausa fino a una battuta intera, entrambe con incrementi di 1/16. Se pausa e accordo insieme superano la battuta nel metro selezionato, il sequencer segnala l'incompatibilità e non genera il MIDI. Il micro-shift di fase può posticipare leggermente l'attacco per mantenere il Gate dell'accordo sulla durata scelta.

Nella progressione puoi inserire fino a **16 accordi per battuta** dai controlli grafici oppure con **Inserisci progressione (testo)**, specificando insieme fino a **32 battute** con gradi numerici separati da spazi, per esempio `1t4(2 4 5) 8t16(2 4 3 5 1)`. Il range `inizio t fine` è inclusivo e ripete la lista di accordi in ogni battuta indicata. I suffissi `b` e `#` abbassano o alzano di un semitono tutte le note dell'accordo del grado indicato, preservandone la qualità. Le battute non indicate restano invariate; le parentesi vuote (`4()` o `1t5()`) cancellano gli accordi dalle battute indicate. Il prompt distribuisce automaticamente la durata di ogni battuta in sedicesimi tra gli accordi (le durate differiscono al massimo di un sedicesimo) e non inserisce pause. Il limite effettivo dipende anche dal metro: ogni accordo occupa almeno un sedicesimo. I controlli grafici permettono di regolare selezione, durata e pausa per ogni slot; la timeline mostra i blocchi e consente di spostarli o ridimensionarli a sedicesimi. Ascolto, loop ed esportazione MIDI includono tutti gli accordi inseriti; una battuta senza accordi resta silenziosa.

### Cadenze di tritono e di servizio

Nel riquadro **Progressione**, scegli una voce dal menu **Cadenza** e premi **Apri nel prompt**. Il testo viene precompilato: puoi modificarlo, aggiungere altre battute o usare `2()` per svuotare la seconda battuta; conferma il prompt per applicarlo.

- **Tritono: 5b → 1**: `1(1 4 2 5b 1)`
- **Tritono: ii–V–bII–I**: `1(2 5 5b 1) 2(1)`
- **Tritono su due battute**: `1(1 6 2 5b) 2(1 4 2 5b)`
- **Doppio passaggio cromatico**: `1(1 4 5 5b 1)`
- **Approccio di servizio 4# → 1**: `2(2 4# 1)`
- **Passaggio 4# → 5 → 1**: `1(1 6 4# 5) 2(1)`
- **Approccio 5# → 6 → ii → V**: `1(1 5# 6 2) 2(5 1)`
- **Approccio cromatico misto**: `1(1 2# 3 4 4# 5 5b 1)`

Il selettore **Giro armonico** e i preset modali, come **Rock mixolidio**, restano separati e invariati.

Il preset armonico può essere applicato anche da una battuta specifica usando il campo **Battuta** e il pulsante **Applica qui**. Il giro viene inserito una sola volta e non viene troncato: se non ci sono abbastanza battute libere fino alla fine della sequenza, l'operazione viene rifiutata senza modificare la progressione.

I MIDI generati per ascolto o salvataggio vengono conservati in una cartella temporanea della sessione e rimossi alla chiusura dell'applicazione; anche il mixer audio viene rilasciato.

## Sincronizzazione pitch/timing

Il modulo `pitch_timing.py` espone `calculate_pitch_timing`, una funzione indipendente dalla GUI. Dato un offset di semitoni da La4 oppure un numero MIDI assoluto, collega frequenza e BPM con il temperamento equabile (default La4=440 Hz e tempo master=100.3 BPM), calcola le suddivisioni richieste e l'offset/deriva rispetto alla griglia master. Per esempio:

```python
from pitch_timing import calculate_pitch_timing

result = calculate_pitch_timing(-12, beats_without_realign=8)
print(result["frequenza_hz"], result["bpm"], result["deriva_totale_ms"])
```

Il risultato include le suddivisioni `1/4`, `1/8.`, `1/8`, `1/8T`, `1/16` e `1/32`, espresse in millisecondi. L'offset singolo è la durata del quarto della nota meno quella del quarto master; la deriva è l'offset moltiplicato per il numero di battiti senza riallineamento. La funzione rifiuta input non finiti, note MIDI fuori range e valori frazionari che non corrispondono a una nota MIDI intera. `validate_pitch_timing_reference_points()` verifica i riferimenti La3, La4 e La5.

## Cronologia delle Modifiche

- 2026-12-13: aggiunta la scheda **Dinamica Shepard**, con curva a campana MIDI configurabile, anteprima per step e parametri integrati nell'esportazione.
- 2026-11-18: aggiunti fino a quattro accordi sequenziali per battuta, con durata e pausa indipendenti, timeline interattiva e MIDI/loop multaccordo.
- 2026-11-16: integrata la timeline accordale nel piano roll, con pausa e durata visibili e spostamento/ridimensionamento via mouse quantizzati a 1/16.
- 2026-11-16: compattata l'impaginazione del sequencer e riposizionati i comandi di registrazione, copia/incolla e loop sopra il piano roll.
- 2026-11-15: aggiunto il modulo indipendente per mappare semitoni/frequenze su BPM, suddivisioni ritmiche e deriva rispetto alla griglia master.
- 2026-11-15: aggiunti al sequencer preset di giri armonici per pop, rock, heavy metal, darkwave, reggae, reggaeton, blues, jazz, turnaround e doo-wop, applicabili una sola volta senza alterare le battute successive.
- 2026-11-15: aggiunti controlli per battuta della durata accordale (intero–ottavo) e della pausa precedente (nessuna–metà), con validazione sul metro e applicazione a riproduzione, loop ed esportazione MIDI.
- 2026-11-15: aggiunta l'applicazione dei giri armonici a partire da una battuta selezionata, preservando gli accordi fuori dal giro e verificando che il preset entri nella sequenza.

## Installazione

```bash
pip install -r requirements.txt
```

## Visual Studio Code

Il workspace consiglia le estensioni Microsoft **Python** e **Python Debugger**. Se hai installato **Python Preview**, puoi rimuoverla: è deprecata e non è necessaria per eseguire il progetto. Per avviare l'app dal pulsante di VS Code, apri **Run and Debug** e seleziona la configurazione **Music Harmonizer**. Se non hai ancora selezionato un interprete Python, scegli quello dell'ambiente virtuale del workspace o installa le dipendenze indicate sopra.

## Licenza

Copyright (C) 2026 Mikiwolf. Questo progetto è distribuito secondo i termini della **GNU General Public License, versione 3 o successiva** (GPL-3.0-or-later). Consulta [LICENSE](./LICENSE) per il testo completo.

## Uso

```bash
python music_harmonizer.py
```

Nelle schede **Scale Predefinite**, **Note Musicali** e **Sequencer**, trascina i divisori visibili tra le sezioni per regolarne lo spazio. Nel sequencer i comandi di riproduzione restano associati alla griglia.

Nel **Sequencer**, usa **Note (testo)** per inserire la melodia per battuta, per esempio `1t6(6 14 18 22) 7t10(1 3 5 7)`. Il range `inizio t fine` è inclusivo e ripete le note in ogni battuta indicata. I gradi da 1 a 24 seguono la scala selezionata e, quando necessario, proseguono nelle ottave superiori; `#` e `b` alzano o abbassano il grado di un semitono. Sono ammesse fino a 32 note per battuta, distribuite uniformemente su tutta la battuta e adattate al metro selezionato. Le battute omesse restano invariate; `3()` svuota la melodia della terza battuta.

Il pannello **Timing rubato** imposta il target e il numero di gradi: il BPM globale deriva dalla tonica selezionata usando A4=440 Hz e 100.3 BPM; le durate dei singoli toni di accordi e melodia scalano geometricamente da 1/1 fino al target sul grado N e restano al target oltre N.

## Creazione di un eseguibile Windows

```bash
pip install pyinstaller
pyinstaller --onefile --windowed music_harmonizer.py
```

L'eseguibile verrà creato nella cartella `dist/`.

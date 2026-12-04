# Chappie 1.0 Abnahme- und QA-Matrix

Dieses Dokument ist der verbindliche Arbeitsstand fuer die 1.0-Abnahme. Der
unterstuetzte 1.0-Betriebsmodus setzt einen vom Betreiber vorsortierten und
inhaltlich zusammengestellten Quellenordner voraus: Nach dieser Auswahl darf
`auto allow` verwendet werden. Chappie behauptet fuer beliebige rohe
Massendaten weder automatische Relevanzklassifikation noch semantische
Perfektion. Ein grüner Pytest-Lauf allein gilt nicht als Release-Freigabe.

## Latest recheck (2026-12-04; technische Fixbasis `0b8d9fe`)

Diese aktuelle Bilanz dokumentiert den technischen Kandidaten, nicht eine
menschliche Semantikfreigabe. Der source-gebundene Handoff ist immer nach dem
letzten Quellcommit zu erzeugen; bei jeder späteren Quelländerung wird er
erneut an den vollständigen Endstand gebunden.

- Der breite lokale Builderlauf v43 erzeugte 4.826 Units aus dem
  operator-kuratierten Quellenbestand. Das Builder- und Source-Span-Validation
  meldet jeweils `status=ok`, 0 doppelte IDs und 0 inkonsistente Chunk-Gruppen.
  Die neue Boundary-Provenienz ist explizit: 2.279 Units haben sichere Parent-
  Start- und Endgrenzen, 1.963 eine unsichere Parent-Startgrenze, 479 eine
  unsichere Parent-Endgrenze und 105 beides unsicher.
- Das aktuelle Quality-Gate v51 behält alle 4.826 Units fail-closed zur
  weiteren Verarbeitung: 1.006 `accepted`, 3.820 `review`, 0 `rejected`.
  Es routet 2.068 unsichere Parent-Starts, 584 unsichere Parent-Enden, 1.401
  Boundary-Fälle, 906 interne Wiederholungsverdachte und 257 unvollständige
  Satz-/Klauselenden in Review. Die interne Duplikatprüfung ist bewusst ein
  Hochsignal-Detektor und ersetzt keine menschliche Bedeutungsprüfung.
- Das aktuelle release-ready Review-Packet v52 enthält 220 Items: 200 reale,
  deterministisch akzeptierte Nicht-Control-Units, 10 positive Controls und 10
  absichtlich negative Review-Controls. Alle 220 Entscheidungen sind
  `pending`; Preflight und Packet-Validierung sind `ok` (210 clean, 10 risk),
  aber `human_gate=blocked` und `promotion=blocked`. Packet-SHA256:
  `e6bc219ce2e2cf7846798fd841ad2a1feb75592628e9bfb9e71bce400370aada`;
  Records-SHA256:
  `31261d71cfc361951eeca5f55c6b824dd83019ab274d06689dc5e7100c38e98a`.
- Die unabhängige automatisierte Gegenprüfung des früheren Packets fand echte
  Fehlerklassen: innerhalb einer Unit wiederholte Blöcke, abgeschnittene
  subordinate Klauseln und Parent-Spans, die mitten in Satz oder Klausel
  beginnen bzw. enden. Der aktuelle Builder bewahrt Start- und Endgrenzen auf;
  Quality-Gate und Packet-Builder routen diese Fälle fail-closed. Die
  Agenten-/Automationsspuren sind ausdrücklich `automated_only`; sie zählen
  nicht als Reviewer A/B, Control-Gold oder Tiebreaker.
- Der Review-Gate-Code prüft fail-closed unabhängige Sessions,
  Entry-Identitäten, Zeitstempel, Attestation- und Content-Hashes,
  vollständige JSONL-Evidenz, Control-Gold-Urheberschaft und die feste
  Untergrenze von 200 akzeptierten realen Nicht-Controls. Attestations sind
  eine operative Auditspur, kein kryptographischer Identitätsbeweis.
- Eine aktuelle Packet-Stichprobe fand einen False Positive des Klausel-Detektors
  bei einem vollständigen Satz mit terminalem `that`. Commit `0b8d9fe` entfernt
  dieses schwache Signal; echte dangling clauses bleiben Review-pflichtig. Der
  Handoff vergleicht Control-Gold nun nur noch über Entscheidung und fünf
  Rubrikdimensionen, nicht über Reviewer-Metadaten. Ein vollständiger Fixture-
  Handoff mit korrektem Agreement passiert diesen Gate-Pfad jetzt mit
  `human_gate=pass`; der reale Goldstandard bleibt mangels echter Reviewer
  weiterhin `blocked`.
- Nach den aktuellen Änderungen bestehen Root-Pytest mit `637 passed, 1
  skipped`, `testsuite.py` mit `558 passed` und die Data-Curator-Tests mit `79
  passed`. Der aktuelle source-only Download-Kandidat `0.9.0-rc12` enthält 614
  Dateien, davon 33 bewusst ausgeschlossene interne/Legacy-Dateien.
- Der erste Frischinstallationsversuch deckte einen echten CUDA-Dependency-Bug
  auf: die unbeschränkte `llm`-Abhängigkeit installierte Torch `2.14.1+cu130`,
  während CTranslate2/faster-whisper `libcublas.so.12` benötigt; der GPU-Smoke
  scheiterte daher trotz sichtbarer GPU. Der Fix pinnt Linux/x86_64 in `llm`
  und `training` auf Torch `2.9.1`/CUDA 12.8.
- Der korrigierte Download-Kandidat wurde danach mit
  `bootstrap_chappie.py --skip-system --pip-extra llm --pip-extra llama` in
  einer frischen Venv installiert: Rust-Builds, Torch `2.9.1+cu128`,
  Transformers, BitsAndBytes, `llama-cpp-python 0.3.38` und Chappie wurden
  installiert; `pip check` ist sauber. Der separate llama.cpp-CPU-Bundle-
  Installer und der echte TTY/tmux-Start ohne `--allow-cpu` waren ebenfalls
  erfolgreich.
- Der CUDA-Nachweis wurde im aktuellen Arbeitsstand erneut direkt ausgeführt:
  `torch=2.9.1+cu128`, `torch.version.cuda=12.8`,
  `torch.cuda.is_available=True`, GTX 1660 Ti, ein echter CUDA-Tensor-Smoke
  mit Ergebnis `[2.0, 4.0]` und `ctranslate2_cuda_devices=1`. Danach lief
  `scripts/test_suite.py --run 4,5 --yes --gpu-smoke-media
  storage/tmp_audio_clip.wav --gpu-smoke-engine faster-whisper` mit Exit 0;
  direkter Transcribe-Smoke und Pipeline-Smoke meldeten beide `[OK]`,
  `engine=faster-whisper`, `model=tiny`, `device=cuda` und
  `compute_type=float32` in den JSONL-Artefakten. Ein GPU-Test mit PDF bleibt
  fail-closed und darf keine CUDA-Verarbeitung vortäuschen.
- `nvidia-smi` sieht die GTX 1660 Ti mit 6 GiB; Diagnostics meldet
  `STATUS: HEALTHY`. Lokale `.venv/bin/cargo` und `.venv/bin/rustc` werden vor
  Systemtools verwendet. Ein kleiner realer Full-Pipeline-Lauf lief zuvor bis
  `pipeline_complete`, ohne Extract-Fehler oder Engine-Fallback; dieser Lauf
  ist ein CUDA-/Pipeline-Nachweis, aber kein semantischer Qualitätsnachweis.
- Der source-gebundene Handoff ist nach dem letzten Quellcommit neu zu erzeugen
  und zu validieren. Erwartet werden `status=ok` für die technische
  Validierung, aber weiterhin `human_gate=blocked` und `promotion=blocked`,
  solange Reviewer A/B, separat verfasstes Control-Gold, Agreement und
  gegebenenfalls der Tiebreaker fehlen. Der absichtliche `1.0.0`-Dry-Run muss
  deshalb fail-closed mit Exit 2 enden.
- Optionale Source-Reports werden nur akzeptiert, wenn sie den exakten
  SHA256-Hash der reviewten JSONL-Records tragen; ein fremder oder nachträglich
  untergeschobener Report wird vom Handoff-Builder und Validator abgewiesen.
  Die aktuelle Handoff-Variante verwendet deshalb ausschließlich die direkte
  Source-Inventory-Bindung des Packet-/Records-Laufs.
- Es wurde weder gepusht noch getaggt oder veröffentlicht. Die technische
  Basis ist belastbar; die vollständige 1.0-Abnahme und jede Behauptung
  semantischer Perfektion sind weiterhin nicht erreicht.

## Historical recheck (older snapshot, retained for audit history)

Diese Bilanz ersetzt für den aktuellen Stand die älteren v12- und Installer-
Snapshots weiter unten. Sie dokumentiert den reparierten Codezustand, nicht
eine menschliche Semantikfreigabe.

- Der breite lokale Builderlauf verarbeitete 99 Quelleneinträge. 96 identische
  Bytequellen wurden dedupliziert und 3 beschädigte Quellen vor dem Chunking
  quarantänisiert. Es entstanden 4.826 Units; das Quality-Gate mit einer
  reproduzierbaren `max-chars`-Grenze von 4.000 behielt alle, stufte 3.165 als
  `accepted`, 1.661 als `review` und 0 als `rejected` ein. Die strukturelle
  Prüfung fand 0 doppelte IDs sowie 0 unvollständige oder inkonsistente
  Chunk-Gruppen. Die 39 erwarteten Hard-Boundary-Fälle bleiben mit
  `review_boundary` explizit in Review.
- Der aktuelle Code liest JSONL- und Textquellen bei ungültigem UTF-8
  fail-closed, quarantänisiert ersetzte Zeichen vor dem Chunking, bewahrt
  verschachtelte Parent-Spans ausdrücklich als `source_chunk_*`-Metadaten und
  dedupliziert stabile JSONL-Input-Records. Parent-spezifische Identitäten
  verhindern kollidierende Unit-IDs und Chunk-Gruppen; Python- und Rust-
  Fallbacks bewahren dieselbe Citation-/Excerpt-Hash-Provenienz. Der
  Validator meldet zusätzlich ungültiges UTF-8, doppelte Child-Indizes und
  fehlerhafte Parent-Koordinaten als Review statt sie zu ersetzen oder zu
  verschlucken.
- Der neue hashgebundene 220er-Handoff liegt als reproduzierbare Vorlage in
  `quality_fixtures/broad_v13_gold_220_manifest.example.json` und
  `quality_fixtures/broad_v13_review_handoff_manifest.example.json`.
  Packet und vollständige Records sind an den Source-Commit
  `1ff7e193cb80e4882a146be74c0c0f1e486f5f87` gebunden. Packet-SHA256 ist
  `f8052cdff5eb4e3d692021039db822fb3e7812b8da60ca898e87a17c2f45b386`,
  Records-SHA256
  `ffffe616a96de640dedefc493e3a994f64b384adc07c855106f0c3aa18d2f81b`.
  Die deterministische Vorprüfung ist `ok` (159 Risiko-, 61 saubere
  Einträge), aber alle 220 Entscheidungen sind `pending`; Reviewer A,
  Reviewer B, Control-Gold, Agreement und ein möglicher Tiebreaker fehlen.
  `human_gate` und `promotion` bleiben daher `blocked`.
- Die aktuellen Regressionen bestehen mit Root-Pytest `595 passed, 1 skipped`
  und `testsuite.py` `520 passed`; die Rust-Unit-Suiten bestehen mit 8 bzw. 5
  Tests.
- Der Clean-Download-Kandidat `0.9.0-rc5` wurde aus Commit
  `9864a13358d6d6efb70194adf38414a3960fca0c` exportiert (608 enthaltene,
  33 bewusst ausgeschlossene Dateien). In einer wirklich frischen Venv
  installierte der Bootstrap die Basisanforderungen, baute beide Rust-Engines
  und `llama-cpp-python 0.3.38`; `pip check` war sauber. Der geprüfte
  CPU-llama.cpp-Pin `b12400` meldete seine Version erfolgreich. In genau
  dieser Venv bestanden `pytest` mit `581 passed, 11 skipped` und
  `testsuite.py` mit `514 passed, 5 skipped`; die Skips sind optionale
  Abhängigkeiten, nicht Testfehler. Diagnostics meldeten `STATUS: HEALTHY`.
  LLM-Interface, policy-deaktiviertes LLM-Front, Offline-Lite-Pipeline mit
  Stub-Training und der echte TTY-Start über
  `scripts/run_chappie_tmux.py -- --mode cli` liefen erfolgreich; Menü,
  Sidebar und Shutdown waren sichtbar, der TTY-Lauf endete mit Exit 0 und
  ließ die bestehende Nutzer-Tmux-Session unangetastet. Der Kandidat wurde
  danach auf die vier vorgesehenen `storage/*.example.*`-Dateien bereinigt;
  Modelle und generierte Laufzeitdaten sind nicht Bestandteil des Exports.
- Das zu diesem Kandidaten neu gebundene Runtime-Handoff validierte sich mit
  `status=ok`, `human_gate=blocked`, `promotion=blocked`; Manifest-SHA256:
  `e8bfa00bb737e94b2831f87d0858d13cbef8cc3f08fbcbc457ff73b025b8134e`.
- Der isolierte Source-only-Kandidat `0.9.0-rc4` wurde aus Commit
  `97538bb7d59c387de43b487bd0e6752efa617334` exportiert (608 enthaltene,
  33 bewusst ausgeschlossene Dateien). In einer frischen Venv baute der
  Bootstrap beide Rust-Engines und `llama-cpp-python 0.3.38`; `pip check` war
  sauber, `llama-cli` wurde aus dem verifizierten CPU-Pin `b12400` installiert,
  und Diagnostics meldeten `STATUS: HEALTHY`. Im exportierten Baum bestanden
  `pytest` mit `581 passed, 8 skipped` und `testsuite.py` mit
  `514 passed, 2 skipped`; die Rust-Unit-Suiten bestanden mit 8 bzw. 5 Tests.
  LLM-Interface, deaktiviertes LLM-Front, Offline-Lite-Pipeline und der echte
  TTY-Start über `scripts/run_chappie_tmux.py -- --mode cli` liefen erfolgreich;
  Menü und Sidebar wurden sichtbar gerendert, der TTY-Lauf endete mit Exit 0
  und ließ die bestehende Nutzer-Tmux-Session unangetastet.
- Ein paralleler Debug-Rustlauf wurde wegen vollem `/tmp` kontrolliert
  abgebrochen; nach der Bereinigung ausschließlich unserer expliziten
  Temp-Targets wurden die Rust-Tests mit getrennten `/dev/shm`-Targets grün
  wiederholt. Das ist eine dokumentierte Maschinenressource, kein
  Chappie-Funktionsfehler.
- Der absichtliche `1.0.0`-Dry-Run wurde mit Exit 2 blockiert, weil noch kein
  vollständiger Human-Handoff und kein Promotion-Report vorliegen. Es wurde
  weder gepusht noch getaggt oder veröffentlicht. Ein technischer Kandidat
  ist damit belastbar, die vollständige 1.0-Abnahme und die Behauptung
  semantischer Perfektion aber weiterhin nicht erreicht.

## Release-Gate

Die kuratierte 1.0 darf erst vorbereitet werden, wenn jeder fuer diesen
Betriebsmodus erforderliche Punkt entweder mit einem reproduzierbaren Test
belegt oder als externe Grenze dokumentiert ist. Fuer den bewusst begrenzten
operator-kuratierten Betriebsmodus ist die semantische Zwei-Reviewer-Pruefung
eine externe Grenze. Fuer die hier angestrebte vollstaendige 1.0-Abnahme und
jede Behauptung semantischer Perfektion bleibt der Goldstandard mit 200 realen
Units plus 20 Controls, zwei Reviewern und Tiebreaker jedoch ein offener
Gate-Punkt.

### A. Reale CLI und Menues

- [x] Exakter Startpfad `python3 scripts/run_chappie_tmux.py -- --mode cli`
      in einer frischen TTY-Session.
- [x] Jeder Startmenue-Ordner und jedes Leaf wird vom echten Renderer und der
      echten Navigation aufgesucht; die Matrix prueft alle 34 Leaf-Dispatches
      sowie leere, ungueltige Eingaben, `back` und `q` ohne Seiteneffekte.
- [x] Jede sichtbare Settings-Untermenue-Option wird in `de` und `en` mit
      gueltigen, leeren, null/negativen und nichtnumerischen Werten durchlaufen;
      externe Aktions-Untermenues bleiben als serviceabhaengige Grenze markiert.
- [x] Jede Settings-Untermenue-Ebene wird mit `q`, leerer und ungueltiger
      Eingabe geprueft; Startmenue, Hub-Pairing und verschachtelte Settings
      behandeln EOF/Ctrl-C kontrolliert.
- [x] Kritische Settings-Toggles werden aus beiden sichtbaren Zustaenden heraus
      geprueft; Speichern und Abbrechen sind getrennte Tests.
- [x] Numerische Settings-Felder werden mit leerem, gueltigem, null/negativem
      und nichtnumerischem Wert geprueft; nicht anwendbare Extremwerte bleiben
      als explizite CLI-/Service-Grenzen dokumentiert.
- [x] Sprachvarianten `de` und `en` fuer alle Menues mit unterschiedlicher
      Darstellung.
- [x] TTY und Non-TTY-Verhalten fuer die getesteten Prozessstarter; der
      interaktive Non-TTY-CLI-Aufruf bricht kontrolliert mit Exit 2 und
      TTY-Hinweis ab, nichtinteraktive Modi laufen ohne versteckte tmux-Pane
      mit geerbtem stdout/stderr und ueberspringen den Jetson-Prompt; echte
      neue TTY-tmux-Sessions werden nach dem Exit-Marker aufgeraeumt.
- [x] Keine Child-Aktion beendet bei Abbruch ungeplant die Eltern-CLI.

### B. Runtime, Installer und Backends

- [x] `bootstrap_chappie.py` in bestehender und frischer Venv; der Standardpfad
      loest Cargo/Rustc aus PATH, Venv oder ~/.cargo auf, holt beide Crates mit
      `cargo fetch --locked` und baut sie reproduzierbar mit
      `cargo build --release --locked --offline`. `--skip-rust` ist nur fuer
      explizite Minimal-/Testumgebungen vorhanden; Mindestversion Rust/Cargo
      1.75 wird vor dem Build geprueft und apt installiert `python3-venv`.
- [x] Systemdependency-Dry-Run und bereits installierte Abhaengigkeiten.
- [x] Diagnostics ohne falsche positive/negative Backendmeldung.
- [x] `--pip-args` gilt fuer Pip-Upgrade, Basisrequirements und Extras; ohne
      explizite Cache-Option setzt Bootstrap `--no-cache-dir`. Der Installer
      prueft den freien Platz fuer Venv und temporäres Dateisystem vor dem
      Start (inklusive Extra-spezifischer Mindestwerte) und bietet nur mit
      `--allow-low-disk` einen sichtbaren unsicheren Override.
- [x] Der aktuelle 220er-Goldstandard ist als hashgebundene Übergabe in
      `quality_fixtures/broad_v13_review_handoff_manifest.example.json`
      dokumentiert; Builder und Validator halten die zwei unabhängigen
      Reviewer-Spuren, die separat erstellte Control-Gold-Datei, den möglichen Tiebreaker und den Agreement-Report
      offen, statt fehlende Human-Evidenz zu simulieren.
- [x] `scripts/prepare_public_release.py` verweigert die finale Version
      `1.0.0`, solange keine bestandene Handoff-Validierung und kein
      erfolgreicher Promotion-Report mit Packet-/Records-/Control-Gold-Bindung
      vorliegen. Vor dem Staging validiert der Exporter das Handoff-Manifest
      und die gebundenen Dateien erneut, rechnet die Promotion frisch nach und
      verlangt den exakten Source-Commit; ein Kandidatenexport kann separat mit
      einer RC-Version geprüft werden.
- [x] Rust `chunk` und `dedup`: Build, Format, Unit-Smoke und reale Pipeline
      (Chunk: 6, Dedup: 5 Unit-Tests);
      beide `Cargo.lock`-Dateien sind Teil des Quellbaums. Der Chunker nutzt
      den Tokenizer, wenn vorhanden, und hat ohne Tokenizer einen
      deterministischen Whitespace-Fallback. Nur wenn das Rust-Binary nicht
      gebaut werden kann, wird der sichere Python-Fallback im Run-Report
      protokolliert; der direkte Rust-Wrapper schaltet nie still um.
- [x] Deterministische Pipeline: scan bis train, fail-closed Fehlerpfade,
      Review-Filter sowie Resume mit DB-/Input-/Export-Hashen sind getestet.
- [x] Lokales Qwen-2.5-3B-Training mit explizitem Real-Training (1 Epoche,
      3 Schritte, lokales Modell, GPU, Adapter- und Report-Erzeugung).
- [x] llama.cpp CLI und Python-Binding mit kleinem GGUF-Smoke; CUDA-, CPU-
      und GLIBC-Grenzen separat dokumentieren. Der Installer akzeptiert die
      legitimen internen Symlink-Ketten des gepinnten Archivs, weist absolute
      und externe/traversierende Links aber weiterhin fail-closed ab.
- [x] Diagnostics meldet llama.cpp nur dann als verwendbaren Adapter, wenn
      `llama-cli`, `main` oder `llama` tatsaechlich aufloesbar ist; ein bloss
      importierbares Python-Binding wird separat ausgewiesen.
- [x] Synthetischer Video-Smoke mit ffmpeg/ffprobe, Audio-Preextract,
      faster-whisper und Resume-/Qualitätsmetadaten; niedrige Decoder-
      Konfidenz wird als `review` markiert und nicht als semantischer Beweis
      behandelt.
- [x] Transformers-Pfad mit lokalem Qwen-3B-4-bit-Inferenz-Smoke; GPU-OOM und
      fehlende lokale Modelle werden als klare Fehler behandelt. Der lokale
      Mistral-7B-Vollpräzisionspfad bleibt auf dieser 6-GB-GPU eine dokumentierte
      Speichergrenze und wurde nicht als Erfolg simuliert.

### C. Teaching Units

- [x] Betriebsgrenze der 1.0 dokumentiert: Der Betreiber stellt den
      Quellenordner vorab zusammen und entscheidet danach ueber `auto allow`.
      Fuer Full-Training kann `--pipeline-operator-curated` diese
      Quellenentscheidung als Freigabebasis protokollieren; deterministische
      Unit-Gates bleiben aktiv. Das ist kein automatischer Relevanzklassifikator
      und keine semantische Human-Review fuer beliebige Rohdaten.

- [x] Gold-Dokumente mit erwarteten Kernaussagen, Zitaten und Quellenpfaden.
- [x] Jede historische Quelle vollstaendig verarbeitet oder mit begruendeter
      Liste als nicht verarbeitet markiert. Der breite lokale Builder-Audit
      verarbeitet 2.598/2.627 Quellen; die verbleibenden 29 Dateien sind mit
      Bytezahl, SHA-256 und enger Klassifikation (`resource_pointer`,
      `course_placeholder`, `platform_metadata`, `question_stub`) im Artefakt
      `quality_fixtures/broad_v6_source_coverage.example.json` erfasst. Damit
      betraegt die deterministische Inhaltsabdeckung 1.0; das ersetzt keine
      semantische Review der erzeugten Units. Der Curator-Export weist zudem
      1.879 ingestierte Quellen ohne Review-Entscheidung aus.
- [x] Jede neu erzeugte Unit hat stabile Source-ID, Datei, Abschnitt/Offset,
      Hash und Transformationsherkunft.
- [x] Zitate/Auszuege bleiben wortgetreu; Abweichungen werden markiert.
- [x] Strukturvalidator, Qualitaetsgate und Quellenfidelitaet laufen getrennt.
- [x] Semantische Grenze fuer den kuratierten 1.0-Betriebsmodus dokumentiert:
      Das deterministische Gate misst Struktur, Evidenz und Lexik; die
      inhaltliche Vorauswahl liegt beim Betreiber. Semantische Wahrheit wird
      nicht simuliert und nicht als automatisch garantiert behauptet.
- [x] Das Fixture-Gold-Set und eine formale 12-Unit-Fidelity-Stichprobe sind
      mit expliziten Rubrikentscheidungen dokumentiert.
- [x] Der Review-Auswerter misst gemeinsame Stichprobe, beobachtete
      Übereinstimmung, Cohen-Kappa, Rubrikdimensionen und Adjudication; fehlende
      Reviews bleiben fail-closed.
- [x] Der Packet-Builder unterstützt für die Goldstichprobe eine deterministische
      Stratifizierung und explizite akzeptierte Kontrollfälle; die Auswahl selbst
      setzt keine Review-Entscheidung.
- [x] Der interaktive Reviewer speichert nach jeder vollständig bewerteten Unit
      atomar und beendet sich bei EOF/`q` ohne Teilentscheidung; zwei getrennte
      Reviewer-Dateien bleiben Voraussetzung für das Gate.
- [x] Der interaktive Gold-Review kann die vollständige, hashgebundene JSONL-
      Evidenz laden (`--records`), prüft Packet-Präfixe, Quellenhashes und
      fehlende IDs und bindet beide Reviewer-Dateien an denselben
      `records_sha256`. Ohne diese Volltextspur bleibt eine gekürzte Anzeige
      ausdrücklich ungeeignet als Vollständigkeitsbeweis.
- [x] Der Reviewer kennzeichnet seine Dateien als
      `reviewer_kind=human_independent`; der Agreement-Gate lädt bei
      `--records` alle Packet-IDs, prüft jede Volltext-Evidenz und verwirft
      einzelne Entscheidungen ohne `full_jsonl_record`-Bindung oder mit
      gekürzter Evidenz.
- [x] Eine deterministische, nicht-promotende Packet-Vorprüfung misst
      Quellenstützung, Quellen-/Ausgabedeckung, Kürzungen, Provenienzform,
      Quality-Flags und Duplikatrisiken; sie kann dieselben Kennzahlen mit
      `--records` gegen vollständige, hashgebundene Evidenz berechnen. Ihr
      diagnostischer `preflight_status` kann `ok` sein; eine Promotion bleibt
      unabhängig davon immer `blocked`, bis das Human-Gate bestanden ist.
- [x] Eine lokale, checkpoint-fähige LLM-Triage hydratisiert vollständige
      JSONL-Evidenz, bindet Packet- und Quellen-Datei-Hashes, bleibt bei
      Unsicherheit pending und kennzeichnet ihre Ergebnisse als
      `automated_llm`; ein eigener `human-gate` verhindert die
      Verwechslung mit unabhängiger menschlicher Abnahme.
- [x] Eine fail-closed Promotion-Brücke übernimmt nur nach bestandenem
      Zwei-Reviewer-Gate ausdrücklich `quality_status=accepted`-Units mit
      vollständiger Provenienz und Volltext-Evidenz sowie separat gebundenen
      Solllabels für alle Kontrollfälle. Die feste Release-Untergrenze von
      220 Packet-Items (200 Nicht-Control-Units plus 20 Controls) und Kappa
      0,80 ist nicht absenkbar. Sie schreibt atomar,
      bewahrt bestehende Ausgaben bei Blockierung und kennzeichnet echte
      Zwei-Reviewer-Übereinstimmung getrennt von einer Adjudication.
- [x] Der ausdrueckliche Operator-Modus `--pipeline-operator-curated` kann
      fehlende Einzelentscheidungen beim Full-Export ersetzen, wenn die
      deterministischen Provenienz-, Quellen-, Encoding-, Kursmeta- und
      Duplikat-Gates bestehen. Ausgaben tragen die Freigabebasis
      `operator_curated_source_set`; semantische Human-Review wird nicht
      behauptet.
- [ ] Vollständiger semantischer Goldstandard mit mindestens 200 realen
      Nicht-Control-Units plus 20 Kontrollfällen, zwei unabhängigen Reviewern,
      Tiebreaker und gemessenen
      Release-Metriken. Dieser Gate-Punkt ist für die hier angestrebte
      vollständige 1.0-Abnahme und jede Behauptung semantischer Perfektion
      erforderlich. Der operator-kuratierte Betriebsmodus bleibt als bewusst
      begrenzte Nutzungsmöglichkeit dokumentiert, ersetzt dieses Human-Gate
      aber nicht.
- [x] Bekannte schlechte Einheiten werden als Regressionstest abgewiesen.
- [x] Repair-Schritte sind nicht-destruktiv und erzeugen Vorher/Nachher-Reports.

### D. Dokumentation und Release

- [x] README, Benutzer-, Entwickler- und Help-Dokumentation beschreiben den
      tatsaechlichen Standardpfad einschließlich Betreiber-Kuration und
      anschließender `auto allow`-Entscheidung.
- [x] Installer-/Backend-Voraussetzungen und optionale Grenzen sind explizit.
- [x] Release-Metadaten, Versionsnummer, Changelog und Audit-Bundle stimmen
      im finalen Public-Staging ueberein; der Export schreibt den exakten
      Quellcommit und SHA-256-Dateiinventar in die Manifestdateien.
- [x] Der Arbeitsbaum enthaelt ausser den bekannten, bewusst nicht exportierten
      Nutzerdateien keine unbeabsichtigten Runtime-Artefakte.
- [ ] GitHub-Release/Push erfolgt erst nach separater Benutzerfreigabe.

## Aktueller belastbarer Stand

- Die QA-Härtungen sind in den lokalen QA-Commits enthalten; der Public-
  Exporter liest genau den Git-Tree und schreibt den exakten Commit in sein
  Manifest.
- Der aktuelle QA-Lauf des Runtime-/Installer-Stands `9b1a6a2` (im
  nachfolgenden Audit-Commit `6041f38` unverändert enthalten) besteht mit
  Root-Suite `564 passed, 1 skipped`, `testsuite.py` `493 passed` und
  `python3 scripts/test_data_curator.py` `47/47`; die separaten Curator-
  Pytest-Tests bestehen mit `71 passed`. Frühere Zahlen auf `e2b66a6` und
  `66e6b45` bleiben historische Vergleichswerte und sind kein aktueller
  Release-Nachweis.
- Ein PDF-End-to-End-Lauf meldete `diagnostics=4`, `recoveries=4`,
  `failures=0`; echte unreparierte Extraktionsfehler führen jetzt zu Exit 1.
- Das Gold-Set `quality_fixtures/example_run_intro.*` läuft mit vollständiger
  Coverage und manueller Review auf `pass`. Das ist ein belastbarer Goldstandard
  für die Fixture, aber kein Beweis, dass alle historischen Quellen semantisch
  perfekt sind; der breite Bestandsaudit hatte weiterhin Review-Einheiten.
- Ollama ist kein Standard-, Provider- oder Release-Bestandteil. Die alten
  Extractor-Dateien bleiben nur als private Archivspur und werden vom Public-
  Export ausgeschlossen. Der lokale 3B-Transformer-Pfad und llama.cpp sind
  getrennte, geprüfte optionale Pfade.
- Die Basisanforderungen installieren keine GPU-/Transformers-LLM-Extras und
  ziehen dadurch nicht ungefragt PyTorch nach; `.[llm]` bleibt ein explizites
  Zusatzprofil. Der Basis-Installer baut dennoch die deterministischen Rust-
  Engines. Diagnostics melden Cargo/Rustc, Rust-Binaries, CUDA und optionale
  LLM-Faehigkeiten getrennt.
- Die frühere Legacy-Ollama-Extractor-Option ist auch aus dem öffentlichen
  CLI-Argumentparser entfernt; der Standardpfad ist ausschließlich der
  deterministische Builder.
- Der aktuelle breite deterministische Builder-Lauf verwendet standardmaessig
  4.000-Zeichen-Quellenfenster und 6.000 Zeichen Ausgabebudget. Er erzeugte
  5.085 provenance-vollstaendige Units aus 2.598 von 2.627 Inhaltsquellen;
  die 29 nicht-lehrhaltigen Kurzdateien sind mit Hash und Klassifikation im
  Coverage-Fixture nachvollziehbar, die deterministische Inhaltsabdeckung ist
  damit 1.0. Das korrigierte Quality-Gate behielt alle 5.085 Units,
  akzeptierte 3.793 und routete 1.292 zur Review. Die aktuellen Review-Signale
  sind 545 Encoding-, 816 Source-Encoding-, 273 Noise-, 223 Duplicate-, 147
  Near-Duplicate-, 19 Kursmetadaten-, 18 Short- und 1
  Extractive-Fidelity-Faehnchen; 554 Near-Duplicate-Paare wurden erkannt.
  Quellenintegrität wird blockweise über die komplette referenzierte Datei
  geprüft; erwartete Form-Feed-Seitenumbrüche bleiben erlaubt. Die
  Strukturvalidierung meldet keine doppelten IDs und keine unvollstaendigen
  oder inkonsistenten Chunk-Gruppen, aber 1 Unit mit NUL-beschaedigter Quelle
  bleibt korrekt in `review`.
  Der reproduzierbare Lauf ist deshalb keine universelle semantische Abnahme
  beliebiger Rohdaten; fuer den kuratierten 1.0-Betriebsmodus sind seine
  Kennzahlen, Warnungen und Packet-Hashes als Betreiber-Reviewmaterial in
  `quality_fixtures/broad_v12_gold_220_manifest.example.json` festgehalten.
  Eine ausdrueckliche semantische Perfektionsbehauptung bleibt an das noch
  offene 220-Item-Human-Review-Gate (200 reale Units plus 20 Controls)
  gebunden; fuer die vollstaendige 1.0 ist dieses Gate erforderlich.
- Der historische Belastungstest mit etwa 500 GB Rohdaten und rund zwei Tagen
  Laufzeit zeigt, dass Chappie fuer grosse, vom Betreiber vorbereitete
  Quellenbestände ausgelegt ist. Er ist kein Versprechen, dass beliebige rohe
  Massendaten ohne Vorsortierung automatisch als lehrgeeignet erkannt werden.
- Der Full-Pipeline-Ingest dedupliziert identische stabile Unit-IDs jetzt vor
  DuckDB. Im aktuellen Fixture-Smoke wurden 7 eindeutige Units erfolgreich
  ingestiert; ein anschliessender `export_ready`-Lauf blockierte die 12 Units
  ohne Review-Entscheidung erwartungsgemaess mit `Accepted: 0`.
- Der Full-Curator-Export reduziert historische Review-Zeilen auf die neueste
  Entscheidung, verschiebt exakte Textduplikate fail-closed nach `review` und
  erstellt die kanonische Trainingsdatei erst nach einem nichtleeren Accepted-
  Nachweis. Das Training filtert `quality_status`, Provenienz und Reject-
  Entscheidungen zentral; `--include-review` kann diese Sperre nicht umgehen.
- Die reproduzierbare Fidelity-Fixture-Stichprobe erfasste 12 vollständige
  Rubrikentscheidungen (4 accept, 8 reject, 0 pending). Inhaltsverzeichnisse,
  Kursabschluss-Boilerplate, Duplikate, beschädigte Formeln und unvollständige
  Ein-Satz-/Outline-Ausgaben wurden verworfen; vollständige quelltreue
  Einheiten wurden akzeptiert.
  Die akzeptierten Fälle sind nur formal quelltreue extraktive Ausgaben; daraus
  folgt keine fachliche, didaktische oder aktualitätsbezogene Perfektion. Das
  Bewertungsartefakt liegt unter
  `quality_fixtures/broad_v6_manual_review.example.json`; es ist ausdrücklich
  keine Zwei-Reviewer-/220-Item-Goldstandard-Abnahme mit 200 realen
  Nicht-Control-Units plus Controls.
- Die erste lokale Qwen-3B-Triage des historisch archivierten und inzwischen
  durch v12 supersedierten 200er-Packets ist als
  `automated-qwen-a-v2` vollständig durchgelaufen: 53 formal gespeicherte
  automatisierte Reviews (21 `accept`, 32 `reject`) und 147 `pending`; sie
  bindet Packet-/JSONL-Hashes und bleibt bei unbekannten Dimensionen,
  abgeschnittenen Modellantworten oder GPU-OOM fail-closed. Ein skeptischer
  Vollversuch mit `automated-qwen-b-v2` konnte wegen der 6-GB-GPU nur 118
  Items als technische `pending`-Fehler checkpointen und wurde kontrolliert
  beendet. Eine separate 12-Unit-Stichprobe (`automated-qwen-b-ai-sample`)
  blieb ebenfalls vollständig `pending`. Beide Spuren sind Diagnose- und
  Belastbarkeitstests, keine menschlichen Reviewer und kein Ersatz fuer den
  alten 200er-Goldstandard; sie ist ausdrücklich kein Nachweis für das
  aktuelle 220-Item-Gate.
- Der interaktive Reviewer wurde nachgeschärft: Für die echte Gold-Abnahme
  müssen Reviewer die vollständige `quality_filtered.jsonl` mit `--records`
  laden; die Auswertung kann denselben Hash mit `--records` erzwingen. Damit
  ist die Review-Evidenz reproduzierbar gebunden, die menschliche Bewertung
  selbst bleibt weiterhin offen und wird nicht automatisiert simuliert.
- Die ignorierten Laufzeitdateien unter
  `work/quality_master_20261101_final/` sind historische Arbeitsberichte und
  kein Release-Artefakt. Ihr mechanischer `FINAL-COMPLETION`-Status bedeutet
  nicht semantische oder menschliche Freigabe und darf nicht gegen den
  kanonischen, aktuellen Review-Bericht mit `promotion: blocked` gelesen
  werden. Der Public-Exporter liest diesen `work/`-Baum nicht.
- Ein historischer Quality-Gate-Lauf erzeugte ein reproduzierbares Review-
  Paket mit 1.788 markierten Units und ausstehender Rubrik. Die damalige
  Paketvalidierung meldete 1.788 `pending` und `promotion: blocked`; dieser
  Lauf ist nicht der aktuelle v12-Gold-Packet-Nachweis. Der Review-Pfad hat
  keine Promotion-Semantik. Der separate Trainingsvertrag blockiert
  zusätzlich Quality-/Provenienz-Reviews vor jedem lokalen Trainer.
- Die nicht-promotende Vorprüfung des aktuellen v12-220er-Gold-Packets
  erfasste 20 Controls und 220 `pending`-Entscheidungen gegen die
  vollständige, hashgebundene JSONL-Evidenz. Die 200 Nicht-Control-Units sind
  stratifiziert: 28 sind akzeptiert und 172 tragen mindestens ein vorhandenes
  Quality-Flag. Insgesamt blieben 48 Units risikofrei; 16 Units liegen in 8
  identischen Ausgabegruppen. 20 Controls waren in dieser Volltext-Vorprüfung
  risikofrei.
  Packet-
  Auszugkürzungen werden dabei nicht fälschlich als Volltext-Risiko gezählt;
  auch der Volltextbericht bleibt `promotion: blocked`, weil die Vorprüfung
  keine semantische oder menschliche Freigabe ersetzt.
- Der Curator-Export des historischen DB-Bestands ergab 66 akzeptierte,
  1.959 Review- und 2 verworfene Records. Die 1.879 Quellen ohne explizite
  Review-Entscheidung bleiben fail-closed außerhalb des Trainingssets.
- Der aktuelle Arbeitsbaum enthaelt bewusst getrennte, nicht exportierte
  Nutzerarbeitsdateien; sie gehoeren nicht in automatische Release-Commits.
- Der Public-Exporter normalisiert `source_ref` jetzt auf eine Commit-SHA,
  auch wenn versehentlich eine `^{tree}`-Referenz angegeben wird; das Manifest
  bleibt dadurch mit dem tatsächlich archivierten Git-Tree gebunden.
- Der im letzten Public-Tree-Check geprüfte Source-only-Kandidat `e2b66a6`
  enthielt 599
  Quelldateien und schloss 33 bewusst interne/private Pfade aus, davon 7
  historische Legacy-Ollama-Dateien. Manifest, SHA-256-Inventar, Dateimodi,
  `1.0.0`-Metadaten und der darin eingetragene Quellcommit wurden gegen den
  geprüften `HEAD` verifiziert; die erzeugte Archiv-Prüfsumme wurde separat
  gegen die Exportausgabe verifiziert.
  Das Archiv wurde in einen frischen Ordner entpackt; `.git`, `.venv`,
  Nutzerarbeitsdateien und Laufzeitdaten waren nicht Bestandteil des Archivs.
  Der Voll-Installer lief im frischen Public-Tree des letzten vollständigen
  Installationslaufs mit System-Rust/Cargo und baute beide Rust-Release-
  Binaries. Der geprüfte Release-Kandidat wurde danach exakt als Source-only-
  Tree exportiert und lief dort mit `pytest` `546 passed, 8 skipped`,
  `testsuite.py` `483 passed, 2 skipped` und Curator-Suite `47 passed`.
  Ein erneuter Installationsversuch exakt aus diesem Export baute beide
  Rust-Release-Binaries und installierte die Basisanforderungen; die optionale
  `[llm,llama]`-Auflösung wurde bei nur noch rund 265 MB freiem Speicher vor
  Abschluss kontrolliert abgebrochen. Das ist eine Ressourcen-Grenze der
  Testumgebung, kein Chappie-Fehler. Der zuvor vollständig durchgelaufene
  `[llm,llama]`-Installationslauf bleibt als separater Nachweis bestehen;
  dieser aktuelle Lauf darf nicht als vollständiger Installationspass
  ausgegeben werden. Diagnostics meldeten nach dem Rust-Build keine
  erforderlichen fehlenden Abhängigkeiten; `whisper` und `llama-cli` blieben
  als optionale Grenzen sichtbar, die Python-Llama-Bindung war importierbar.
  Die CUDA-Initialisierungswarnung der vorhandenen Laufzeitumgebung blieb
  reproduzierbar und wird nicht als GPU-Erfolg verschwiegen.
- Im selben frischen Baum lief der Non-TTY-CLI-Aufruf kontrolliert mit Exit 2
  und TTY-Hinweis, das deterministische LLM-Interface mit Exit 0, ein Lite-
  Pipeline-Smoke mit Exit 0 sowie ein vollständiger
  `--pipeline-operator-curated`-Lauf mit Stub-Training über alle 16 Schritte
  mit Exit 0. Der Full-Lauf verwendete sichtbar den Rust-Chunker und die Rust-
  Deduplizierung. Das ist ein belastbarer technischer Download-/Installations-
  und Nutzungstest, aber kein Ersatz fuer menschliche semantische Review.
  Diese lokale Bilanz ist noch kein GitHub-Release; Push/Tag bleibt
  benutzerfreigabepflichtig.
- Der aktuelle Source-only-Export von `9b1a6a2` enthielt 603 Quelldateien und
  schloss weiterhin 33 interne/private Pfade aus. Im frischen Export bestanden
  `pytest` mit `554 passed, 8 skipped`, `testsuite.py` mit
  `491 passed, 2 skipped` sowie der Curator-Selbsttest mit `47/47`. Eine neue
  Venv wurde
  aus genau diesem Baum erstellt; beide Rust-Engines bauten, die
  Basisanforderungen installierten und `pip check` meldete keine gebrochenen
  Anforderungen. Danach liefen `llama-cpp-python` 0.3.38, die gepinnte CPU-
  CLI/Server-Bundle-Installation, Diagnostics, das deterministische
  LLM-Interface, der CLI-TTY-Smoke und ein Offline-Teach-Pipeline-Smoke
  erfolgreich. Die optionale `[llm]`-Installation wurde bei 5,3 GiB freiem
  Speicher durch den neuen Preflight vor jeder Änderung korrekt blockiert;
  der zuvor separat vollständig durchgelaufene LLM-Installationsnachweis
  bleibt davon getrennt. Das beweist technische Installierbarkeit unter den
  getesteten Ressourcen, nicht die offene menschliche Semantik-Abnahme.

## Entscheidungsregel

Fuer den kuratierten 1.0-Betriebsmodus bleiben technische Fehler,
Provenienzfehler, unaufgelöste Pflicht-Reviews und nicht nachvollziehbare
Teaching Units offen. `review`, `warn` oder `optional missing` duerfen nur dann
als externe Grenze gelten, wenn sie im Standardpfad, im Runbook und in den
Diagnostics eindeutig beschrieben sind. Die 220-Item-/200-Real-Unit-/
Zwei-Reviewer-Pruefung
bleibt fuer den scoped 1.0-Betriebsmodus eine explizit dokumentierte externe
Grenze; sie blockiert jedoch die vollstaendige 1.0-Abnahme und jede Behauptung,
Chappies semantische Qualitaet sei fuer beliebige Rohdaten oder bereits
allgemein perfekt abgenommen.

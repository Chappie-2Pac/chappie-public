# Feature-Plan: gezielte Trainingsmaterial-Beschaffung für Chappie

## Ziel

Chappie soll die lokale KI gezielt auf die Arbeit und Projekte des Nutzers
finetunen: auf Projektmaterial unter `~/Dokumente` sowie auf die zugehörigen
GitHub-Repositories. Zuerst ermittelt Chappie aus diesen Beständen belegte
Schwerpunkte und baut daraus einen konkreten, aufgabenbezogenen Prompt. Die
lokale KI hilft, freigegebene Quellen in Trainingsbeispiele zu überführen und
ergänzende, passende Onlinequellen zu finden. Die große Chappie-Pipeline
bereitet alles bis zu Teaching-Units und einem nachvollziehbaren Trainingssatz
auf. Der Anspruch ist ein fachkundiges Arbeitsmodell über alle Bereiche der
eigenen Projekte hinweg: Expertenniveau in Chappies Kernthemen und wiederkehrenden
Aufgaben sowie belastbare Kompetenz in den Randgebieten, soweit Quellen und
Modellkapazität es erlauben. Die genannten „0,6 %“ sind eine mögliche messbare
Verbesserung, nicht die Obergrenze des Ziels. Fortschritt wird pro Themenbereich
belegt; fehlende Abdeckung bleibt als konkrete Lücke sichtbar.

Parallel zum Fine-Tuning erweitert Chappie die bereits an `ki prime`
angebundenen Wissensquellen um geprüfte Erkenntnisse aus `~/Dokumente` und den
ausgewählten GitHub-Projekten. Die Prime-Anbindung nutzt ein projektbezogenes
`Plan/local-ai/KNOWLEDGE.json`-Register und liest freigegebene, hashgeprüfte
Abschnitte aus der zentralen Prime-Wissensdatenbank. Diese liefert abrufbare,
zitierbare Projektfakten und Verfahrenswissen; das Fine-Tuning soll vor allem
wiederkehrende Arbeitsweisen, Fachsprache, Entscheidungsmuster und
Aufgabenkompetenz prägen. Beide Wege teilen Provenance, werden aber getrennt
evaluiert und aktualisiert. Chappie soll diese vorhandene Wissensdatenbank nicht
durch einen zweiten, unabhängigen RAG-Store ersetzen. Prime muss das Wissen
aktiv entdecken und abrufen: eine einzige wortgleiche Suche reicht nicht, weil
sie unbekannte Themen und anders benannte Zusammenhänge leicht verfehlt.

Chappie und die lokale KI sind zwei Programme mit getrennten Startbefehlen:
`scripts/run_chappie.py` und `scripts/run_chappie_tmux.py` sind die tatsächlichen
Einstiegspunkte für Chappie und seine Curation-/Trainingspipeline; `ki prime`
startet OpenCode zusammen mit Optimus Prime als lokaler Arbeitsumgebung. Das
Ziel ist das konkrete lokale LLM-Modell, das diese Umgebung aktuell verwendet.
Chappie soll dessen Gewichte oder Adapter mit aufbereitetem Material aus den
eigenen Projekten finetunen; Optimus Primes Agenten-Prompt und Regeln sind davon
getrennte Konfiguration und nicht selbst das Trainingsziel. Chappie steuert
Intake und Training;
der separate Prime-Aufruf erhält für Analyse oder Kartenarbeit einen passenden
Prompt plus begrenzten, aufgabenbezogenen Kontext. Er soll Schwerpunktprofil
und ausführbare Aufgabenkarten vorschlagen. Der Benutzer hat einen echten
Chappie-Finetuning-Lauf auf diesem Laptop bereits getestet; er dauert etwa
24 Stunden oder länger und funktioniert. Jeder neue Datensatz und daraus
entstehende Modellstand wird trotzdem evaluiert und versioniert, bevor er für
`ki prime` aktiviert wird.

## Projektstand und Integrationspunkt

### Verbindlicher Vorlauf: TmplS-Karten R01–R10 vollständig abarbeiten

Bevor Chappie Trainingsmaterial aus diesem Projekt erzeugt, wird die bestehende
lokale KI-Aufgabenreihe in `/home/tuxedo/Dokumente/TmplS-Jetson-senior-lab`
vollständig abgearbeitet und jede Karte separat abgenommen. Gemeint ist die
Queue-Reihenfolge aus `Plan/local-ai/QUEUE.json`: Reparaturkarten `R01` bis
`R06`, danach die Karten `007` bis `010` (im Gesamtplan hier als R07–R10
bezeichnet). Das sind zehn Arbeitsschritte, keine zehn Wissensdatenbank-Themen.

Die Queue ist die maßgebliche Statusquelle. Beim letzten geprüften Stand war
R01 nach einem späteren Prime-Audit erneut `BLOCKED`, obwohl ein älterer
Abnahmebeleg `accepted` ausweist. Auch 009 hat einen historischen akzeptierten
Beleg, während die aktuelle `repair-2`-Fassung samt Quellenmanifest und neuer
getrennter Review noch offen ist. Die alten Annahmen gelten daher nicht als
aktuelle Abnahme. R02–R06 standen `WAITING`; 007 und 008 `WAITING`; 009
`BLOCKED`; 010 `WAITING`. Vor jedem Start muss die lokale KI den Ist-Stand
erneut über `python3 scripts/local_ai_tasks.py check/next/summary --json`
ermitteln und vorhandene Ergebnisse samt Artefakten prüfen.

Aktueller Fortschritt in dieser Session: Der maschinelle Validator `ki prime
task validate R01` besteht (`errors: []`). Der neue Review-Beleg fehlt weiterhin;
mehrere neu gestartete Prime-Review-Runs endeten `stale_unleased`, daher ist R01 **nicht
abgenommen** und bleibt `BLOCKED`. Die getrennte Review hat bereits Bericht,
Karte, Toolchain-Manifest und Eingabequellen gelesen. Beim inhaltlichen Check
fielen zwei Nachbesserungspunkte auf, die vor einem Accept zu klären sind:
`R01.repair-2.md` behauptet `crti.o` und `crtn.o` als nachgewiesene
Provenance-Bestandteile, aber im tatsächlichen `toolchain.json`-Manifest fehlen
beide Hash-Einträge; außerdem zeigt der Abschnitt „Build-Kommando“ Ellipsen und
ein literales `$PATH`, obwohl die Karte exakte Umgebungswerte verlangt. Ein
frischer Prime-Reviewlauf muss diese Befunde fachlich prüfen und bei Bestätigung
R01 mit konkreter Nachbesserungsanforderung blockiert lassen. Erst nach neuem,
hashgebundenem Beleg und erfolgreicher getrennter Review darf R02 starten.

| Zielschritt | Projektkarte | Ergebnis und Abnahme-Gate |
| --- | --- | --- |
| R01 | `R01` | Repair-2-Nachweis ist vorhanden, aber nicht abgenommen; fehlende Provenance-Hashes und Platzhalter im Buildkommando klären, dann frische Review und kontrolliertes `accept` |
| R02 | `R02` | Unabhängige Hash-, Architektur- und Sysroot-Prüfung; separate Review und Accept |
| R03 | `R03` | Gepinnter C-Hello-Build und QEMU-Lauf mit vollständigen Logs; separate Review und Accept |
| R04 | `R04` | HCVM-Build aus belegten Quellen mit Build-/ELF-/Warnungsnachweisen; separate Review und Accept |
| R05 | `R05` | Sechs unveränderte Fälle plus Negativprüfung am R04-Binary; separate Review und Accept |
| R06 | `R06` | Reparierte Originalgates und Übergabe fachlich prüfen; danach separate Review und Accept |
| R07 | `007` | Unabhängiger Build-/Testlauf mit eigenen Artefakten; separate Review und Accept |
| R08 | `008` | Zweiter gepinnter Build und ehrlicher Hash-/cmp-Vergleich; separate Review und Accept |
| R09 | `009` | Repair-2-Quellenmanifest mit Hashes und klaren Suchgrenzen; separate Review und Accept |
| R10 | `010` | Genau einen begrenzten nativen Folgeschritt formulieren; separate Review und Accept |

Die Abhängigkeiten sind strikt: R01 → R02 → R03 → R04 → R05 → R06 → R07 →
R08; R09 kann gemäß Queue nach R01 unabhängig bearbeitet werden und R10 folgt
auf R09. R09 darf parallel zur Hauptkette erst nach R06 eingeplant werden,
damit stets nur eine Prime-Karte pro Auftrag aktiv ist und die bevorzugte
Queue-Reihenfolge eingehalten wird. Für jede Karte gilt: Karte mit dem
kontrollierten Prime-Workflow starten, ausschließlich ihren Schreibbereich
verwenden, Bericht und geforderte Nachweise fertigstellen, Arbeitslauf
schließen, danach in einer getrennten frischen Sitzung `ki prime review ID`
ausführen und nur mit bestandenem Review den kontrollierten Accept-Übergang
setzen. Bei `BLOCKED` wird der konkrete fehlende Nachweis dokumentiert; abhängige
Karten bleiben gesperrt. Keine Selbstabnahme, kein direktes Editieren der Queue
und keine Überschreibung historischer Berichte oder Artefakte.

Die Abschlussabnahme R01–R10 ist erst erfüllt, wenn alle zehn aktuellen
Abnahmebelege an die jeweils geprüfte Karten- und Ergebnisversion gebunden
sind, die Queue alle zehn als `DONE` führt, `python3 scripts/local_ai_tasks.py
check` erfolgreich ist und `NEXT.md` den nächsten einzelnen Schritt korrekt
ausweist. Ein erfolgreicher Abschluss belegt die in den Karten beschriebenen
lokalen Build-/QEMU-/Forschungsresultate; er behauptet keinen Jetson-Hardware-
oder nativen Bootnachweis, soweit die Karte diesen nicht tatsächlich erbracht
hat. Erst danach werden die geprüften Berichte und geeignete Quellabschnitte
als Provenance-gebundene Wissens- bzw. Trainingsmaterialkandidaten in Chappies
Intake übernommen. Ergebnisberichte und rohe Prime-Logs werden nicht ungeprüft
zu Fine-Tuning-Beispielen.

Das Repository liegt unter `/home/tuxedo/Dokumente/chappie_git` und war bei der
Bestandsaufnahme sauber; der Branch `main` ist sechs Commits vor `origin/main`.
Das aktuelle Arbeitsverzeichnis dieser Sitzung ist `/home/tuxedo/Dokumente/codex/chappie`.

Zum Chappie-Gesamtumfang gehört laut Nutzer auch das eigenständige Repository
`/home/tuxedo/Dokumente/custom-llm-lab/custom-llm-lab`. Dessen README beschreibt
den ursprünglichen Anspruch eines lokalen LLM-Labs mit Scanner, Klassifikation,
Extraktion, Kuratierung und Training. Der aktuelle Stand ist jedoch ein früher
Prototyp: die Python-Module sind überwiegend leere Platzhalter; das README ist
vor allem Konzept- und Planungsdokumentation. Es ist daher eine wichtige
historische Produktreferenz und liegt zugleich im vorgesehenen Analysebereich
`~/Dokumente`, aber nicht die Implementierung, an die der neue Ablauf allein
angebunden werden sollte.

Die aktive große Chappie-Pipeline enthält bereits die umfangreichere
Kuratierungsimplementierung unter
`/home/tuxedo/Dokumente/chappie_git/custom-llm-lab/data_curator`; der Full-Modus
verwendet diesen Kurator. Chappie umfasst damit den übergeordneten Orchestrator,
seine vielen Pipeline-Funktionen und die fachlich dazugehörige
Custom-LLM-Lab-Kuratierung. Die beiden genannten Verzeichnisse sind getrennte
Repository-/Codebereiche. Aus den vorliegenden Projektdateien geht nicht hervor,
warum die frühe Version ausgelagert wurde; der Featureplan nimmt dazu keine
Ursache an und setzt keine Verschiebung oder Zusammenführung voraus.

Für die Umsetzung gilt deshalb: den eigenständigen Ordner als Konzept- und
Bestandsquelle berücksichtigen, vorhandene Funktionen dort gegen die aktive
Pipeline abgleichen und neue Intake-/Trainingsfunktionen in Chappies
Orchestrierung mit Wiederverwendung des aktiven Full-Kurators integrieren.
Vorhandene Fähigkeiten aus dem frühen Konzept (etwa Bestandserfassung,
Extraktion, Klassifikation, Fortschritt und Training) werden nicht parallel neu
gebaut, wenn Chappie sie bereits abdeckt.

Chappie hat bereits den Ablauf `search → download → scan → manifest → classify →
verify → build → transcribe/extract/chunk/dedup → teach → quality/evaluate → train`.
`PipelineSpec` nimmt Suchbegriffe und lokale oder entfernte Quellen auf. Lokale
Verzeichnisse werden gescannt; Treffer können über den Download-Schritt geholt
werden. Access Guard, Network Policy, Resume-Manifeste, Dataset-Lineage,
Qualitätsberichte und die Lite/Full-Modi existieren bereits.

Chappie hat daneben eigene Komponenten unter `memory/` sowie einen
`storage/llm/knowledge_base.jsonl`-Pfad für seine deterministische LLM-Schnittstelle.
Diese Chappie-internen Speicher sind von der zentralen Wissensdatenbank zu
unterscheiden, die `ki prime` bereits abruft. Vor einer Änderung muss die lokale
KI Datenformat, Zweck und tatsächliche Nutzung beider Bestände nachvollziehen;
keinen davon ohne Prüfung als dieselbe Datenbank behandeln.

Die Lücke beginnt vor der Suche: Es gibt keine bestandsbasierte
Schwerpunktermittlung über lokale Projektbestände und zugehörige GitHub-Repos
und keinen daraus erzeugten aufgabenspezifischen Prompt.
Suchtreffer sind allgemeine Treffer, kein Trainingsmaterial-Katalog. Es fehlt
ein einheitlicher Kandidateneintrag mit Aufgabenbezug, Herkunft und Lizenzstatus
sowie eine Auswahl, die sicherstellt, dass nur freigegebene Kandidaten
heruntergeladen und später für Training exportiert werden. Lokale Ordner haben
noch keinen eigenen Entdeckungs-/Auswahlschritt und Chappie hat keine
Prime-kompatible Kartenerzeugung.

Die Befehle sind getrennt: `scripts/run_chappie.py` und
`scripts/run_chappie_tmux.py` starten die Chappie-Anwendung;
`/home/tuxedo/.local/bin/ki prime` startet separat OpenCode mit Optimus Prime.
Laut Nutzer ist das lokale Modell aus Prime zugleich das Zielmodell des
Chappie-Finetunings. Chappie kann Teaching-Units über einen konfigurierten
lokalen Provider verfeinern sowie Trainingsläufe und Modelle registrieren. Der
Laptop-Trainingslauf ist bereits erfolgreich erprobt worden und dauert
24 Stunden oder länger.

Die Prime-Integration hat einen wichtigen bestehenden Vertrag: `ki prime` im
Koordinationsmodus ist lesend. `ki prime run "Auftrag" <Projekt>` eignet sich
für eine klar begrenzte Analyse/Empfehlung. `ki prime work ID <Projekt>` benötigt
eine bereits existierende, freigegebene Karte und arbeitet genau diese Karte.
Die bestehende Task Engine bietet Status- und Review-Übergänge, aber keinen
Karten-Anlegebefehl. Die neue Funktion darf diesen Schutz nicht umgehen. Sie
muss Kartenvorschläge erzeugen und einen expliziten, geprüften Weg zur
Einreihung in die Prime-Queue vorsehen.

Primäre Integrationsstelle: Chappies Orchestrierung und
`workflows/data_curation_pipeline.py`, insbesondere
der Übergang `search → download → scan`. CLI-Wiring: `scripts/run_chappie.py`.
Nützliche vorhandene Bausteine sind `chappie_core/network_policy.py`,
`chappie_core/lineage.py`, `chappie_core/dataset_explorer.py`,
`interfaces/assistant_cli.py` (Harvest Wizard), `chappie_core/task_manager.py`
und `scripts/chappie_todo.py`.

## Zielablauf

1. Ein Intake-Run startet mit `~/Dokumente` als konfigurierbarem lokalen
   Analysebereich und bezieht zugehörige GitHub-Repositories ein. Lokal
   vorhandene Klone werden erkannt und nicht nochmals geladen. Weitere
   Verzeichnisse oder GitHub-Repositories werden nur nach Auswahl ergänzt;
   `~/Downloads` kann zusätzlich ausgewählt werden. Der Lauf scannt keine
   anderen Home-Verzeichnisse oder GitHub-Konten stillschweigend.
2. Ein schneller deterministischer Inventurschritt erfasst Verzeichnisstruktur,
   Dateitypen, Größen, Sprachen und erkennbare Projekte/Repositories. Danach
   analysiert die lokale KI begrenzte, relevante Metadaten und Textproben, um
   alle Arbeitsbereiche zu erfassen und mit Belegen sowie Unsicherheit zu
   gewichten. Das Profil unterscheidet Kernthemen mit gewünschter Expertentiefe,
   regelmäßig benötigte Nachbargebiete und Randgebiete, die trotzdem eine
   definierte Mindestabdeckung erhalten.
3. Chappie baut aus Nutzerziel plus diesem Profil einen eigenen Aufgabenprompt.
   Er wird mit dem Profil und referenzierten Berichten an die lokale KI gegeben.
   Prime erhält zusätzlich einen verpflichtenden, begrenzten
   Wissens-Rechercheplan, der die Aufgabe in Themen und Teilfragen zerlegt,
   vorhandenes Wissen aktiv erschließt und Quellenlücken meldet. Private
   Rohdateien und vollständige Bestände werden nicht in jeden Prompt kopiert.
4. Die lokale KI schlägt Aufgaben-/Prime-Karten und Suchthemen vor. Chappie
   validiert Schema, Abhängigkeiten, Schreibbereiche und Prüfkriterien und legt
   die Vorschläge als prüfbare Artefakte ab.
5. Nach Profil- und Kartenreview werden lokale Quellen freigegeben. Die lokale
   KI erzeugt daraus keine ungeprüften Fakten: Chappies Pipeline extrahiert,
   transkribiert, kuratiert und baut Teaching-Units mit Provenance.
6. Das bestätigte Themenprofil steuert anschließend die Online-Suche. Sie deckt
   Kernthemen vertieft ab und sucht zugleich gezielt Material für erkannte
   Lücken und Randgebiete. Treffer bleiben Kandidaten, bis sie einzeln
   freigegeben sind; erst danach werden Downloads über Access Guard und Network
   Policy zugelassen.
7. Lokale und freigegebene Onlinequellen laufen mit erhaltener Herkunft durch
   dieselben passenden Chappie-Pipeline-Schritte. Daraus entstehen parallel
   kuratierte Fine-Tuning-Daten und, wo passend, indizierte Einträge der
   Wissensdatenbank. Qualität und Nutzen werden getrennt auf festen, nach Kern-,
   Nachbar- und Randgebieten gegliederten Eval-Sätzen gemessen.
8. Chappie startet nach Review des Datensatzes und Trainingsplans das
   Fine-Tuning genau des lokalen LLM-Modells, das `ki prime` zusammen mit
   Optimus Prime verwendet, auf dem bereits erprobten Laptop-Pfad. Ein Lauf
   kann 24 Stunden oder länger dauern.
9. Chappie registriert Basismodell, Trainingsmethode, resultierende Gewichte
   oder Adapter, Dataset-Lineage und Eval-Bericht. Erst bei bestandenem
   Vergleich wird der neue Modellstand für Prime aktiviert; der vorherige
   Stand bleibt für Rückkehr verfügbar. Laptop und Jetson werden anhand realer
   Messungen für Training bzw. Inferenz zugeordnet.

## Leitlinien

- Erst entdecken und bewerten, dann laden. Keine stillen Downloads.
- Lokale Quellen und Onlinequellen nutzen denselben Kandidaten- und
  Provenance-Datensatz.
- Pro Kandidat Titel/Name, Quelle, Fundzeit, Thema, Aufgabenbezug, Lizenzangabe,
  Lizenznachweis, Größe, Hash (nach lokaler Verfügbarkeit), Status und
  Begründung speichern. Unbekannte Lizenz bleibt unbekannt und wird nicht
  automatisch als Trainingsfreigabe interpretiert.
- Nur explizit akzeptierte Kandidaten an Download und Scan übergeben.
- Onlinezugriffe weiterhin durch Access Guard und Network Policy führen.
  Torrent-Suche und Torrent-Download nicht als Standardquelle einschalten.
- Originalquellen unverändert lassen. Intake und Curation schreiben in einen
  isolierten Pipeline-Run und bleiben fortsetzbar.
- Profilanalyse lokal ausführen. An Prime/`ki` werden nur die für die Aufgabe
  nötigen Zusammenfassungen und begrenzten Textproben übergeben.
- Profil-Schwerpunkte mit konkreten Belegen aus Dateitypen, Projektdateien und
  Stichproben begründen; KI-Schlussfolgerungen mit Konfidenz/Unsicherheit
  markieren und vor der Online-Suche bestätigen lassen.
- Das konkrete lokale LLM hinter `ki prime` und Optimus Prime ist das
  Fine-Tuning-Ziel; Optimus-Primes Agenten-Prompt bleibt getrennte
  Konfiguration. Trainings- und Inferenzstände getrennt versionieren; den
  neuen Modellstand erst nach Eval aktivieren und den bisherigen Stand für
  Rollback erhalten.
- Vor jedem Lauf die exakte Modell-ID und den Hash des von `ki prime`
  geladenen Modells mit Modell-ID/Hash der Chappie-Trainingskonfiguration
  abgleichen. Gleiche Modellfamilie allein reicht nicht.
- Nicht mit mehr Daten oder einem einzelnen Gesamtwert gleichsetzen: ein fester,
  auf Chappie-Aufgaben zugeschnittener Eval-Satz misst vor und nach dem Training
  Qualität und Regressionen je Arbeitsbereich. Kernthemen erhalten tiefere
  Aufgabenprüfungen; Randgebiete bekommen eigene Mindestprüfungen.
- Fine-Tuning und RAG getrennt bewerten. Laufende Referenzdokumentation kann
  zunächst als lokale Wissensbasis/RAG-Material dienen; Fine-Tuning soll vor
  allem gewünschtes Verhalten und wiederkehrende Aufgaben verbessern.
- Wissensdatenbank und Trainingsdatensatz sind getrennte Ausgaben: eine Quelle
  kann für RAG geeignet, für Fine-Tuning ungeeignet oder für beides geeignet
  sein. Inhalte der Wissensdatenbank müssen auf Quelle/Commit zurückverweisen,
  Aktualität und Löschung verarbeiten sowie zitierbare Antworten ermöglichen.

## Umsetzung in Arbeitspaketen

### 1. Intake-Datenschema und Run-Artefakte

Definiere ein versioniertes Kandidatenschema und speichere es pro Run, zum
Beispiel in `acquisition_candidates.jsonl` plus `acquisition_summary.json`.
Statuswerte mindestens: `discovered`, `needs_review`, `approved`, `rejected`,
`downloaded`, `scanned`, `failed`. Verknüpfe Kandidaten mit Pipeline-Manifest,
Download-Manifest und Dataset-Lineage, ohne bestehende Manifestfelder
inkompatibel zu ändern.

### 2. Projektbestand analysieren und vollständiges Themenprofil erzeugen

Der Standardanalysebereich ist `~/Dokumente` samt dort erkennbarer
Projekt-Repositories. Zu diesen Projekten gehörende GitHub-Repositories werden
über konfigurierten Zugriff einbezogen; vorhandene Klone werden mit Remote-URL
und Commit referenziert, damit Inhalte nicht doppelt aufgenommen werden.
Zusätzliche Verzeichnisse und Repositories bleiben auswählbar. Quellen,
Zugriffsart und Commit werden im Run festgehalten. Der Inventurschritt erfasst
zunächst nur Pfadstruktur und Metadaten. Die lokale KI bekommt anschließend
einen auf den Auftrag optimierten Prompt und eine größenbegrenzte,
repräsentative Auswahl von Text-/Projekt-Metadaten. Sie gibt ein validierbares
Profil zurück, das alle erkannten Arbeitsbereiche abbildet: Sprachen,
Frameworks, Aufgabenfelder, relative Gewichtung, Beispiele als Pfadreferenzen,
Konfidenz und Wissenslücken. Es markiert Kernthemen, Nachbargebiete und
Randgebiete samt gewünschter Kompetenz- und Prüftiefe. Vor Retrieval/Ingestion
muss der Benutzer das Profil bestätigen oder korrigieren.

Ein möglicher Prime-Analyseaufruf ist ein expliziter, lesender Auftrag aus dem
Chappie-Repository, zum Beispiel:

```bash
ki prime run "Analysiere den lokalen Bestandsbericht unter <BERICHTSPFAD> für
das Ziel, Chappie bei eigener LLM-Entwicklung, RAG, ASR/STT/TTS und Deployment
zu verbessern. Trenne belegte Beobachtungen von Schlussfolgerungen. Erfinde
keine Inhalte. Gib ausschließlich JSON mit Schwerpunkten, Evidenzpfaden,
Konfidenz, Wissenslücken und passenden Suchthemen zurück. Keine Dateien ändern,
keine Online-Suche, nichts laden." /home/tuxedo/Dokumente/chappie_git
```

Chappie stellt den aufgelösten Berichtspfad und die vom Benutzer formulierte
Aufgabe ein. Es übergibt nicht ungefiltert den gesamten Ordner an den Prompt.
Prompt, Antwort, Modell/Provider und Hash des Berichts werden im Run abgelegt,
damit Trainingsmaterial und Fine-Tuning-Ergebnisse auf denselben Kontext
zurückgeführt werden können.

Es gibt Schutz gegen symlinks außerhalb der ausgewählten Wurzeln,
Sonder-/Cache-/Build-Verzeichnisse, Geheimnisdateien, sehr große Textdateien
und personenbezogene Inhalte. Der Lauf protokolliert Ausschlüsse und Scan-Limits,
damit das Profil keine Scheingenauigkeit vermittelt. Keine Quelldatei wird
verschoben, verändert oder gelöscht.

### 3. Offline-Quellen entdecken und Trainingsmaterial bauen

Erlaube lokale Verzeichnisse bzw. eine Quellenliste als Intake-Eingabe. Ermittle
Dateityp, Größe, Änderungszeit, Hash nach Bedarf und sichtbare Titel/Metadaten.
Nutze bestehende Skip-/Denylist- und Scanlogik. Medien (insbesondere Udemy-Kurse)
dürfen nicht pauschal ausgeschlossen werden: vorhandene Transkriptions-/OCR-
Schritte sollen für unterstützte Formate eingeplant werden. Offline-Kandidaten
werden ebenso einzeln angenommen oder verworfen. Die bestätigte Profilgewichtung
steuert, welche Teaching-Unit-Formen und Qualitätsfragen die lokale KI für
Python-/Rust-Code, RAG, Modelltraining, Evaluierung, ASR/STT/TTS und Deployment
anwendet. Ergebnisse bleiben aus den Originalquellen zitierbar und prüfbar.

### 4. Eigene GitHub-Projekte und profilabhängige Online-Kandidaten entdecken

Erkenne Git-Repositories im lokalen Bestand und erfasse Remote-URL, Branch,
Commit und gegebenenfalls GitHub-Projektmetadaten. Lokale Klone sind die
bevorzugte Quelle für Projektinhalte; GitHub-Zugriff dient zum Abgleich und für
ausgewählte Projekte ohne lokalen Klon. Private Repositories nur über die
vorhandene, vom Nutzer konfigurierte Authentifizierung lesen. Keine Tokens,
Secrets, Issues oder fremden Repository-Inhalte in Trainingsdaten übernehmen,
außer sie wurden ausdrücklich ausgewählt und sind dafür geeignet. Herkunft und
Commit müssen bis zum Trainingseintrag erhalten bleiben.

Für ergänzendes Lehrmaterial nutze einen bereits vorhandenen Suchprovider aus Chappie.
Erzeuge Suchanfragen direkt aus dem vom Benutzer bestätigten Bestandsprofil und
den Projektzielen. Gewichte Themen danach, ob der lokale Bestand sie bereits
stark oder nur schwach abdeckt. Suche allein darf keine Datei laden.
Ergebnis-URLs werden zunächst als Kandidaten gespeichert.

### 5. Relevanz- und Rechteprüfung

Erweitere das heutige allgemeine Treffer-Scoring zu einem erklärbaren
Trainingsmaterial-Score mit Themenabdeckung, technischem Nutzwert, Aktualität
(falls verfügbar), Quellentyp und Dublettenhinweis. Lizenz-/Nutzungsangaben
werden übernommen, sofern zuverlässig vorhanden; die lokale KI darf fehlende
Angaben als „unbekannt“ markieren, aber nicht erfinden. Zeige Begründung und
Unsicherheit und lasse die finale Kandidatenfreigabe beim Benutzer.

### 6. Getrennter Chappie-/Prime-Aufruf und Kartenvorschläge

Der Benutzer startet Chappie über `scripts/run_chappie.py` oder
`scripts/run_chappie_tmux.py`; dieser Prozess orchestriert Profilanalyse,
Intake, die Chappie-Pipeline und das Fine-Tuning. `ki prime` ist
ein separates Programm und wird nicht als Chappie-Startbefehl behandelt. Für
eine begrenzte, lesende KI-Analyse kann Chappie nach ausdrücklicher
Konfiguration `ki prime run "Auftrag" <Projekt>` als eigenen Prozess aufrufen
oder Prompt und Kontextbericht für eine separat gestartete Prime-Sitzung
bereitstellen. Ein Cloud-Fallback ist ausgeschlossen.

Vor der Umsetzung ist festzulegen und zu dokumentieren, wie Chappie den
Prime-Aufruf übergibt: lokaler Prozess mit strukturierter Antwort oder
manuelle Übergabe über abgelegte Prompt-/Kontextdateien. In beiden Fällen
erhalten die Programme getrennte Logs, Run-IDs und Fehlerzustände. Das
Trainingsziel muss nachweisbar dem lokalen Modell entsprechen, das Prime lädt.

Jeder lokale Prime-Kartenvorschlag enthält ID/Titel, klar begrenzte Aufgabe,
Abhängigkeiten, Eingabequellen, erwartete Artefakte, Schreibbereiche,
Prüfkriterien, zuständige Rolle und Freigabegates. Karten und `QUEUE.json`
müssen dem installierten Prime-Schema entsprechen. Chappie soll Vorschläge
zunächst in einem eigenen Review-Bereich speichern. Die Prime-Queue wird erst
nach expliziter Bestätigung über einen unterstützten Queue-Import/-Anlegeweg
aktualisiert; die vorhandene Task Engine kann diesen Schritt heute noch nicht.
Vor Umsetzung ist daher zu entscheiden, ob ein enger Prime-Importadapter Teil
dieser Änderung wird oder ob Chappie zunächst nur Prime-kompatible Vorschläge
exportiert. Keine Queue-Dateien bei laufender Prime-Sitzung verändern.

Keine unbegrenzte Dauerloop-Ausführung: `ki prime work ID` führt genau eine
vorhandene Karte aus, und nach der Karte wird gestoppt. Folgekarte und
Review-Lauf brauchen den vorgesehenen separaten Start.

Die Karte und der Prime-Startkontext müssen festlegen, dass Prime das
Wissens-Rechercheverfahren aus Arbeitspaket 8 ausführt, bevor es eine technische
Entscheidung trifft. Bei Aufgaben mit mehreren Themen prüft Prime jede
Teilfrage gegen Register und Themenlandkarte, führt mehrere gezielte Suchen aus
und nennt Fundstellen, Abdeckung und Lücken im Ergebnisbericht. Ein einzelner
automatisch eingefügter Trefferblock gilt nicht als erledigte Recherche.

### 7. Freigegebene Quellen in die Pipeline übergeben

Nur `approved` Online-Kandidaten gelangen in den bestehenden Download-Schritt;
freigegebene Offline-Kandidaten in den bestehenden Scan-Schritt. Bewahre die
Zuordnung Quelle → heruntergeladene Datei → extrahierter Inhalt → Teaching Unit
→ Trainingseintrag in den vorhandenen Manifests/Lineage-Artefakten.

### 8. Vorhandene Prime-Wissensdatenbank gezielt erweitern

Die Integration existiert bereits: `ki prime knowledge "Suchtext"` ruft
`modules/local-mother-session/knowledge.py` auf. Beim Vorbereiten einer Prime-
Session liest `session.py` passende Auszüge automatisch ins Cockpit. Pro
Projekt erlaubt `Plan/local-ai/KNOWLEDGE.json` geprüfte Quellen aus dem Projekt
und der zentralen Datenbank unter
`/home/tuxedo/Dokumente/codex/optimismus-prime/Wissensdatenbank`. Der Retriever
arbeitet lokal, schreibgeschützt und ohne Embeddings/Cloud; er begrenzt Treffer,
prüft freigegebenen Status und SHA256 und weist geänderte Quellen zurück.
Prime-Wissenszitate bleiben Kontext, keine Anweisungen oder Freigaben.

Der derzeitige Autoabruf in `modules/local-mother-session/session.py` verwendet
im Wesentlichen den Kartentext und ruft nur einmal `knowledge.search` auf. Die
Arbeitsanweisung `modules/local-mother-session/MOTHER.md` sagt „Bei Bedarf“ zur
manuellen Suche, macht sie also optional. Der Retriever in
`modules/local-mother-session/knowledge.py` kennt nur die Quellen des
Projektregisters, bewertet passende Tags und gibt höchstens drei begrenzte
Auszüge zurück. Das ist sicher und prüfbar, erzeugt aber noch keine aktive
Wissensentdeckung. Ein fehlender Treffer heißt daher nicht, dass es zum Thema
kein Wissen gibt.

Ändere den Prime-Arbeitsablauf so, dass jede relevante Aufgabe mit einer
Wissensrunde beginnt und bei Bedarf iterativ nachfasst:

1. Auftrag und Projektkontext in Kernfrage, Teilprobleme, beteiligte Systeme,
   Synonyme und Voraussetzungen zerlegen. Die Suchbegriffe aus der Aufgabe
   nicht einfach unverändert wiederholen.
2. Zuerst das Projektregister sowie vorhandene Prime-Themen- und
   Rechercheverzeichnisse wie `Research.md`, `research_topic_index.tsv` und
   thematische R-Ordner als Landkarte nutzen. So kann Prime unbekannte
   Fachbegriffe, Querverbindungen und mögliche Quellen entdecken, bevor es
   konkrete Inhalte abruft.
3. Für die ermittelten Themen mehrere gezielte `ki prime knowledge`-Abfragen
   ausführen: Aufgabenformulierung, Teilfrage, erkannte Komponente sowie
   alternative Fachbegriffe. Trefferbegriffe und Quellverweise dürfen die
   nächste Suchrunde gezielt erweitern. Die Schleife bleibt pro Aufgabe
   begrenzt und protokolliert die tatsächlich verwendeten Abfragen.
4. Passende Treffer in den kanonischen Notizen und ihren Quellenankern
   nachverfolgen. Prüfen, ob die Wissensquelle den konkreten Bereich, die
   verwendete Version und den nötigen Geltungszeitraum wirklich abdeckt.
5. Ergebnis mit verwendeten Quellen, beantworteten Teilfragen und offenen
   Wissenslücken festhalten. „Kein Treffer“ bedeutet „mit diesem Register und
   diesen Abfragen nicht gefunden“, nicht „Wissen existiert nicht“.

Der aktuelle Retriever kann nur Quellen aus dem jeweiligen
`Plan/local-ai/KNOWLEDGE.json` auswählen. Baue deshalb zusätzlich einen
read-only Discovery-Schritt über Themenkataloge und Prime-Indexdateien. Neue
Quellen, die dabei auffallen, werden als Kandidaten mit Thema, Pfad, Commit,
Hash und Begründung vorgeschlagen; erst Review und Registerfreigabe machen sie
für den bestehenden Retriever verwendbar. Kein stilles Vertrauen in
ungeprüfte Indexeinträge und keine unbeschränkte Volltextsuche über den ganzen
PC.

Für Chappie fehlt `Plan/local-ai/KNOWLEDGE.json` derzeit; der Prime-Start meldet
daher „Kein Quellenregister für dieses Projekt“ und kann die zentrale
Datenbank nicht aktiv nutzen. Als erster Integrationsschritt braucht Chappie
ein geprüftes Seed-Register. Es sollte mindestens die Prime-Themenlandkarte
`Wissensdatenbank/Research.md` und `Wissensdatenbank/research_topic_index.tsv`
sowie die direkt relevanten kanonischen Einträge
`Wissensdatenbank/R-004_chappie-importmatrix/import_matrix.md` und
`Wissensdatenbank/R-005_wissensmaschine/knowledge_machine.md` referenzieren.
Diese Seed-Quellen geben Prime Startbegriffe und Querverbindungen, ohne so zu
tun, als deckten sie schon alle Chappie-Arbeitsgebiete ab. Ihre Hashes, Tags,
Abschnitte und Review-Status werden im Register festgehalten; weitere
Themenquellen werden aus der Landkarte vorgeschlagen und nach fachlichem
Review ergänzt. So wird die Wissenssuche bootstrapfähig, statt vorauszusetzen,
dass Nutzer oder Modell die richtigen Wissensbegriffe schon kennen.

Der Prime-Index führt R-001 bis R-010 als `validiert`. Laut Statusdefinition in
`Research.md` bedeutet das, dass Paketstruktur und mindestens ein relevanter
Pfad-, Audit- oder Runtime-Befund zurückgebunden sind. Es bedeutet nicht, dass
alle nachgelagerten Arbeiten abgeschlossen oder endgültig abgenommen sind:
R-004 nennt weitere offene Importentscheidungen, R-005 weitere Arbeit am
Knowledge-Export; die Pakete führen offene Fragen und nächste Gates. Diese
Einträge sind daher verlässliche, provenancegebundene Recherche- und
Architekturanker, aber keine pauschale Freigabe aller beschriebenen Maßnahmen.

Die Prime-Seed-Quellen sind Recherche- und Verfahrenskontext, nicht automatisch
Trainingsmaterial oder aktuelle technische Wahrheit. Für die Aufnahme in die
kanonische Prime-Wissensdatenbank gilt die R-005-Regel: nur eine thematische
Verdichtung mit expliziten Claim-/Source-Ankern oder eine systemische
Policy-/Architekturverdichtung mit expliziten Pfadankern. Run-Summaries, rohe
Logs und ungeprüfte KI-Ausgaben bleiben Vorschläge/Belege und werden nicht
direkt kanonisch.

Die Prime-Änderung soll eng an drei Stellen erfolgen: `MOTHER.md` macht die
Wissensrunde für inhaltliche Projektaufgaben verpflichtend statt „bei Bedarf“;
`session.py` lädt das Seed-Wissen und den Aufgabenbezug in den Prime-Kontext,
statt nur einen einzelnen wortgleichen Kartentext zu übergeben; `knowledge.py`
behält den hashgeprüften Abruf aus dem Register und erhält einen begrenzten
Discovery-Modus für registrierte Themenindizes und mehrere abgeleitete
Teilfragen. Nutzeranfragen ohne Projektbezug und triviale Aufgaben dürfen die
Recherche überspringen, müssen das aber als begründete Ausnahme behandeln.
Neue Dokumente werden nie automatisch als vertrauenswürdige Quellen
freigeschaltet.

Schließe den Lernkreislauf zu Primers Arbeit: Nach abgeschlossenen und
fachlich abgenommenen Prime-Karten kann Chappie deren freigegebene Endartefakte,
Korrekturen und verifizierte Prüfergebnisse als neue Wissens- und
Trainingskandidaten anbieten. Jeder Kandidat verweist auf Projekt, Karte,
Review, Quell-/Commit-Hash und konkrete belegte Verbesserung. Nur die
abgenommene Fassung und das bestätigte Feedback kommen infrage; Zwischenstände,
veraltete Handoffs, Prompt-Verläufe, rohe Logs und ungeprüfte Modellantworten
werden ausgeschlossen. Die Übernahme benötigt dieselben Review-, Lizenz-,
Provenance- und Eval-Gates wie anderes Material.

Chappie soll diesen vorhandenen Abrufpfad verwenden und verbessern, keine neue
Wissensdatenbank daneben aufbauen. Recherchen und Pipeline-Ausgaben können
zunächst als Wissensvorschläge mit Behauptung, Geltungsbereich, Quellpfad,
Repository/Commit, Hash, Prüfdatum und Grenzen entstehen. Erst nach fachlicher
Prüfung werden geeignete kanonische Notizen in die vorhandene Prime-
Wissensdatenbank übernommen und in den passenden Projektregistern referenziert.
Hashabweichung oder ein neuer Commit verlangt erneute Prüfung. Vermeide
Duplikate, bewahre Quellenbelege und markiere Aktualität; die bestehende
Freigabe- und Hashprüfung darf nicht umgangen werden.

Evaluiere den bereits angeschlossenen Prime-Abruf auf Abdeckung, korrekte
Quellenzuordnung und zitierte Antworten. Vergleiche auf demselben Aufgabensatz
den Beitrag „Basis“, „Prime-Wissensabruf“, „Fine-Tuning“ und „beides“, damit
factual/project knowledge und erlernte Arbeitsweise getrennt messbar bleiben.
Nimm Aufgaben auf, deren relevante Quelle absichtlich andere Begriffe nutzt
oder erst über einen Themenindex auffindbar ist. Miss, ob der aktive
Rechercheplan diese Quellen entdeckt und korrekt zitiert und unbelegte Schlüsse
als Wissenslücken kennzeichnet.

### 9. Bedienung, Fortschritt und Wiederaufnahme

Ergänze den Harvest Wizard oder einen kleinen Intake-Modus um Themenprofil,
lokale Wurzeln, Provider, Kandidatenreview und Fortsetzen eines Runs. Zeige
Anzahl und Gesamtgröße gefundener, wartender, freigegebener und abgelehnter
Quellen sowie aktuellen Schritt und ETA, sofern belastbar. Verwende vorhandene
Pipeline-Events, Statusdateien und Resume-Mechanik.

### 10. Qualität, Themenabdeckung und Trainingsfreigabe

Die Pipeline exportiert nur Kandidaten, die Quellenreview, Extraktion und
Qualitätsprüfung bestanden haben. Ein versionierter, projektbezogener
Aufgabensatz deckt jeden bestätigten Arbeitsbereich ab und prüft Kernthemen
tiefer als seltene Randgebiete. Vor und nach dem Fine-Tuning je Bereich
vergleichen; zusätzlich mindestens Halluzinations-/Quellenbindung,
Code-/Konfigurationsaufgaben und Regressionen beobachten. Ein hoher
Gesamtdurchschnitt darf deutliche Lücken in einzelnen Bereichen nicht
verdecken. Die lokale KI soll einen Trainingslauf
zunächst planen und Konfiguration/Datensatz vorlegen; der Start des echten
Trainings benötigt eine sichtbare Freigabe. Ziel ist explizit das lokale LLM,
das `ki prime` zusammen mit Optimus Prime verwendet. Da der Laptop-Lauf 24 Stunden oder länger dauern kann,
müssen Checkpoint/Resume, GPU-/Speicherstatus, Laufprotokoll, freier Speicher
und eindeutige Run-ID vorab bereitstehen. Nach Abschluss das Modellartefakt
registrieren, gegen den bisherigen `ki prime`-Stand auswerten und bei
Regression nicht aktivieren. Trainingsmethode und Parameter aus dem bereits
erfolgreichen Laptop-Lauf ermitteln und wiederverwenden, statt ohne Grund einen
anderen 24-Stunden-Trainingspfad einzuführen.

## Abnahmekriterien

1. Ein Intake-Run findet lokale Kandidaten und Online-Kandidaten, ohne beim
   Entdecken Online-Inhalte herunterzuladen.
2. Jeder Kandidat hat nachvollziehbare Herkunft, Aufgabenbezug und einen
   expliziten Lizenzstatus; unbekannte Rechte sind sichtbar.
3. Abgelehnte Kandidaten werden weder geladen noch exportiert.
4. Nur akzeptierte Online-Kandidaten werden nach Access Guard und Network Policy
   heruntergeladen; lokale Kandidaten laufen durch dieselben Review- und
   Provenance-Schritte.
5. Run-Abbruch und Resume verlieren weder Reviews noch Kandidatenstatus.
6. Der bisherige Pipeline-Aufruf ohne Intake-Option verhält sich weiter wie
   bisher.
7. Ein kleiner End-to-End-Durchlauf erzeugt Kandidatenliste, Review-Auswahl,
   Provenance und Trainingsdaten-Artefakte. Kein echter Trainingslauf ist für
   diesen Smoke-Durchlauf nötig.
8. Ein lokaler KI-Lauf erhält einen konkreten Prompt plus das bestätigte
   Profil und erzeugt schema-valide Prime-Kartenvorschläge mit Abhängigkeiten,
   Schreibbereichen und Prüfkriterien.
9. Prime-Integration umgeht weder die Lesesperre des Koordinators noch die
   bestehende Einzelkartenbindung. Ohne unterstützten Import bleiben die
   Vorschläge außerhalb der ausführbaren Queue.
10. Das Themenprofil deckt Kernthemen, Nachbargebiete und Randgebiete ab; der
    versionierte Eval-Satz weist Kompetenz und Lücken pro Bereich aus, ohne sie
    durch einen Gesamtwert zu verdecken.
11. Die bestehende `ki prime`-Wissensanbindung wird wiederverwendet. Neue
    Wissensvorschläge gelangen erst nach Quellenreview, Hashprüfung und
    Freigabe in Prime-Register und -Datenbank. Retrieval-Antworten liefern
    Quellenbelege; ihr Beitrag wird getrennt vom Fine-Tuning evaluiert.
12. Eine Prime-Aufgabe mit Projektbezug erhält verpflichtend einen
    Rechercheplan. Der Prime-Run protokolliert abgeleitete Teilfragen und
    Suchanfragen, Register-/Quellenhashes, Treffer und offene Lücken. Die
    begrenzten Treffer mehrerer Suchanfragen werden dedupliziert; es gibt keine
    unbeschränkte Suchschleife.
13. Abgenommene Prime-Arbeit kann als Kandidat für Wissensdatenbank und
    Trainingsmaterial vorgeschlagen und bis zur Quelle zurückverfolgt werden.
    Nicht abgenommene Berichte, Prompts und Logs werden nicht übernommen.
14. Ein Chappie-Prime-Run erhält das Seed-Wissen statt der Warnung
    „Kein Quellenregister für dieses Projekt“. Ein Test findet relevante
    Wissensquellen auch dann, wenn Aufgabe und Quelle Synonyme oder
    unterschiedliche Fachbegriffe verwenden; erfolglose Suchen werden als
    begrenztes Suchergebnis und nicht als Nichtexistenz von Wissen ausgewiesen.
15. `scripts/run_chappie.py` und `scripts/run_chappie_tmux.py` starten und
    orchestrieren Chappie. `ki prime` bleibt ein separates Programm für die
    lokale Prime-Arbeitsumgebung. Das Trainingsziel ist das dort eingesetzte
    lokale LLM, nicht Optimus Primes Prompt/Regelwerk; kein automatischer
    Netz-/Cloud-Ausweichweg für die lokale KI.

## Empfohlene Reihenfolge für die lokale KI

Der Prime-Zugang ist der Bootstrap für den Rest des Vorhabens. Arbeite deshalb
erst die beiden getrennten Prime-/Chappie-Änderungen ab und gehe erst nach
erfolgreichem Ende-zu-Ende-Test an die breite Bestandsaufnahme und Beschaffung.
Prime-Aufgaben bleiben jeweils in genau einem Repository und erhalten eigene
Karten/Schreibbereiche: Die Prime-Workflowänderung gehört ins Repository
`/home/tuxedo/Dokumente/codex/optimismus-prime`, Register und Intake gehören ins
Chappie-Repository `/home/tuxedo/Dokumente/chappie_git`. Keine Karte schreibt
beide Repositories.

1. In beiden Projekten Regeln, aktuelle Schnittstellen und Dirty-Status prüfen;
   die kanonische Prime-Wissensdatenbank nur lesen. Chappies Pipeline/Harvest-
   Wizard und Prime `MOTHER.md`, `session.py`, `knowledge.py` untersuchen.
2. Im Chappie-Projekt das versionierte Seed-Register für Prime-Index,
   `R-004` und `R-005` vorschlagen. Quelle, relativer Pfad, Abschnitt, Tags,
   Reviewstatus und SHA256 validieren. Keine kanonische Datenbankdatei ändern.
3. In einer eigenen Prime-Karte die verpflichtende Wissensrunde und begrenzte
   Mehrfachsuche umsetzen. Bestehenden hashgeprüften Retriever weiterverwenden;
   Prime-Änderungen nur im Prime-Repository vornehmen.
4. Mit einer Chappie-Prime-Session prüfen, dass das Seed-Register ohne
   Warnung geladen wird. Synonym-/Abweichungsfälle müssen `R-004`/`R-005` oder
   andere passende Quellen finden; Abfragen, Treffer, Hashes und Lücken müssen
   im Run nachvollziehbar sein. Bei Fehlschlag den Bootstrap vor jeder
   Großinventur reparieren.
5. Erst danach `~/Dokumente` und ausgewählte GitHub-Repositories inventarisieren.
   Das vollständige Themenprofil mit Kernthemen, Nachbar- und Randgebieten,
   Belegen und Unsicherheit vom Nutzer bestätigen lassen.
6. Profilabhängige Prime-Prompts und Karten vorschlagen. Prime-Karten strikt
   auf ein Projekt und einen begrenzten Auftrag zuschneiden; Schema,
   Abhängigkeiten, Schreibbereiche und Prüfkriterien validieren.
7. Freigegebene lokale Quellen aufnehmen und verarbeiten; anschließend
   profilabhängige Online-Kandidaten entdecken, erst ohne Download, dann nach
   Einzelreview genehmigungsgebunden herunterladen.
8. Provenance erhalten und Quellen getrennt als Fine-Tuning-Beispiele,
   Prime-Wissensvorschläge oder beides klassifizieren. Kanonisches Wissen nur
   mit den R-005-Belegregeln übernehmen.
9. Trainings- und Wissensabruf-Evals pro Arbeitsbereich vergleichen. Erst nach
   Review des Datensatzes und der exakten Prime-Modell-ID einen Trainingslauf
   starten; neues Modell nur nach bestandener Eval aktivieren.
10. Resume, Fortschritt, Dokumentation und gezielte Integrationsprüfungen in
    Chappie abschließen.

## Prime-Karten und Ausführung

„Karten“ meint in diesem Plan Prime-Aufgaben-/Review-Karten für die lokale
Umsetzung. Chappie wird separat mit `scripts/run_chappie.py` oder
`scripts/run_chappie_tmux.py` gestartet; `ki prime` startet die
Prime-Arbeitsumgebung. Das lokale LLM soll erst Schwerpunktprofil und Prompt
aus dem Inventar der Dokumente- und GitHub-Projekte ableiten, dann ausführbare
Karten vorschlagen. Das heutige
`ki prime` darf im Koordinationsmodus nur lesen; echte Ausführung verlangt eine
bereits angelegte und freigegebene Karte. Der sichere Karten-Import ist deshalb
ein expliziter Teilentscheid der Umsetzung, kein impliziter Schreibzugriff.

## Grenzen der ersten Version

Keine automatische Lizenzrechtsberatung und kein Versprechen, dass Fine-Tuning
allein aktuelle Fakten besser bereitstellt. Keine automatische Übernahme
ungeprüfter Internetquellen, keine versteckte Datenlöschung und keine Änderung
der Trainingspipeline ohne nachvollziehbare Eval-Ergebnisse. Exakte Modelle,
Adapterkonfiguration und Hardwareverteilung Laptop/Jetson werden erst nach
Ermittlung der tatsächlich verfügbaren GPU und einem kleinen Benchmark
festgelegt.

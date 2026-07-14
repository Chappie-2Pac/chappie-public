geplante Optimierungen:

Pipeline:

Qualität:

- fasst bisher nur zusammen worum es geht, beinhaltet nicht das Wissen selbst um das es jeweils geht, es wird nur darüber geschrieben, was dieses Wissen enthält, das ist zu ungenau (vl Mistral-7B-instruct-v0.3 zu schwach für Augabe/ erstmal probieren weiter auf die Aufgabe zu optimieren - die Länge der jeweiligen Teaching Unit usw. muss erhöht werden, damit Inhalte nicht abgeschnitten oder verloren gehen - es darf kein Bottle Neck geben, ich habe die Einstellungen schon geändert, bitte überprüfen, übernehmen oder anpassen)
- Das PDF Dokument custom-llm-lab - Data curation script review-full.pdf wird in Firefox korrekt dargestellt, im bisher verwendeten Programm aber nicht, da treten Darstellungsfehler auf, die dann auch weiterverarbeitet werden und in den Chunks und Teaching Units landen. Bitte alle PDF Dokumente aus Firefox transkribieren bzw. parsen usw. falls möglich.
- zusätzlich muss die Tokenlänge/ Länge der Teaching Unit erhöht werden damit auch Platz für Auszüge aus der Quelle (source/ Quell-Datei) (am beste komplette Zitate/ Auszüge/ die komplette Datei (bis zu bestimmter Größe) aufgeteilt in einzelne Teaching Units (z.B. bei PDF Dokumenten, damit man den größten Nutzen aus jeder Datei zieht, muss jede Datei komplett in Teaching Units umgewandelt werden, jedes PDF bekommt aber eine eigene Datei, es sollen nicht alle Teaching Units aus allen PDF's in eine Datei geschrieben werden, dadurch wird zusammenhängendes lernen ermöglicht und parallele abarbeitung), plus golden Nuggets Score + 0.5)
- Ich habe alle Programmpunkte getestet soweit möglich: der rote Faden funktioniert, jetzt müssen noch alle Verzweigungen funktionieren, die Internet-Suche, der Web-Server, alle Dokumentationen müssen überprüft und auf den aktuellen Stand gebracht werden und gehalten, die Logs, Tasks, Code-Änderungen und Pipelines die ich ausgeführt habe müssen ausgewertet werden. (seitdem dein wöchentliches Codex-Volumen abgelaufen ist)
- es muss jetzt überprüft und weiter optimiert werden, parallel mit Implementierungen fortfahren, da Chappie stabil.
- 1 Problem ist: man kann Tasks mit Chappie starten und das Terminal schließen und der Task läuft weiter. Wir brauchen eine Möglichkeit laufende Tasks anzuzeigen, mit detaillierten Informationen und der Möglichkeit, einen oder mehrere (falls möglich), in den Vordergrund zu holen. Wir brauchen im Chappie Taskmanager eine Übersicht über alle Scripte/ Prozesse/ Pipes/ Steps die gerade laufen ( da steht z.B. bei Name die ID mit bei, aktueller Schritt/ gesamter Schritt, vorraussichtliche Dauer aktueller Schritt/ vorraussichtliche Gesamtdauer alle Schritte)
- in der Sidebar unter System muss die Zeile CPU korrekt eingerückt werden, damit CPU mit RAM und GPU auf einer Höhe ist/ anfängt

Prio:
transcribe dauert zu lang, lange werden nur ca. 50% der GPU genutzt - später 100% (bitte bei großen Runs/Datenmengen automatisch max_performance als preset statt balanced und entsprechende Option in den Einstellungen und im Wizard/ Assistenten einfügen)
- pipeline 20260103_012020_8ec0e436 arbeitet an pipeline 8/19, step=transcribe - im Hintergrund tritt jedoch ein Fehler auf, transcribed_text.jsonl scheinbar zu groß, muss aufgeteilt werden für bessere Performance. Eine Datei (transcribed_text.jsonl) pro PDF/ Ordner/ ... erstellen statt alles in eine Datei schreiben, dadurch wird auch parallelisierung ermöglicht bei der abarbeitung bzw. erstellung! 
- die PDF's/ .md/ .py/ .txt/ ... müssen sauber von oben nach unten 100% komplett abgearbeitet werden, gern auch mehrmals (falls notwendig oder sinnvoll) um zu überprüfen ob etwas übersehen wurde/ zusätzlich gefunden wurde/ noch benötigt wird, um das lernen mit den Teaching_Units zu erleichtern.
- wenn man das Programm über run_chappie.py startet und Assistenten, Wizards nutzt um Pipelines zu starten, erhält man nicht die gleiche Ausgabe im Terminal, wie wenn man das Programm mit Befehlen und Argumenten startet.

03.01.26 18:06

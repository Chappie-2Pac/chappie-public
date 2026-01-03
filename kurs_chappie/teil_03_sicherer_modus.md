# Kurs Teil 03: Sicherer Modus (Access Guard)

## Ziel
Du verstehst, wie Chappie Netzwerkzugriffe schuetzt.

## Warum das wichtig ist
Chappie darf nichts ins Internet senden, ohne dass es erlaubt ist. Access Guard ist die Schranke.

## Schritt-fuer-Schritt
1) Settings ansehen:
```bash
cat storage/settings.json
```
2) Wichtige Keys merken:
- access_guard_enabled
- access_guard_mode
- network_policy
3) Pruefe, ob HTTPS erlaubt ist und HTTP blockiert wird.
4) Logs fuer Sicherheitsereignisse ansehen:
```bash
ls -la storage/logs
```
5) Optional: Security Events oeffnen:
```bash
rg -n "access_guard|network" storage/logs/security_events.jsonl
```

## Was du sehen solltest
- Access Guard ist aktiv
- Netzwerk-Policy erlaubt HTTPS und blockiert Unsicheres

## Mini-Uebung
Notiere dir, ob allow_https true ist und allow_http false.

## Loesungsweg
```bash
rg -n "allow_https|allow_http" storage/settings.json
```

## Typische Probleme
- Access Guard ist local-only: Rekey erlauben und Chappie neu starten

## Naechster Schritt
Teil 04: Workflows verstehen

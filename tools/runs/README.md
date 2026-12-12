# Durchlauf-Manifeste (Rücknahme)

Pro Arbeitsdurchlauf eine Datei `tools/runs/<run_id>.json`. Das Werkzeug `tools/savora_ruecknahme.py` nimmt damit genau diesen Durchlauf zurück.

```json
{
  "run_id": "kochmodus-ueberarbeitung-20261212",
  "beschreibung": "Kurzer Text, was der Durchlauf geändert hat",
  "baseline": "013c089",
  "commits": ["<sha1>", "<sha2>"],
  "dateien": ["cook-card.js", "styles-v2.css"],
  "ausgeschlossen": ["tools/savora_ruecknahme.py", "tools/runs/<run_id>.json"],
  "status": "aktiv"
}
```

- `run_id`: eindeutig, nur Buchstaben, Ziffern, `.`, `_`, `-`; gleich wie der Dateiname.
- `baseline`: Commit vor Beginn der Arbeit (zur Dokumentation).
- `commits`: NUR Commits dieses Durchlaufs, in Anwendungsreihenfolge (ältester zuerst). Merge-Commits werden mit `-m 1` zurückgenommen.
- `dateien`: betroffene Pfade (Ordner mit `/` erlaubt). Ungesicherte Änderungen daran stoppen die Rücknahme.
- `ausgeschlossen`: Pfade, die nie Teil der Rücknahme sind (Information; das Werkzeug selbst fasst sie nicht an).
- `status`: `aktiv` bis zur Rücknahme; danach setzt das Werkzeug `zurueckgenommen`.

Aufruf: `python3 tools/savora_ruecknahme.py <run_id>` (Trockenlauf) oder mit `--ausfuehren` (legt Branch `ruecknahme-<run_id>` an, kein Push, kein Merge).

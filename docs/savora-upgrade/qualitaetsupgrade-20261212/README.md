# Qualitätsupgrade qualitaetsupgrade-20261212

Auftrag: Savora_Qualitaetsupgrade_Claude (12.12.2026). Arbeitsstand: `arbeitsstand.json` (Status je Befund B01 bis B14, Belege, nächster Schritt).

- Fortsetzen nach Unterbrechung: Chat-Auftrag **SAVORA WEITER** → diesen Ordner und `git log 8c1b6406..qualitaetsupgrade` lesen, Smoke-Test, beim nächsten offenen Punkt weiter.
- Rücknahme: Chat-Auftrag **SAVORA ZURUECK** → `python3 tools/savora_ruecknahme.py qualitaetsupgrade-20261212` (Trockenlauf), dann `--ausfuehren`. Manifest: `tools/runs/qualitaetsupgrade-20261212.json`.
- Eigene Rücknahme nur des Kochmodus-Durchlaufs davor: **SAVORA KOCHMODUS ZURUECK** → `tools/runs/kochmodus-ueberarbeitung-20261212.json`.
- Sicherung des Ausgangsstands (ausserhalb des Repos): `Savora/sicherungen/qualitaetsupgrade-20261212/`.

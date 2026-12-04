# HPD Assistant Upranks Bot

Discord-Bot zur Verwaltung von Schichten, Leave of Absence (LoA) und Beförderungen (Upranks) innerhalb des Hamburg Police Department (HPD).

## Voraussetzungen

- Python 3.10 oder höher
- Ein Discord Bot-Token aus dem [Discord Developer Portal](https://discord.com/developers/applications)

## Einrichtung & Start

### 1. Virtuelle Umgebung & Abhängigkeiten

```bash
python -m venv venv
```

Aktivieren unter Windows:
```cmd
venv\Scripts\activate
```

Aktivieren unter macOS / Linux:
```bash
source venv/bin/activate
```

Abhängigkeiten installieren:
```bash
pip install -r requirements.txt
```

### 2. Konfiguration

Vor dem ersten Start die `config.json` im Hauptverzeichnis anpassen:

- `bot_token`: Token des Discord-Bots
- `guild_id`: ID des Discord-Servers für die Slash-Command-Synchronisierung
- `promotion_log_channel_id`, `loa_request_channel_id`, `rank_request_channel_id`, `inactivity_log_channel_id`, `shift_log_channel_id`: Zielkanäle für Logs und Anfragen
- `roles`, `ranks`, `required_trainings`: Rollen-IDs und Beförderungsstufen

### 3. Datenbank

Der Bot nutzt eine lokale SQLite-Datenbank (`bot_data.db`), die beim ersten Start automatisch über `database.py` initialisiert wird.

### 4. Bot starten

```bash
python bot.py
```

## Projektstruktur

- `bot.py` – Einstiegspunkt des Bots, lädt die Cogs und synchronisiert Commands
- `database.py` – SQLite-Datenbankzugriff und Initialisierung
- `config.json` – Server-, Kanal- und Rollenkonfiguration
- `cogs/` – Command-Module für Schichten (`shifts.py`), LoA (`loa.py`) und Upranks/Profile (`upranks.py`)

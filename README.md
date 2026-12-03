# Petlibro Pilot

Home-Assistant-Integration (HACS) für den **PETLIBRO Polar Wet Food Feeder** (Nassfutter-Automat mit drei Kacheln) – mit eigenen **Wochentags-Zeitplänen**, frei wählbarer **Kachel 1/2/3** und einstellbarer **Öffnungsdauer**.

Der Gerätezeitplan in der Petlibro-App ist datumsbasiert und muss nach drei Mahlzeiten neu gesetzt werden. Petlibro Pilot plant deshalb selbst in Home Assistant: zur Startzeit wird die gewünschte Kachel nach vorne gedreht, der Deckel geöffnet und nach der eingestellten Dauer wieder geschlossen.

## Funktionen

| Entität | Zweck |
|---|---|
| `select` Kachel | Kachel für „Kachel öffnen“ (1/2/3) |
| `number` Öffnungsdauer | Minuten (1–720) für „Kachel öffnen“ |
| `button` Kachel öffnen / Schließen / Eine Kachel weiterdrehen | Handbedienung; Weiterdrehen geht auch bei offenem Deckel (die nächste Kachel kommt unter die Öffnung, die Fütterung läuft weiter) |
| `switch` Zeitpläne aktiv | alle Zeitpläne des Geräts an/aus |
| `switch` Zeitplan *Name* | jeder Zeitplan einzeln an/aus |
| `sensor` Status | geschlossen / dreht / öffnet / offen / schließt / fehler – mit Attribut `grund` (wer geöffnet hat) |
| `sensor` Fresszeit heute | Minuten laut Petlibro-Cloud, Attribut `besuche` (Uhrzeit, Sekunden) |
| `sensor` Schale 1/2/3 gefressen seit Befüllung | Minuten je Schale (Fressbesuche werden der Schale zugeordnet, die gerade offen war – auch nach „Nächste Kachel“), Attribut `befuellt_um` |
| `button` Schale 1/2/3 neu befüllt, Alle Schalen neu befüllt | setzt die Fresszeit der Schale auf 0 (ohne Markierung zählt sie ab 0 Uhr) |
| `sensor` Aktuelle Kachel, Nächste Fütterung, Schließt um, Akku, WLAN | Anzeige |
| `binary_sensor` Deckel offen, Online, Deckel blockiert | Anzeige |

**Zeitpläne** werden unter *Einstellungen → Geräte & Dienste → Petlibro Pilot → Konfigurieren* angelegt: Name, Wochentage, Uhrzeit, Kachel, Dauer.

**Dienste** (für Automationen): `petlibro_pilot.open_plate` (Gerät, Kachel, Dauer), `petlibro_pilot.close`, `petlibro_pilot.rotate_to`.

**Ereignis** `petlibro_pilot_feed` mit `action` = `opened` / `closed` / `failed` – z. B. für Push-Mitteilungen.

**Öffnungen von außen:** Petlibro Pilot liest jede Minute das Arbeitsprotokoll des Geräts aus der Cloud. Öffnet jemand den Deckel in der Petlibro-App oder am Gerät, zeigt HA das als „offen“ an, mit Uhrzeit und Grund. „Schließen“ funktioniert dann auch aus HA. Wird in der App geschlossen oder schließt das Gerät nach 4 Stunden selbst, übernimmt HA das ebenfalls.

**Fresszeit:** Das Radar des Geräts meldet jeden Fressbesuch mit Dauer. Petlibro Pilot zeigt die Fresszeit heute (wie in der App) und ordnet sie jeder Mahlzeit im Verlauf zu.

Läuft Home Assistant während einer offenen Kachel neu an, wird die Schließzeit wiederhergestellt bzw. sofort geschlossen, wenn sie schon vorbei ist. Klappt das Schließen nicht, gibt es eine Benachrichtigung und alle 5 Minuten einen neuen Versuch.

## Katzenklo (Luma Smart Litter Box)

Seit 0.4.0 wird auch das **PETLIBRO Luma Smart Litter Box** (PLLB001) eingebunden:

| Entität | Zweck |
|---|---|
| `sensor` Status | bereit / arbeitet / angehalten / offline, Attribut `meldung` (z. B. „Abfalleimer voll“) |
| `binary_sensor` Problem, Abfalleimer voll, Online | Anzeige; bei einem Problem gibt es eine HA-Benachrichtigung |
| `sensor` Toilettengänge heute, Letzter Toilettengang, Letzte Reinigung, Streu-Füllstand | aus dem Protokoll der Cloud |
| `sensor` Reinigung fällig in / Filterwechsel in / Mattenwechsel in | Tage |
| `button` Reinigen, Streu ebnen, Luftreinigung, Stopp | wie in der App („Reinigen“ siebt nur die Klumpen aus) |
| `button` Streu komplett ausleeren | kippt **die ganze Streu** in den Abfallbehälter (zum Streuwechsel); unter Einstellungen, in der Karte nur nach zweitem Tippen, bei vollem oder fehlendem Abfallbehälter gesperrt |
| `button` Reinigungs- / Filtererinnerung zurücksetzen | nach der Wartung |
| `switch` Geruchsneutralisierung, Automatisch reinigen | Einstellungen |

**Ereignis** `petlibro_pilot_litter` mit `action` = `problem` (mit `message`), `ok` oder `visit` (Toilettengang mit `sekunden`, `gewicht`, `text`) – z. B. für Push-Mitteilungen.

Eigene Karte: `type: custom:petlibro-litter-card` (Status, Bedienung, Toilettengänge heute, Tagesverlauf, Wartung, Protokoll wie in der App).

## Dashboard-Karte

Die Integration bringt eine eigene Karte mit, die automatisch geladen wird (keine Ressource nötig):

```yaml
type: custom:petlibro-pilot-card
# device_id: …   # optional, sonst der erste Wet Feeder
```

Am besten in einer Ansicht vom Typ **Panel**. Die Karte zeigt den Futterautomaten von oben: Der Teller dreht mit, der Deckel öffnet sich, und während die Kachel offen ist, läuft ein Countdown-Ring. Dazu kommen:
- **Steuerung:** Kachel und Dauer wählen, öffnen oder schließen, weiterdrehen, Ton abspielen
- **Fütterungsplan:** Mahlzeiten anlegen, ändern und löschen, jede einzeln an/aus
- **Nächste Fütterung**, **Wochenplan** als Zeitleiste, **Verlauf** mit 7-Tage-Balken und **Gerätestatus**

Dienste für die Zeitpläne (auch für Automationen): `petlibro_pilot.add_schedule`, `update_schedule`, `delete_schedule`, außerdem `play_sound`.

## Einrichtung

1. HACS → Benutzerdefinierte Repositories → `https://github.com/xchillxx/petlibro-pilot` (Typ *Integration*) → installieren → HA neu starten.
2. *Integration hinzufügen* → „Petlibro Pilot“ → E-Mail und Passwort des Petlibro-Kontos.

> **Wichtig:** Petlibro erlaubt pro Konto nur eine aktive Anmeldung. Meldet sich Home Assistant an, wird die App abgemeldet (und umgekehrt). Empfehlung: ein zweites Petlibro-Konto anlegen, den Futterautomaten in der App mit diesem Konto teilen und das zweite Konto hier verwenden. Lehnt Petlibro ein Passwort mit mehr als 18 Zeichen ab („ILLEGAL_PASSWORD“, obwohl die App es annimmt), hilft ein kürzeres Passwort für das Konto.

Den Zeitplan in der Petlibro-App am besten leeren, damit sich App-Plan und HA-Plan nicht überschneiden.

## Hinweise

- Nutzt die (inoffizielle) Petlibro-Cloud-API wie die App; ohne Internet keine Steuerung.
- „Jetzt füttern“ öffnet laut Cloud immer die Kachel, die gerade vorne steht – darum dreht Petlibro Pilot vorher schrittweise und prüft nach jedem Schritt die gemeldete Position.
- Getestet mit simulierter Cloud; Rückmeldungen mit Diagnose-Download (*Gerät → Diagnose herunterladen*, Zugangsdaten werden geschwärzt) helfen.

Lizenz: MIT

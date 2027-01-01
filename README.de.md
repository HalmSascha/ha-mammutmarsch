🇬🇧 [English version](README.md)

<img src="icon.png" alt="Logo Mammutmarsch für Home Assistant" width="96" height="96">

# Mammutmarsch für Home Assistant

> **Zwei Adressen.** Das maßgebliche Repository liegt auf [GitHub](https://github.com/HalmSascha/ha-mammutmarsch), ein identischer Spiegel auf [Codeberg](https://codeberg.org/saschahalm/ha-mammutmarsch).
> Issues und Pull Requests laufen über GitHub, auf dem Spiegel sind sie abgeschaltet. HACS installiert nur von GitHub, also beim Hinzufügen als benutzerdefiniertes Repository die GitHub-Adresse verwenden.

Benutzerdefinierte Integration mit Lovelace-Karte, die die Events von
[mammutmarsch.de](https://mammutmarsch.de) in Home Assistant holt: Datum,
Distanzen, Start-/Zielort und Startzeitfenster jedes Mammutmarschs,
Nachtmammuts und Sonderformats. Mit deinem mammutmarsch.de-Konto kommen deine
Tickets, Startgruppen und Zielzeiten dazu.

Kein offizielles Angebot des Veranstalters. Die Integration liest dasselbe
Backend wie die Website. Das ist keine dokumentierte Schnittstelle und kann
sich ohne Ankündigung ändern.

## Was du bekommst

**Ohne Konto** (öffentliche Daten):

| Entität | Zustand | Attribute |
|---|---|---|
| Kalender „Events“ | nächstes Event | ganztägige Termine mit Ort, Distanzen, Startzeiten, Link |
| Sensor „Nächstes Event“ | Datum | Name, Ort, Distanzen, Startzeiten, Bild, Link, buchbar, Preis |
| Sensor „Anzahl Events“ | Zahl der gelisteten Events | buchbare Events |

**Mit Konto** (zusätzlich):

| Entität | Zustand | Attribute |
|---|---|---|
| Kalender „Meine Märsche“ | nächster eigener Marsch | z. B. „Mammutmarsch Potsdam 30 km · Startgruppe 24, 10:00“, vergangene Märsche mit Zielzeit |
| Sensor „Nächster eigener Marsch“ | Datum | Distanz, Startgruppe, Startzeit, Ort, Bild |
| Sensor „Tage bis zum nächsten Marsch“ | Tage | |
| Sensor „Anmeldungen“ | kommende Tickets | Tickets ohne Startgruppe |
| Sensor „Letzte Zielzeit“ | z. B. `5:35` | Event, Datum, Distanz, beendete Märsche |

Gut zu wissen:

- Eventnamen erscheinen ohne Distanz-Anhang („Mammutmarsch Mannheim“ statt
  „Mammutmarsch Mannheim - 30/42/60 KM“). Events in Großbritannien laufen in
  Meilen, die Einheit kommt aus dem Eventnamen.
- Startzeitfenster kommen aus dem strukturierten Feld, wenn der Veranstalter
  es befüllt hat, sonst aus dem vollen Eventtext deines Tickets, sonst aus dem
  Auszug der öffentlichen Liste. Der Auszug ist nach etwa 160 Zeichen
  abgeschnitten, eine abgeschnittene Liste endet mit „[…]“.
- Hat keine dieser Quellen ein Fenster und bist du angemeldet, wird das
  Fenster aus den wählbaren Startgruppen deiner Distanz abgeleitet (früheste
  bis späteste Gruppe, markiert mit „aus den Startgruppen“). Sonst zeigt die
  Karte „nicht angegeben“. Deine gebuchte Startzeit steht in der grünen
  Markierung.
- Ist noch keine Adresse veröffentlicht („wird noch bekannt gegeben“), steht
  als Ort Stadt und Land.
- Das Backend meldet bei vergangenen Tickets die *gebuchte* Distanz, nicht die
  gelaufene. Ein abgebrochener Marsch zeigt also die gebuchte Distanz mit
  deiner Zielzeit.

## Änderungsmeldungen

Ab der zweiten Abfrage vergleicht die Integration jeden Stand mit dem
vorherigen und löst für jede Änderung das Ereignis `mammutmarsch_changed` aus:

| `kind` | Wann |
|---|---|
| `event_added` / `event_removed` | ein Event kommt dazu oder verschwindet (vergangene Events werden nicht gemeldet) |
| `date_changed`, `location_changed`, `start_times_changed` | der Veranstalter ändert ein Event |
| `registration_added`, `registration_removed`, `registration_changed` | ein Ticket wird gekauft, storniert oder geändert |
| `starting_group_changed` | eine Startgruppe wird gewählt oder geändert |
| `result_added` | eine Zielzeit ist da |

Ereignisdaten: `kind`, `id`, `name`, `date`, `old`, `new`, `entry_id`.
Beispiel-Automation:

```yaml
triggers:
  - trigger: event
    event_type: mammutmarsch_changed
actions:
  - action: notify.mobile_app_handy
    data:
      title: Mammutmarsch
      message: >
        {{ trigger.event.data.name }} ({{ trigger.event.data.date }}):
        {{ trigger.event.data.kind }} {{ trigger.event.data.new or '' }}
```

Liefert das Backend eine leere Eventliste, schlägt die Abfrage fehl, statt
alle Events als entfernt zu melden.

## Installation

### Über HACS (empfohlen)

Die Integration ist im offiziellen HACS-Standardkatalog gelistet:

1. HACS öffnen und nach „Mammutmarsch“ suchen
2. „Mammutmarsch“ öffnen und herunterladen
3. Home Assistant neu starten

### Über HACS als benutzerdefiniertes Repository (Ausweichweg)

Falls die Suche die Integration nicht findet, als benutzerdefiniertes
Repository hinzufügen:

1. HACS → Menü (⋮) → Benutzerdefinierte Repositories
2. URL `https://github.com/HalmSascha/ha-mammutmarsch`, Typ *Integration*
3. „Mammutmarsch“ herunterladen und Home Assistant neu starten

### Manuell

`custom_components/mammutmarsch` nach `config/custom_components/` kopieren und
Home Assistant neu starten.

## Einrichtung

Einstellungen → Geräte & Dienste → Integration hinzufügen → „Mammutmarsch“.

| Feld | Bedeutung |
|---|---|
| E-Mail / Passwort | Optional. Beide leer lassen für nur öffentliche Events. |
| Länderseite | Welche Mammutmarsch-Seite gelesen wird. Deutschland (mammutmarsch.de, Standard) zeigt alle Events, Großbritannien nur die UK-Events, Dänemark, Spanien und Schweden die dort angebotenen. Namen und Texte kommen in der Sprache dieser Seite. |
| Passwort speichern | Optional, standardmäßig aus. Siehe unten. |

Das Passwort wird für ein Login-Token verwendet und nur gespeichert, wenn du
das auswählst. Gilt das Token nicht mehr, fragt Home Assistant nach einer neuen
Anmeldung. Die öffentlichen Events laufen in der Zeit weiter.

Eine Anmeldung mit Passwort beim selben Konto an anderer Stelle kann das Token
ungültig machen (beobachtet mit einem Skript, das sich jede Nacht anmeldet).
Home Assistant merkt das spätestens nach dem nächsten Neustart. Mit *Passwort
speichern* meldet es sich dann selbst neu an. Das Passwort liegt
unverschlüsselt in der Home-Assistant-Konfiguration (`.storage`) und ist Teil
der Backups. In der Diagnose ist es geschwärzt. Nachträglich speichern oder
entfernen geht über *Neu konfigurieren* im Menü des Eintrags.

Unter *Konfigurieren* lassen
sich das Aktualisierungsintervall in Stunden (Standard und Minimum 12 Stunden,
höchstens 168) und die Länderseite ändern. Das Backend wird höchstens zweimal
am Tag abgefragt, Änderungsmeldungen können also bis zu 12 Stunden nach der
Änderung auf der Website kommen.

## Lovelace-Karte

Die Integration bringt die Karte `custom:mammutmarsch-card` mit und meldet sie
selbst an. Sie zeigt die kommenden Events wie eine Saisontabelle: Bild,
Datum, Name, Ort, Distanzen, Startzeiten, eine grüne Markierung mit deiner
Distanz und Startgruppe, den Preis bei buchbaren Events und eine Tabelle
deiner Zielzeiten.

```yaml
type: custom:mammutmarsch-card
title: Mammutmarsch 2027
filter: all          # all | registered | bookable
year: 2027           # optional
show_images: true
show_results: true
max_items: 0         # 0 = alle
compact: false       # ein kurzer Eintrag pro Event, für kleine Dashboard-Kacheln
```

Alle Optionen gibt es auch im visuellen Editor.

### Ticket mit QR-Code

Die Karte `custom:mammutmarsch-ticket-card` zeigt den QR-Code deines nächsten
Tickets für den Check-in. Sie braucht die Anmeldung und hat keine Optionen:

```yaml
type: custom:mammutmarsch-ticket-card
```

Antippen öffnet den Code bildschirmfüllend auf weißem Grund, mit Name, Datum,
Startgruppe und Ticketnummer. Am Eventtag bleibt das Ticket bis Mitternacht
stehen, danach folgt das nächste. Hast du mehrere Tickets für denselben Tag,
erscheinen alle.

- Der Code enthält denselben Text wie der auf dem Ticket-PDF,
  `ticket/<Ticket-ID>` (im Januar 2027 mit fünf PDFs verglichen). Er entsteht
  in deinem Browser, nichts geht an einen anderen Dienst. An einem echten
  Check-in wurde er noch nicht gescannt, nimm das PDF also als Reserve mit.
- Home Assistant muss beim Check-in erreichbar sein, zum Beispiel mit der App
  über Mobilfunk. Ein Screenshot funktioniert ohne Verbindung.
- Behandle den Code wie das Ticket selbst. Jeder angemeldete Benutzer deines
  Home Assistant kann die Ticketdaten lesen, daran ändert auch das Ausblenden
  der Karte nichts.

## KI-unterstützte Entwicklung

Diese Integration ist mit KI-Unterstützung entstanden (Claude / Claude Code von
Anthropic), gesteuert und geprüft von Sascha Halm. Die Backend-Endpunkte
stammen aus dem öffentlichen Frontend von mammutmarsch.de.

## Lizenz

MIT, siehe [LICENSE](LICENSE). „Mammutmarsch“ ist ein Name des Veranstalters.
Dieses Projekt nutzt ihn nur, um zu sagen, welche Events es anzeigt.

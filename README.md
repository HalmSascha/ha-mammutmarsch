🇩🇪 [Deutsche Version](README.de.md)

<img src="icon.png" alt="Mammutmarsch for Home Assistant logo" width="96" height="96">

# Mammutmarsch for Home Assistant

> **Forge mirror.** The canonical repository is on [GitHub](https://github.com/HalmSascha/ha-mammutmarsch); an identical mirror is kept on [Codeberg](https://codeberg.org/saschahalm/ha-mammutmarsch).
> Issues and pull requests are handled on GitHub and are disabled on the mirror. HACS installs from GitHub only, so use the GitHub URL when adding this as a custom repository.

Custom integration and Lovelace card that bring the events of
[mammutmarsch.de](https://mammutmarsch.de) into Home Assistant: dates,
distances, start/finish locations and start windows of every Mammutmarsch,
Nachtmammut and special format. With your mammutmarsch.de account it also
shows your own tickets, starting groups and finish times.

Not affiliated with or endorsed by Mammutmarsch. The integration reads the
same backend the website uses; that backend is not a documented public API
and may change without notice.

## What you get

**Without an account** (public data):

| Entity | State | Attributes |
|---|---|---|
| `calendar.mammutmarsch_events` | next event | all-day entries with location, distances, start windows, link |
| `sensor.mammutmarsch_next_event` | date | name, location, distances, start windows, picture, link, bookable, price |
| `sensor.mammutmarsch_number_of_events` | number of listed events | bookable events |

**With an account** (additionally):

| Entity | State | Attributes |
|---|---|---|
| `calendar.mammutmarsch_my_marches` | next own march | e.g. "Mammutmarsch Potsdam 30 km · Startgruppe 24, 10:00", past marches with finish time |
| `sensor.mammutmarsch_next_own_march` | date | distance, starting group, start time, location, picture |
| `sensor.mammutmarsch_days_until_next_march` | days | |
| `sensor.mammutmarsch_registrations` | upcoming tickets | tickets without a starting group |
| `sensor.mammutmarsch_last_finish_time` | e.g. `5:35` | event, date, distance, finished marches |

Entity IDs depend on your language; the table shows the English ones.

Details worth knowing:

- Event names are shown without the distance suffix ("Mammutmarsch Mannheim"
  instead of "Mammutmarsch Mannheim - 30/42/60 KM"). Events in the UK use
  miles; the unit comes from the event name.
- Start windows come from the structured field if the organiser filled it in,
  otherwise from the full event text of your own ticket, otherwise from the
  short excerpt of the public list. That excerpt is cut after about 160
  characters; a cut list of windows ends with "[…]".
- If none of these has a window and you are registered, the window is derived
  from the starting groups you can choose for your distance (earliest to
  latest group, marked "from the starting groups"). Otherwise the card shows
  "not specified". Your booked start time is in the green marker.
- If no address is published yet ("wird noch bekannt gegeben"), the location
  is city and country.
- The backend reports the *booked* distance of a past ticket, not the
  distance you actually walked. A march you stopped early still shows the
  booked distance with your finish time.

## Change notifications

After the first update the integration compares every poll with the previous
one and fires a `mammutmarsch_changed` event for each change:

| `kind` | When |
|---|---|
| `event_added` / `event_removed` | an event appears in or disappears from the list (past events dropping out are not reported) |
| `date_changed`, `location_changed`, `start_times_changed` | the organiser changes an event |
| `registration_added`, `registration_removed`, `registration_changed` | a ticket is bought, cancelled or changed |
| `starting_group_changed` | a starting group is chosen or changed |
| `result_added` | a finish time is published |

Event data: `kind`, `id`, `name`, `date`, `old`, `new`, `entry_id`.
Example automation:

```yaml
triggers:
  - trigger: event
    event_type: mammutmarsch_changed
actions:
  - action: notify.mobile_app_phone
    data:
      title: Mammutmarsch
      message: >
        {{ trigger.event.data.name }} ({{ trigger.event.data.date }}):
        {{ trigger.event.data.kind }} {{ trigger.event.data.new or '' }}
```

If the backend returns an empty event list, the update fails instead of
reporting every event as removed.

## Installation

### Via HACS (recommended)

The integration is listed in the official HACS default store:

1. Open HACS and search for "Mammutmarsch"
2. Open "Mammutmarsch" and select Download
3. Restart Home Assistant

### Via HACS as a custom repository (fallback)

If the search does not find the integration, add it as a custom repository:

1. HACS → menu (⋮) → Custom repositories
2. URL `https://github.com/HalmSascha/ha-mammutmarsch`, type *Integration*
3. Download "Mammutmarsch" and restart Home Assistant

### Manual

Copy `custom_components/mammutmarsch` into `config/custom_components/` and
restart Home Assistant.

## Setup

Settings → Devices & services → Add integration → "Mammutmarsch".

| Field | Description |
|---|---|
| E-mail / password | Optional. Leave both empty for public events only. |
| Country site | Which national Mammutmarsch site to read. Germany (mammutmarsch.de, default) lists every event; United Kingdom only the UK events; Denmark, Spain and Sweden the events offered there. Event names and texts come in the language of that site. |
| Store password | Optional, off by default. See below. |

The password is used to obtain a login token and is not stored unless you
choose so. When the token is no longer valid, Home Assistant asks you to sign
in again; public events keep updating in the meantime.

A password login to the same account elsewhere can invalidate the token (seen
with a script that signs in every night). Home Assistant notices this at the
latest after its next restart. With *Store password* it then signs in again by
itself. The password is saved unencrypted in the Home Assistant configuration
(`.storage`) and is part of its backups. It is redacted in diagnostics. To
store or remove it later, use *Reconfigure* in the menu of the entry.

Under *Configure* you can change the update interval in hours
(default and minimum 12 hours, maximum 168) and the country site. The
backend is asked at most twice a day, so change notifications can arrive up
to 12 hours after the website changed.

## Lovelace card

The integration ships the card `custom:mammutmarsch-card` and registers it
automatically. It shows the upcoming events like a season table: picture,
date, name, location, distances, start windows, a green marker with your
distance and starting group, the price for bookable events, and a table of
your finish times.

```yaml
type: custom:mammutmarsch-card
title: Mammutmarsch 2027
filter: all          # all | registered | bookable
year: 2027           # optional
show_images: true
show_results: true
max_items: 0         # 0 = all
compact: false       # one short entry per event, for small dashboard tiles
```

All options are also available in the visual editor.

### Ticket with QR code

The card `custom:mammutmarsch-ticket-card` shows the QR code of your next
ticket for the check-in. It needs the login and has no options:

```yaml
type: custom:mammutmarsch-ticket-card
```

A tap opens the code full screen on a white background with name, date,
starting group and ticket number. On the day of the event the ticket stays
until midnight, then the next one follows. If you have several tickets for the
same day, all of them are shown.

- The code contains the same text as the one on the ticket PDF,
  `ticket/<ticket id>` (compared with five PDFs in January 2027). It is drawn
  in your browser, nothing is sent to another service. It has not been
  scanned at a real check-in yet, so keep the PDF as a fallback.
- Home Assistant must be reachable at the check-in, for example with the app
  over mobile data. A screenshot works without a connection.
- Treat the code like the ticket itself. Every signed-in user of your Home
  Assistant can read the ticket data, hiding the card does not change that.

## AI-Assisted Development

This integration was developed with the help of AI (Claude / Claude Code by
Anthropic), under the direction and review of Sascha Halm. The backend
endpoints were taken from the public frontend of mammutmarsch.de.

## License

MIT, see [LICENSE](LICENSE). "Mammutmarsch" is a name of its organiser; this
project only uses it to say which events it shows.

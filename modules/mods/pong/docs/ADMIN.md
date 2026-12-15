# AOE Pong — admin guide

This guide documents the tournament's Discord surface for the admin
staff. It is maintained with the mod; the pinned helper in
🤖 bot-commands links here (`admin_doc_url` in `conf/mod.yaml`).

## Where things live

| Place | What |
| --- | --- |
| /home > Mods > Pong | The mod's front door: registration and the admin menus |
| 📣 annonces | Round openings: the deadline, the tables with their players |
| 📅 planification | The planning board: ONE pinned message (all rounds), the scheduled matches sorted chronologically |
| 🏓 ᴛᴀʙʟᴇs | The table salons, generated per round (`R{round}-T{n}`) |
| 🗄️ ᴀʀᴄʜɪᴠᴇs | The settled salons, swept after the retention window |
| 🎞️ records | The rounds' results recaps (posted at each closure) + the recs zips for casters |
| ⚙️ ᴘᴏɴɢ-ꜱᴛᴀꜰꜰ | The settings panel, the journal, the candidates |
| 🎙️ caster-panel | The casters' scheduling surface: the pinned casts board and the Discord event doors (casters + admins) |
| 🤖 bot-commands | The pinned helper: what is running, where to register |

The ladder reads top-down: **T1 is the highest level**, Tn the bottom
(owner direction 2026-12-15). Round 1 pairs the roster seed-adjacently
(the two best seeds meet on T1); every later round walks a movement
off the previous one.

## The admin menus

- **menu:mod:pong:admin** (five buttons): setup (create the live
  tournament and import the test roster), validate (enroll the
  candidates), start (freeze and seed the roster), round (open the
  next round), reset (confirmed teardown of the test data).
- **menu:mod:pong:manage** (three buttons): refresh the live elo from
  the stats provider (the refresh also syncs the provider's history
  first, so a profile the store has never touched reads honestly
  instead of "unknown"; the snapshot's current in-game alias renames
  the roster entry and the round documents — the panels read the
  current name), preview the next round's draw (read-only), generate
  a test civ draft preset.

Round 2+ asks which movement rides (the preview asks for the same
pick before projecting):
- **Normal** (default): the montante/descendante over the whole chain —
  every winner climbs one table towards T1, every loser drops one
  towards Tn; T1's winner and Tn's loser stay.
- **Semi-blocked**: sealed 2-table series; on an odd count the bottom
  three tables group and chain internally.

The previous round must be complete (every table validated; the
admin's forced scores count) before the next round opens.

## The settings panel (⚙️ paramètres)

A pinned state message plus six buttons (the sixth wraps onto the
panel's second row):

1. **Open the next round** — same door as the admin menu's round. The
   button disappears from the panel while a round still runs
   (unsettled tables, not closed): no second opening by mistake. It
   returns once the round closes or every table settles; the engine
   refuses a double opening anyway (the previous round must be
   complete). The door opens a DEADLINE modal first: paste a Discord
   timestamp (off [hammertime](https://hammertime.cyou/)) or a plain
   `YYYY-MM-DD HH:MM` (the declared timezone) to pin the round's
   custom close; leave it empty to keep the declared window
   (wed→tue, 23:59 in the declared timezone). Round 1 opens straight
   on submit; a later round asks the movement first (the picked
   policy and the deadline open together).
2. **Close the round** — confirmed: the tables stop accepting
   results, every salon still standing archives, the boards refresh,
   and the 🎞️ records salon receives the round's results recap (a
   markdown table, one row per table, the winner bolded — posted by
   itself at the closure). The admin's forced score still settles
   closed tables (arbitration owns the last word). Idempotent.
3. **Purge the archives now** — confirmed: the archived salons delete
   immediately, ahead of the declared retention (`salon_retention_days`),
   and the archives category leaves with its last salon.
4. **Preview the draw** — the read-only projection of the next round;
   round 2+ asks which movement to project (the same pick as the
   opening).
5. **Generate a test preset** — a civ draft draw through the aoe2cm
   provider (the declared base preset plus the pool additions).
6. **Set the handbook** — the organizer's handbook link: a modal that
   pins (a full `https://` URL) or clears (an empty input) the
   override every surface reads (the table intros' handbook line,
   the bot-commands helper). The override survives the test env's
   reset; the declared `handbook_url` stays the read-only fallback
   (empty hides the line).

The panel refreshes at every lifecycle move (setup, validate, start,
round, close, sweep, reset) and shows the tournament state, the
current round with its deadline, the settled-tables count, the
retention, the timezone and the key channels. It renders in the
tournament's language.

## The table salons

Each `R{round}-T{n}` salon carries a five-button panel:

- **Declare the result** — a modal opens (score X-Y against the BO
  format); the declaration is pending.
- **Validate the result** — the table's OTHER player confirms.
- **Contest the result** — an admin settles; the salon stays pending.
- **Schedule the match** — either player opens the appointment doors:
  - *Set the date*: paste a Discord timestamp (build one at
    [hammertime](https://hammertime.cyou/en)) or a plain
    `2026-12-17 20:30` (read in the declared timezone).
  - *Cancel the appointment*: either player drops the plan.
- **Edit the result (admin)** — the forced final score: whatever sits
  on the table (pending, contested, validated, nothing — the forfeit
  door) lands validated with the provenance kept.

A validated or forced result archives the salon: the writes lock, the
players keep read access, the salon moves to 🗄️ ᴀʀᴄʜɪᴠᴇs, and the
retention sweeper deletes it after the declared window (the settings
panel's purge button sweeps ahead of it).

The salon's intro carries the round's contract in short airy sections:
the two players with their [aoe2insights](https://www.aoe2insights.com)
links (the player's RELIC profile id — the
`aoe2insights.com/user/<id>` namespace, also the stats API's id; the
mapping is complete — the roster's ten ids were resolved off each
player's steam id, the last four off the organizer's current
aliases), the map and civ presets, the deadline as a Discord timestamp,
the schedule flow, the handbook line and the results flow. Every URL
(presets, hammertime, handbook) renders as a bare link — the
angle-bracket form, no embed preview card.

## The planning board (📅 planification)

ONE pinned message for every round (the earlier per-round pins no
longer stack: a fresh board sweeps the bot's stale pins first),
refreshed at every schedule or result move: the scheduled matches,
sorted chronologically; a match leaves the board as soon as its
result is validated (it was played). The board renders in the
tournament's language. The reset's cleanup deletes the board, unpins
the bot's leftovers in the salon and clears the stored key — the
planning messages are test data, they go with the Nettoyer.

## The round recap (🎞️ records)

At each round's closure the bot posts the results table by itself:
one markdown row per table (`| R3-T1 | **Aramatu** 3-1 Falcostrix |`),
the winner bolded, the unsettled tables marked "no result". The
records salon also carries the drafts/recs zips for the casters.

## The caster panel (🎙️ caster-panel)

The casters' own surface (the declared access keeps the salon to the
casters and the admins; the handlers re-check the role anyway):

- **Schedule a cast** — pick a round's table, then a modal asks when
  (a Discord timestamp or `YYYY-MM-DD HH:MM` in the declared
  timezone), where (the stream URL) and the length in hours (1-12,
  default 2): the bot creates the linked Discord scheduled event and
  records the cast. A caster holds at most TWO live casts.
- **My casts** — pick one of your live casts (the admins see every
  cast): reschedule it (a new start/length edits the event), change
  the match (the new table edits the event's title and description),
  or cancel it (confirmed: the event deletes, the slot frees).

The pinned board lists the guild's live casts and refreshes at every
lifecycle move and every cast action. The panel renders in the
tournament's language.

## The helper (🤖 bot-commands)

A pinned message refreshed at every lifecycle move, in airy sections:
the running tournament and round (the deadline as a Discord
timestamp), the four-step flow (register, the tables, the result,
the schedule), the key channels (annonces, planification, records,
casting) and the links (handbook + this guide).

## The declared settings (conf/mod.yaml)

| Key | Meaning |
| --- | --- |
| `locale` | The tournament's publication language: every rendered message (intros, announcement, boards, panels, helper) follows it, and the tournament itself is created with it — never the admin's client language |
| `bo_format` | The BO every table plays (BO5) |
| `round_window` | `wed_tue`: the round closes Tuesday 23:59 in the declared timezone |
| `timezone` | The deadline anchor (the display stays a Discord timestamp) |
| `salon_retention_days` | Days an archived salon waits before the sweep |
| `handbook_url` | The tournament handbook's DECLARED default (the tables' intro links it; empty hides the line). The organizer's **Set the handbook** button pins the guild's override — the effective link every surface reads |
| `admin_doc_url` | This guide (the helper links it) |
| `draft_map_preset` | The map pool preset |
| `civ_draft_base_preset` + `civ_draft_pool_additions` | The civ drafts' base and pool |
| `move_policy` | The default movement (`classic`) |

Every player-facing string renders from the mod's i18n catalog
(`conf/locales/en.yaml`, `fr.yaml`) in the **tournament's** language —
the round document carries the locale, nothing is hard-coded.

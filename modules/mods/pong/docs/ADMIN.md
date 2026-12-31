# AOE Pong — admin guide

This guide documents the tournament's Discord surface for the admin
staff. It is maintained with the mod; the pinned helper in
🤖 bot-commands links here (`admin_doc_url` in `conf/mod.yaml`).

## Where things live

| Place | What |
| --- | --- |
| /home > Mods > Pong | The mod's front door: registration, the caster toggle and the admin menus |
| 📣 annonces | Round openings: the deadline, the tables with their players |
| 🏆 tournois | The tournaments view: the live tournament's name, phase and counts — a read post, no buttons under the pin |
| 📅 planification | The planning board: ONE pinned message (all rounds), the scheduled matches sorted chronologically |
| 🏓 ᴛᴀʙʟᴇs | The table salons, generated per round (`R{round}-T{n}`) |
| 🗄️ ᴀʀᴄʜɪᴠᴇs | The settled salons, swept after the retention window |
| 🎞️ records | The settled results' lines (posted as they settle) + the recs zips for casters |
| 🏁 recaps | The round's results recap (an embed, posted at each closure) |
| ⚙️ ᴘᴏɴɢ-ꜱᴛᴀꜰꜰ | The settings panel, the journal, the caster panel |
| 🎙️ caster-panel | The casters' scheduling surface: the pinned casts board and the Discord event doors (casters + admins) |
| 🤖 bot-commands | The pinned helper: what is running, where to register |

The ladder reads top-down: **T1 is the highest level**, Tn the bottom
(owner direction 2026-12-15). Round 1 pairs the roster seed-adjacently
(the two best seeds meet on T1); every later round walks a movement
off the previous one.

## The admin menus

- **menu:mod:pong:admin** carries the scope's **Repair channels &
  roles** door ALONE (the owner's 2026-12-28 arbitration moved it
  here from the home menu; the 2026-12-31 merge retired the
  platform's own repair door that rode beside it — the two buttons
  ran the same provisioning under the same label. The merged door
  keeps every action of both: the platform guard's reach — the
  BOT_ADMINS operators, the Discord administrators, the
  manage-guild hands and the bot-admins role — plus the mod's
  superset pass, the pins and the five boards under the
  single-flight lock): the TEST cycle
  lives on the 🧪 tester panel, the PROD lifecycle on the ⚙️ settings
  panel (below). The TEST ROSTER rides the 🧪 tester door alone
  (2026-12-21): a tournament created through the ⚙️ Configure wizard
  opens on the players' own registrations — nobody lands uninvited,
  and the validation bridges the tournament's own participants
  (the door's newcomers included), never the static test list.
  The test roster lands on a FRESH creation alone (2026-12-21, the
  evening report): a wizard that RECONFIGURES a standing tournament
  never re-imports it — the seats it finds stay exactly what they
  are, a withdrawn test seat never returns through the wizard, and
  the pending applications follow the same rule (the bridge rides
  the import alone). The Nettoyer, from the enrollment states,
  CLEARS the roster (the tournament stays standing and reusable,
  the teardown door stays closed — #505): the seats leave with the
  rest of the test data and the registrations start over clean.
  The ORIGIN is fixed at birth (2026-12-21, the incident report):
  a tournament born in the 🧪 tester panel carries the test flag
  and the cleanup owns it; a tournament born anywhere else is NOT
  the tester's to touch — the Nettoyer refuses BEFORE a single
  document moves (nothing is wiped, the confirmation never even
  opens), the 🧪 setup and validate doors refuse a prod-born
  tournament, and the ⚙️ wizard refuses a tester-born one (the test
  tournament leaves through the 🧪 cleanup, never a prod
  reconfigure). The roster import rides a TESTER-BORN creation
  alone: an import request that reaches a prod-born tournament
  never lands a single test seat.
- The **menu:mod:pong:manage** menu is RETIRED (2026-12-15): its elo
  refresh moved to the settings panel and its draw
  preview / civ preset doors already lived there. The home carries
  the admin flip alone — the draw and the elo live in ⚙️ paramètres.
  The elo refresh also syncs the provider's history first, so a
  profile the store has never touched reads honestly instead of
  "unknown"; the snapshot's current in-game alias renames the roster
  entry and the round documents — the panels read the current name.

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

A pinned state message plus seven doors (the sixth and seventh
wrap onto the panel's second row):

1. **Configure the tournament** — the setup wizard (round 28): a
   five-field modal (the name, the handbook link, the registrations'
   close, the map and civ draft presets — every field pre-filled
   with the standing configuration), then an ephemeral board for the
   type (Pong alone today), the language, the timezone and the match
   format (BO1/3/5/7 — the civ draft's pool follows the BO, two civs
   a game plus five spare). With no live tournament the Create door
   creates and announces the registrations' opening; with a live
   tournament the SAME wizard re-opens pre-filled (the live
   tournament's own name and language, the pinned registration
   deadline) and its door reads **Apply**: the pins refresh, the live
   tournament takes the wizard's name (the settings panel and the
   pinned views retitle with it, 2026-12-21), the tournament itself
   never resets and the announcement never repeats.
   The handbook is this wizard's field since the standalone door
   retired (2026-12-20): the pre-filled answer is the whole truth —
   an empty answer CLEARS the pin (the reads fall back to the
   declared `handbook_url`, empty hides the line). The override
   survives the test env's reset.
2. **Preview the draw** — the read-only projection of the next
   round, BEFORE the opening click; round 2+ asks which movement to
   project (the same pick as the opening). The preview runs DURING
   the registrations too (2026-12-21): while the candidates enroll
   the projection rides the registered candidates — the round-1
   seed-adjacent draw the current sign-ups would make (empty
   registrations refuse with the honest "nobody to project" line).
   The projection reads the phase roster EXACTLY (2026-12-21, the
   evening report): the ten-player test roster never mixes into a
   standing tournament's draw anymore — it lands on a fresh 🧪
   creation alone, and the Nettoyer clears it from the enrollment
   states, so the preview draws the registered players alone.
   A seat born after the last refresh holds no level (2026-12-22):
   the registration lands the linked aoe2 relic id alone, the level
   only rides the Actualiser les elo click — such a seat displays
   « niveau jamais actualisé » instead of a bare (0), and the
   footer counts the seats to seed. Refresh the elos before opening
   (the draw pairs on the refreshed seed, zeros would skew the
   tables). An UNPLAYED table no longer blocks the projection
   (2026-12-27 evening): its outcome rides as placeholders —
   « Vainqueur R4-T3 » and « Perdant R4-T3 » at the very seats the
   movement would give them — while the real opening still refuses
   until every table settles (a placeholder never seats a real
   round, and the placeholders leave the "seats to seed" count
   alone).
3. **Round management** (2027-01-01: the open and the close doors
   merged — one selector, every round still standing): the door
   lists each standing round with its own state (complete, N
   results pending, N tables waiting on results) plus the NEW
   round. The picked round answers with its own hands:
   - **Close this round** — confirmed: the tables stop accepting
     results, every salon still standing archives, the boards
     refresh, and the 🏁 recaps salon receives the round's results
     recap (an embed, one field per table, the winner bolded —
     posted by itself at the closure). The admin's forced score
     still settles closed tables (arbitration owns the last word).
     Idempotent. The 2027-01-01 incident: a round opened while the
     previous one never closed — the recap never posted, the old
     door could only read the latest round. The selector names ANY
     standing round, so the orphan round still closes and its
     recap still posts.
   - **Pursue the opening** — a progressive round's own wave: the
     tables whose feeders settled since the last pass materialize
     (the salons keep their R{round}-T{n} names), the still-blocked
     ones keep waiting; the idempotent call answers "nothing new"
     honestly.
   The NEW round keeps its DEADLINE modal: paste a Discord
   timestamp (off
   [hammertime](https://hammertime.cyou/)) or a plain
   `YYYY-MM-DD HH:MM` (the declared timezone) to pin the round's
   custom close; leave it empty to keep the declared window
   (wed→tue, 23:59 in the declared timezone). Round 1 opens straight
   on submit; a later round asks the movement first (the picked
   policy and the deadline open together).
   The progressive opening (2027-01-01): the previous round no
   longer needs to be COMPLETE — the round opens BY PIECES. A
   next-round table seats once the feeders it reads carry validated
   results (the settled players play ahead, the still-playing ones
   stay in their old salons); the tables still watching an
   unsettled feeder ride the round document's pending list and
   materialize on the next wave — the selector's pursue click, or
   the validation's own tail (the AUTO-WAVE: the feeders that
   settled seat the next tables by themselves). A round whose
   every table carries a validated result CLOSES BY ITSELF (the
   AUTO-CLOSE: the recap posts, the salons archive, the journal
   names the bot) — the orphan-recap incident never returns. The
   manual close stays for the rounds stalled at the deadline. ONE
   limitation rides the progressive opening: the waitlist
   mechanics (the rejoin, the replacements, the paired admissions,
   the refit) run at a FULL opening alone — a reshuffle between
   waves would move players under standing salons; a progressively
   opened round seats its waiters at the next complete opening.
4. **Start the registrations / Start the tournament** — the label
   follows the live answer (2026-12-20): while no tournament exists
   the door reads "Start the registrations" and opens the Configure
   wizard (the creation IS the registrations' opening, the
   announcement included); once a tournament exists it reads "Start
   the tournament" and freezes the registry — the candidates enroll,
   the roster seeds. The button disappears while the tournament
   runs.
5. **Archive management** (2026-12-31: the door opens a menu, the
   owner's split — one button, two hands):
   - **Clean the expired salons** — the retention's own pass on demand
     (the hourly sweeper's very call): only the salons past the declared
     window (`salon_retention_days`) go, safe to click whenever, no
     confirmation needed.
   - **Purge the archives** — confirmed: EVERY archived salon deletes
     immediately, ahead of the declared retention, and the archives
     category leaves with its last salon.
6. **Refresh the elo** — the retired manage menu's action: the live
   elo refresh from the stats provider, with the provider's history
   synced first and the current in-game aliases carried into the
   roster and the round documents. The refresh follows the phase
   (2026-12-21): while the registrations stand it ratchets and
   reseeds the CANDIDATES (run it at the registrations' close to
   seed the levels before the draw), once the tournament runs it
   covers the enrolled participants. A seat that predates the
   register door's binding resolution carries no platform id — the
   refresh resolves the aoe2 account LINKED to the Discord account
   through the platform's registration seam (the same seam as the
   door) and the pair lands the relic id on the seat: one refresh
   repairs the old seats, the next ones read it directly. Players
   with no platform binding read "unknown" honestly — the refresh
   never invents a level.
7. **Player management** (2026-12-28) — the admin picks a seat and
   confirms: an enrolled player's seat stops at the close of the
   current round (the mid-tournament departure below), a candidate's
   registration cancels on the spot. The evening amendment: the
   select lists the DEPARTED seats too — a withdrawal by mistake
   re-enters on the same door without the player's own click (a
   departure from the current round returns to the EXACT seat with
   its result, an older one rides the waitlist back, approximately
   at the seed it left with). The door journals its act (the forced
   departure and the forced re-entry name the admin) and the /logs
   stream names the actor on both moves (the 2026-12-28 morning
   report: the departure read no admin); the player side (roles,
   bindings, the register panel) follows the same platform seam as a
   self-service withdrawal.
The scope's **Repair channels & roles** door rides the ADMIN menu
(/home > Mods > Pong > Admin), not this panel: a repair door must survive its
own folder - an uninstall that drops the channels takes every pinned
door with them (the 2026-12-16 brick), while the admin menu opens from
the mods menu, outside the folder. The door is single-flight per
guild: a second click while a repair is already running gets a busy
reply instead of a second overlapping provisioning pass (the 2026-12-16
double-install: two Install clicks four seconds apart each built the
folder from scratch).

The panel refreshes at every lifecycle move (setup, validate, start,
round, close, sweep, reset) and shows the tournament state, the
current round with its deadline, the settled-tables count, the
retention, the timezone and the key channels. The panel's title
carries the live tournament's own name (2026-12-21): the wizard's
Apply rename reads on it immediately. It renders in the tournament's
language.

## The tournaments view (🏆 tournois)

The tournaments view mirrors the tournament (2026-12-21): the moment
the wizard opens the registrations the tournament IS the visible
tournament — the panel carries the tournament's own name and its
phase follows the cycle: **Inscriptions ouvertes** while the
candidates enroll, **Ouverte** once the freeze seeds the roster, and
**Fermée** when the reset purges the tournament (a cleared tournament
stays open on the view — the roster drops but the tournament
stands). The cleanup only ever purges or clears a TEST-born
tournament (2026-12-21, the incident report): a prod-born
tournament's data never leaves through the 🧪 Nettoyer — the door
refuses before a single document moves. The wizard's opening creates the underlying
season when none stands (a previous season must close first — the
reset's purge frees the gate); every sync refreshes the pinned
panels immediately, and the platform's 5-minute refresher heals any
miss.

The salon renamed from 📅 saisons (2026-12-21) to prepare for the
various tournament types; the repair door carries the rename to the
live server. The pin is a READ POST (the owner's 2026-12-21 rule):
no button under it — the registration lives in the 🚪 accueil home
menu, the candidates and participants in their own salons, the
tournament's lifecycle on the ⚙️ settings panel. The name readies the
fit with the various tournament types (the wizard's type step).

## The table salons

Each `R{round}-T{n}` salon carries a five-button panel:

- **Declare the result** — a modal opens (score X-Y against the BO
  format); the declaration is pending. The OTHER player's
  declaration of the SAME score is their validation, never a second
  declaration (2026-12-28): a matching score validates the standing
  result at once - over a contested one too, the agreement resolves
  the contest and no admin is needed.
- **Validate the result** — the table's OTHER player confirms.
- **Contest the result** — an admin settles; the salon stays pending.
  The publication tags the `Pong Admin` role: the ping — not the bare
  name — carries the arbitration call.
- **Schedule the match** — either player opens the appointment doors:
  - *Set the date*: paste a Discord timestamp (build one at
    [hammertime](https://hammertime.cyou/en)) or a plain
    `2026-12-17 20:30` (read in the declared timezone). The date
    stays within the round's window (2026-12-27 morning): a plan
    past the round's deadline plus fifteen days refuses — a mistyped
    year never boards a 2038 ghost on the schedule.
  - *Confirm the appointment*: the OTHER player signs the proposal —
    the plan appears in the planning only once BOTH players signed it
    (each reads the timestamp in their own clock).
  - *Cancel the appointment*: either player drops the plan.

  Every move publishes in the salon (the owner's 2026-12-23 evening
  direction): the proposal tags the opponent and tells them how to
  sign, the signature and the cancel announce themselves — the room
  follows the appointment's life (the receipts stay ephemeral). A
  MOVED or DROPPED plan hands its casts back (2026-12-24 evening): a
  cast rides the appointment it was planned on, so each of the
  table's casts cancels, its Discord event deletes and each caster
  reads a DM — the slots free for a fresh cast once the new plan
  carries both signatures (a re-proposal at the SAME epoch keeps the
  casts: the event still matches the plan).
- **Edit the result (admin)** — the forced final score: whatever sits
  on the table (pending, contested, validated, nothing — the forfeit
  door) lands validated with the provenance kept.

A validated or forced result archives the salon: the writes lock, the
players keep read access, the salon moves to 🗄️ ᴀʀᴄʜɪᴠᴇs, and the
hourly retention sweeper deletes it once the declared window passes.
(The sweeper now actually runs — 2026-12-31: it used to start at bot
build time, before the event loop existed, so the loop never turned and
the archives piled up; it starts from the cog's setup hook now, inside
the running loop. The settings panel's purge button sweeps ahead of it
— see the Archive management door below.)

The salon's intro carries the round's contract in short airy sections
and PINS (2026-12-24 evening): the salon's discussion grows long, the
pinned contract stays one tap away. The intro lists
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
refreshed at every schedule or result move: the CONFIRMED matches
(a bare proposal stays off the board until the other player signs
it), sorted chronologically; a match leaves the board as soon as its
result is validated (it was played). The board renders in the
tournament's language. The reset's cleanup deletes the board, unpins
the bot's leftovers in the salon and clears the stored key — the
planning messages are test data, they go with the Nettoyer.

## The round recap (🏁 recaps) and the records salon (🎞️ records)

- **Records (v1, live)**: every SETTLED result posts its line in the
  records salon as it settles — a player's validation or an admin's
  forced score (`**R3-T1** — Aramatu 3-1 Falcostrix — validated by …`).
  The salon also carries the drafts/recs zips for the casters and is
  RW for the players, the casters and the admins.
- **Recap (the closure's summary)**: at each round's closure the bot
  posts an EMBED in its OWN read-only 🏁 recaps salon (visible to
  everyone, even outside the pong roles): one field per table, the
  winner bolded, the unsettled tables marked "no result". Discord
  renders no markdown table — the embed replaces the earlier raw
  pipe rows.
- **Auto-fetched games (v2, design pending)**: pulling the results
  from the provider's match history (private matches, incomplete
  data, duplicate maps) stays a separate discussion; the proposed
  fallback tags the table's two players in their salon and asks for
  the recs zip whenever the fetch cannot settle a table.

## The admin journal (📜 journal-admin)

Every state move posts a timestamped line: the tournament lifecycle
(setup, roster validation, start, registrations' reopening, round
opened/closed, archives sweep (the expired cleanup or the whole
purge), test cleanup, elo refresh, draw preview, civ draft preset) and EVERY table move — a result declared,
contested, validated or overridden, an appointment proposed,
confirmed or cancelled, a cast created, rescheduled, moved to a new
table or cancelled (2026-12-25: the table moves joined the lifecycle
posts — before, only the admin commands left a trace). The seats'
own moves join them (2026-12-27): a registration and a withdrawal
post their line from the register door — before, the seats moved in
silence. Each line carries the table (a seat move names its player
alone), the acting player and the UTC stamp (the appointment and
cast posts add their slot as a Discord timestamp); the posts render
in the tournament's language. A missing or unusable salon logs a
warning and degrades quietly — the action itself never fails on the
journal.

## Mid-tournament changes (2026-12-28)

- **A mid-run exit takes effect at the round's close**: a player who
  leaves a running tournament (their own confirmation on the register
  door, the admin's Player management door, or a Discord leave swept
  below) stops at the close of the CURRENT round — their seat plays
  the round it is in, the next draw opens without them.
- **The waitlist steps in**: a waiting candidate fills the freed
  seat. Within ±50 seed of the departed player they take the seat
  itself; otherwise they land at the table whose real players' seed
  average sits closest to theirs (the higher table wins a tie) and
  the seats between slide ONE place toward the freed seat (the
  displaced players read « décalé·e d'une place » on the projection,
  the replacement « entre en remplacement »).
- **An empty waitlist seats ONE forfeit ghost, the rest refit**:
  nobody waiting means the departed seats leave the chain — the REAL
  players re-pair into whole tables in their ladder order (two
  departures with nobody to step in remove a table, every player
  fits a table). An ODD count keeps exactly ONE ghost, at the
  chain's BOTTOM: the « Forfait : <name> » placeholder loses 0-3
  (the result pre-validates itself, the opponent collects the win)
  and re-drops to the bottom each round until a replacement steps
  in; a ghost the waitlist fills never survives the pairing.
- **Discord leaves sweep on the preview and the opening**: both
  doors first sweep the roster (the enrolled players AND the
  candidates) for members who left the server and depart their
  seats; the reply names each (« A quitté le Discord… : name (@id)»)
  and the admin journal carries the same line — the admin reads the
  pseudo and the Discord tag there, for their own blacklist book-
  keeping (the blacklist itself lives outside the bot's scope).
- **The journal covers the seats' moves**: a mid-run departure posts
  « Arrêt de siège à la clôture de la ronde : <player> », a swept
  Discord leave « A quitté le Discord (siège arrêté) : <player> »,
  and the admin's forced departure adds « Action admin : la gestion
  des joueurs / par <admin> » — the seats never move in silence.

## Mid-tournament enrollment (2026-12-28 evening)

- **The register door stays open while a tournament runs**: a
  consenting newcomer lands the **liste d'attente** (the waitlist) —
  the platform's registry freezes at the start and holds no mid-run
  entry door, so the waiting seat lives on the mod's own store and
  wears the declared **🔖 Pong Waitlist** role (the candidates board
  and the draw preview name the waiters, the door answers its own
  line, the journal traces the arrival).
- **Two waiters enter together, the next round**: with ≤ 100 seed
  between them they sit AGAINST each other at a NEW table placed at
  their seed average's bracket; with more than 100 between them each
  lands at the table whose real players' seed average sits closest to
  their own, and the seats between slide (the chain shifts, exactly
  like a step-in replacement). A lone waiter waits; a freed ghost
  seat is filled by the waitlist's HEAD before any pair is admitted.
- **A seated waiter joins the participants list (2026-12-31)**: the
  opening that seats an admitted pair bridges them onto the
  platform's 👥 participants post from the round they enter (the
  mid-run waitlist never rode the platform, so the players' list
  used to stay frozen until the next tournament — the admission
  itself now lands it). A WAITING waiter stays off the platform's
  lists by design: they wear the declared **🔖 Pong Waitlist** role,
  they read in the draw preview and in the ⚙️ **Gestion des
  joueurs** door (state `waitlist`), and the round's answer names
  the waiting count.
- **The return seats land where they left**: a player who withdraws
  and re-registers inside the SAME round returns at their EXACT seat
  (the pending departure cancels, the round's result counts); a
  player who re-registers after missing rounds re-enters
  approximately at the seed they held at their departure, not at the
  bottom of the ladder.
- **The preview shows the whole move**: the projection names the
  waiters and the late pair's planned table (or the two individual
  insertions and the shifts), so the organizer reads the next round
  before opening it; the opening admits the pairs for real, drops
  the 🔖 role and journals each admission.

## The channel access matrix (the declaration is the truth)

`conf/mod.yaml` declares every salon's access (`view` = who sees,
`post` = who writes, `everyone_view`/`everyone_post` = the @everyone
baseline); the platform provisions and re-applies it, so the
**Repair channels & roles** button (the pong admin menu's door,
/admin > Mods > Pong) is the one-stop heal for a drifted server. It also
CREATES any newly declared salon (recaps, caster-panel) and renames
the moved ones — a deployed declaration never applies to the live
server until that button runs.

| Salon | Access |
| --- | --- |
| 🚪 accueil | RO for everyone, RW admins (the scope's front door — renamed from 🛡️ général) |
| 🏆 tournois / 🧡 candidats / 👥 participants | RO for everyone, RW admins |
| 🔒 admin | hidden from @everyone (a Discord Administrator bypasses the deny) |
| 📣 annonces-pong | RO for everyone, RW admins |
| 🤖 bot-commands | RO for everyone (the front door before any role lands), RW admins |
| 📅 planification | RO for everyone, RW admins |
| 🎞️ records | RW for players + casters + admins (hidden from the others) |
| 🏁 recaps | RO for everyone, RW admins |
| 🎙️ casting | RO for players, RW casters + admins |
| ⚙️ paramètres / 📜 journal-admin / 🎙️ caster-panel | the private ⚙️ PONG-STAFF group (admins; the caster-panel grants the casters at channel level) |
| R{round}-T{n} salons + archives | RW for the table's two players + the caster and admin roles; invisible to the other players |

## The caster panel (🎙️ caster-panel)

The casters' own surface (the declared access keeps the salon to the
casters and the admins; the handlers re-check the role anyway):

- **Schedule a cast** — pick the round, then the table (the
  2026-12-24 evening follow-up: Discord caps a select at
  twenty-five options, the intermediate picks keep every table of a
  WIDE tournament reachable). The round door lists every round of
  the live tournament that carries a castable table — the CURRENT
  round first, the PREVIOUS rounds behind it (a previous round is
  always complete by construction, its matches stay castable — the
  retro-cast) — each option carries its castable count (more than
  twenty-five rounds would overflow the round door: the latest
  twenty-five read, the honest cap). The table door then lists that
  round's SCHEDULED tables (a cast rides a table whose appointment
  carries BOTH players' signatures — a bare proposal never boards)
  and a SETTLED match boards too (a played match may be casted
  after the fact); a round wider than twenty-five tables opens the
  range pick — "tables 1-25", then "26-50" — and the picked range
  reads its own page. A modal then asks when (pre-filled with the
  match's
  own appointment — a Discord timestamp or `YYYY-MM-DD HH:MM` in
  the declared timezone), where (the stream URL) and the length in
  hours (1-12, default 2): the bot creates the linked Discord
  scheduled event (named after the table AND the caster) and
  records the cast. SEVERAL casters may cover the SAME match — each
  record is the caster's own (its own event, its own stream link);
  a caster's repeat on the same match refuses. A caster holds at
  most TWO live casts. A cast on an ARCHIVED salon grants the
  caster the archive's read (read-only, like the players) so they
  follow the table they cover. The cast's date stays within the
  round's window too (2026-12-27 morning): the same round deadline
  plus fifteen days refuses the event before Discord ever hears
  about it.
- **My casts** — pick one of YOUR live casts (2026-12-25 evening:
  the door hands the clicker their OWN records only — a guild
  administrator rides the same rule through the door, never the
  whole board; the native Discord event rights stay theirs): the
  reschedule (a new start/length edits the event — the modal
  re-checks the submitter is the record's own caster; the horizon
  refuses a date past the round's deadline plus fifteen days
  BEFORE the Discord event moves — 2026-12-27 morning), the match
  change (any castable table — the same rule AND the same
  intermediate picks as the create door, archived ones included —
  edits the event's title and description), or the cancel
  (confirmed: the event deletes, the slot frees).

The EVENT retires its cast, not the match (2026-12-24 evening): a
match may be played and casted after the fact, so the validation,
the admin's forced score and the round's close never touch the
records — each cast lives until its event's end passes (the sweep
rides every panel read), then leaves the live board (the completed
Discord event stays as history). The archived salon keeps its
active casters in read access, so a retro-cast on a closed round
still reads its table. The pinned board lists the guild's live
casts and refreshes at every lifecycle move and every cast action.
The panel renders in the tournament's language.

## The register door (🚪 accueil)

The home menu's **S'inscrire** keeps the two stores ONE truth
(2026-12-21): the engine's roster seat AND the platform's season
application land together, so the 🧝 candidats pin always shows the
tournament's real candidates.

- A player the tournament already knows reads their seat on the spot,
  and a known **candidate**'s click relands BOTH stores (2026-12-21):
  the engine seat AND the pending application on the candidats pin,
  so a re-enrolled candidate never ghosts on the platform side. A
  **candidate** also gets their own exit (2026-12-21): **Se
  désinscrire** departs the engine's seat and withdraws the
  platform's application in one click (the candidats pin drops the
  name, the roles follow), and the seat re-opens in place on their
  next registration — no "already registered" ghost, and the
  re-opened seat KEEPS the player's profile (the bound RELIC id and
  the seeded elo survive the withdraw round-trip, 2026-12-21).
  A **participant** keeps the arbitration line: once the tournament
  runs, a departure settles with the organizer, never alone.
- A consenting newcomer lands BOTH stores at once: the engine's
  candidate seat and the pending application on the candidats pin
  (the organizer's validation accepts it with the enrollment). The
  seat carries the player's bound platform profile (the RELIC
  binding resolved through the platform's registrations,
  2026-12-21), so the level seeds from the first click. The seat
  REQUIRES it (2026-12-21, evening): a player with NO aoe2 profile
  bound on the platform (/home → Profil → Ajouter un compte) is
  refused BEFORE the consent question — no account, no seat (the
  level source; the refresh counts an unbound player unknown
  forever). The refusal is honest: it points at the profile flow.
  An unreachable registration seam never blocks the door
  (best-effort, the seat lands bare).
- A player who deletes their aoe2 account AFTER the door keeps
  their seat (2026-12-22, the monkey-test report): the validation's
  reply names those seats — "Sièges dont le compte lié a été
  supprimé" — because the adoption bridge re-binds the departed
  relic id right there. Ask the player to withdraw through their own
  register door when the resurrection is not wanted.
- The validation step bridges the tournament's OWN roster — the
  imported test players and the door's newcomers alike — so a prod
  tournament never writes the test roster onto the platform's pins.

## The helper (🤖 bot-commands)

A pinned message refreshed at every lifecycle move, in airy sections:
the running tournament and round (the deadline as a Discord
timestamp), the five-step flow (link your AoE2 profile — the
registration requires it, register, the tables, the result, the
schedule), the key channels (annonces, planification, records,
casting) and the links (handbook + this guide).

## The declared settings (conf/mod.yaml)

| Key | Meaning |
| --- | --- |
| `locale` | The tournament's publication language: every rendered message (intros, announcement, boards, panels, helper) follows it, and the tournament itself is created with it — never the admin's client language |
| `bo_format` | The BO every table plays (BO5) |
| `round_window` | `wed_tue`: the round closes Tuesday 23:59 in the declared timezone |
| `timezone` | The deadline anchor (the display stays a Discord timestamp) |
| `salon_retention_days` | Days an archived salon waits before the sweep |
| `handbook_url` | The tournament handbook's DECLARED default (the tables' intro links it; empty hides the line). The **Configure the tournament** wizard's handbook field pins the guild's override — the effective link every surface reads |
| `admin_doc_url` | This guide (the helper links it) |
| `draft_map_preset` | The map pool preset |
| `civ_draft_base_preset` + `civ_draft_pool_additions` | The civ drafts' base and pool |
| `move_policy` | The default movement (`classic`) |

Every player-facing string renders from the mod's i18n catalog
(`conf/locales/en.yaml`, `fr.yaml`) in the **tournament's** language —
the round document carries the locale, nothing is hard-coded.

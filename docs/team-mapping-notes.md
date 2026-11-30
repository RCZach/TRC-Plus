# Team, rotation, and coaching discovery

Build: `6AD2E48C:36532000`. The initial discovery below used read-only access.
The subsequent coaching implementation is described under
[Coaching write support](#coaching-write-support).

## Russell Cup Game Plan crosswalk

Scope is the Russell Cup **Game Plan** editor and its submitted instructions.
Russell Cup staff use **NBA 2K27 Roster Creator** for this workflow. The
Philadelphia 76ers screenshots confirm the Rotations, Coaching and Emphasis
menus as the game destinations in scope.
The website's `effective_gameplan` comes from the submitted strategy and
lineup fields in `TeamLogs`. The selected slot can contain newer draft
edits. `TeamLogUpdate` holds the staff notes, author, timestamp, and completion
status. The existing roster download omits these records and explicitly
excludes Touches.

| Game Plan control | 2K27 destination and status |
| --- | --- |
| PG, SG, SF, PF, C starter selectors | Team starter assignments. The installed build's offline code identifies the five-position lookup separately from roster order. Trace still needs to verify the Roster Creator swap path and its effects before writing starter assignments. |
| Touches, one value for each selected starter | Player **Tendencies → Touches**. The site accepts whole numbers from 50 to 90. The submitted value belongs to the selected player. |
| Initiator, one flag for each selected starter | Player **Vitals → Play Initiator**, unchecked = No (0), checked = Yes (1). |
| Play Types, four ordered choices for each selected starter | Player **Vitals → Play Type 1–4**. See the choice crosswalk below. The four fields are writable on the supported build. Verify priority order in the target menu with four distinct choices. |
| Run Plays Frequency, Zone Usage, Help Defense | Roster Creator **Coaching → Run Plays Frequency, Zone Usage Frequency, Help Defense**. These assigned coach defaults agree with the prior Trace readout for the same coach. The website allows Run Plays 0–25 and the other two values 0–100. |
| Playbook | Roster Creator **Coaching → Playbook** shows the selected playbook. Named team and staff PlaybookID properties and a verified team setter exist on Trace's mapped build. The menu's owning record is unverified. See the separate installed-build choice crosswalk below. |
| Offensive Focus, Offensive Tempo, Offensive Rebounding | Candidate assigned-coach properties `POEOffense`, `POEOffense2`, `POEOffense3`. Trace can read their raw IDs and native labels as diagnostics. Menu row correspondence and franchise fields still need evidence. |
| Defensive Focus, Defensive Aggression, Defensive Rebounding | Candidate assigned-coach properties `POEDefense`, `POEDefense2`, `POEDefense3`. Same read-only diagnostics and verification requirements. |
| Available Roster | Website reference list with name, position and rating. It supplies the roster for the starter selectors. The page has no editable minutes, bench order or advanced rotation timeline. |
| Saved Gameplans, name, copy, clear, undo clear, Save draft, Review & activate | Website slot and workflow data. Only the submitted instructions have game destinations. The saved plan name and active slot can label a Trace preview. |
| Log Updates | Staff notes and application status. Preserve these as context for the review. A local Trace write journal and the website's staff completion status are separate records. |

### Player Play Type choices

Trace's choices and IDs come from the verified `PLAYERDATA_PLAYTYPE` table.
The website uses the same list in all four priority slots. Its list does not
offer the native None (0) option.

| Russell Cup choice | Trace choice | ID |
| --- | --- | ---: |
| Isolation | Isolation | 1 |
| Isolation Point | Isolation Point | 2 |
| Isolation Wing | Iso Wing | 3 |
| P&R Ball Handler | Pnr Ballhandler | 4 |
| P&R Point | P&R Point | 5 |
| P&R Wing | Pnr Wing | 6 |
| P&R Roll Man | Pnr Screener | 7 |
| Post Up Low | Low Post | 8 |
| Post Up High | High Post | 9 |
| Guard Post Up | Guard Post | 10 |
| Cutter | Cutter | 11 |
| Handoff Receiver | Handoff | 12 |
| Handoff Passer | Handoff Ballhandler | 13 |
| Mid Range | Mid Range | 14 |
| 3PT | 3PT | 15 |

The Assign Plays screenshots show both exact website labels in Priority 1.
The user then reported the full Roster Creator selector order, from None
through 3 PT. All 14 choices outside the handoff pair align with the known
native IDs on both inspected builds, including Cutter (11) and Mid Range
(14) on either side. The two handoff IDs in the crosswalk follow from
that ordering. This is menu-order evidence. Confirmation against stored
values and the order of all four priority fields still requires a roster
readout with distinct choices in all four slots.

### Coaching emphasis choices

The IDs below are verified native enum values. Website labels paired with
different native labels are candidate translations. The candidate properties
in the table above still need row-level validation before writing any choice.

| Russell Cup menu | Website choices and corresponding native IDs |
| --- | --- |
| Offensive Focus | No Preference (0), Get To The Basket (1), Get Shooters Open (2), Feed The Post (3), Pick & Roll Offense (4), Neutral Offensive Focus (5), Play Through Star (6, Run Offense Through Scorer) |
| Offensive Tempo | No Preference (0), Patient Offense (7), Average Tempo (8, Neutral Offense Tempo), Shoot At Will (9) |
| Offensive Rebounding | No Preference (0), Crash Offensive Glass (10, Crash Offensive Boards), Some Crash, Others Run Back (11, Neutral Offense Rebound), Limit Transition (12) |
| Defensive Focus | No Preference (0), Protect The Paint (13, Protect Paint), Neutral Defensive Focus (14), Limit Perimeter Shots (15) |
| Defensive Aggression | No Preference (0), Conservative Defense (16, Play Conservative), Neutral Defensive Aggression (17, Neutral Defense Tempo), Play Physical Defense (18, Play Physical) |
| Defensive Rebounding | No Preference (0), Crash Defensive Glass (19, Crash Defensive Boards), Some Crash, Others Run (20, Neutral Defense Rebound), Run In Transition (21) |

### Playbook choices on the installed build

The installed executable has fingerprint `6AFF76E7:42B86000`. This differs
from Trace's mapped build `6AD2E48C:36532000`. The installed file's
`PLAYBOOK_ID` enum has 369 names with matching CRCs and numeric values in
its enum table. The following are candidate website-to-enum correspondences
for **that installed build only**. Their native IDs were verified in the
file. The Edit Plays recording confirms the visible names. Selection
behavior and the destination record still need verification. The website
has 82 entries and 81 unique labels because `03 Lakers` appears twice.

| Russell Cup choices | Installed-build native IDs in the same order |
| --- | --- |
| 76ers, Bucks, Bulls, Cavaliers, Celtics, Clippers, Grizzlies, Hawks, Heat, Hornets | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| Jazz, Kings, Knicks, Lakers, Magic, Mavericks, Nets, Nuggets, Pacers, Pelicans | 10, 11, 12, 13, 14, 15, 16, 17, 18, 19 |
| Pistons, Raptors, Rockets, Spurs, Suns, Thunder, Timberwolves, Trailblazers, Warriors, Wizards, Standard | 20, 21, 22, 23, 24, 25, 26, 27, 28, 38, 39 |
| 65 Celtics, 65 Lakers, 71 Bucks, 71 Lakers, 71 Hawks, 72 Lakers | 65, 66, 67, 68, 69, 70 |
| 85 76ers, 85 Bucks, 86 Bulls, 86 Hawks, 89 Bulls, 90 Cavaliers | 147, 148, 149, 151, 154, 155 |
| 91 Hawks, 91 Bulls, 91 Warriors, 91 Trailblazers, 93 Bulls, 93 Hornets | 156, 159, 164, 178, 184, 185 |
| 94 Rockets, 94 Nuggets, 95 Knicks (might get banned), 95 Magic, 96 Bulls, 96 Sonics | 186, 187, 188, 189, 190, 191 |
| 98 Bulls, 98 Jazz, 98 Lakers, 00 Raptors, 01 76ers | 192, 193, 194, 198, 199 |
| 03 Mavericks, 03 Lakers, 03 Sonics, 03 Wizards, 04 Timberwolves | 229, 230 (historical entry; confirmed live 2026-11-29), 231, 232, 235. The earlier '03 Lakers in the menu is the `TEAM1_PLAYBOOK` slot (57), not this entry. |
| 06 Lakers, 06 Heat, 07 Cavaliers, 07 Lakers, 08 Celtics, 08 Lakers, 10 Lakers, 13 Heat | 239, 241, 242, 243, 246, 248, 262, 283 |
| 82 Georgetown, 82 North Carolina, 84 Team USA, 84 NBA Stars | 314, 315, 316, 317 |
| Freelance Practice, Midnight | 330 (`FRE_16_PLAYBOOK`), 331 (`MID_16_PLAYBOOK`). Both labels appear in that order after ProAm. |
| 88 Hawks, 88 Lakers | 318 (`EAS_88_PLAYBOOK`), 319 (`WES_88_PLAYBOOK`) are supported by menu order. The labels appear in that order immediately after 84 NBA Stars at 1:47.5 and 1:48.0. |

The installed build also has `TEAM1_PLAYBOOK` (57) and `TEAM2_PLAYBOOK`
(58). These are candidates for the site's stored legacy values
`Team Playbook 1` and `Team Playbook 2`. The New Orleans entry is named
`NOH_PLAYBOOK` (19). Both New Orleans naming and legacy values need menu
confirmation.

### Recorded Edit Plays menu order

The 2026-11-28 Roster Creator recording cycles through the full list and
returns to 76ers at 2:05.4. All 81 distinct Russell Cup labels match an
entry after normalizing apostrophes, spacing, and the site's note on
95 Knicks. The game also displays two **'03 Lakers Playbook** entries.
The first is between TOR Tempo and Team 2 at 0:46.5. The second is between
'03 Mavericks and '03 Sonics at 1:36.1. A name match alone is ambiguous here.

The following inventory preserves the video order. The repeated suffix
“Playbook” is omitted for readability. The Team entries are listed with the
case and numbers shown in the game. In particular, the screen reads
**Team P29**, while the corresponding native enum name contains N29.

| Video position | Visible choices in order |
| --- | --- |
| 0:00 | 76ers, Bucks, Bulls, Cavaliers, Celtics, Clippers, Grizzlies, Hawks, Heat, Hornets, Jazz, Kings, Knicks, Lakers, Magic, Mavericks, Nets, Nuggets, Pacers, Pelicans, Pistons, Raptors, Rockets, Spurs, Suns, Thunder, Timberwolves, Trail Blazers, Warriors |
| 0:31.6 | GLMIA, GLPhi, GLHou, GLInd, GLDal, GLLal, GLPor, GLNY, GLMex, Wizards, Standard |
| 0:38.2 | ATL Dream, NY Liberty, IND Fever, PHX Mercury, WAS Mystics, CON Sun, LA Sparks, SEA Storm, MIN Lynx, CHI Sky, DAL Wings, LV Aces, GS Valkyries, PDX Fire, TOR Tempo |
| 0:46.2 | '03 Lakers, Team 2, Team 3, Team 4, Team 5, Team 6, User Playbook1, User Playbook2 |
| 0:50.2 | '65 Celtics, '65 Lakers, '71 Bucks, '71 Lakers, '71 Hawks, '72 Lakers, '72 Knicks, '77 76ers |
| 0:54.2 | Team A, Team F, Team K, Team Q, Team X, Team A2, Team D4, Team H7, Team M9, Team R3, Team T8, Team V5, Team Z2, Team B11, Team E14, Team G18, Team J21, Team L25, Team P29, Team P31, Team S37, Team U42, Team W48, Team Y53, Team C61, Team C66, Team I70, Team O74, Team F79, Team K83, Team Q88, Team X92, Team D96, Team H101, Team M105, Team R109, Team T113, Team V117, Team Z121, Team B125, Team E129, Team G133, Team J137, Team L141, Team N145, Team P149, Team S153, Team U157, Team W161, Team Y165 |
| 1:19.5 | '85 76ers, '85 Bucks, '86 Bulls, '86 Celtics, '86 Hawks, '87 Lakers, '89 Pistons, '89 Bulls, '90 Cavaliers, '91 Hawks, '91 Bulls, '91 Warriors, '91 Lakers, '91 Trail Blazers, '93 Bulls, '93 Hornets, '94 Rockets, '94 Nuggets, '95 Knicks, '95 Magic, '96 Bulls, '96 Sonics, '98 Bulls, '98 Jazz, '98 Lakers, '98 Spurs, '99 Knicks, '00 Blazers, '00 Raptors, '01 76ers, '01 Lakers, '01 Kings, '03 Mavericks, '03 Lakers, '03 Sonics, '03 Wizards, '04 Pistons, '04 Timberwolves, '05 Suns, '06 Mavericks, '06 Lakers, '06 Heat, '07 Cavaliers, '07 Lakers, '07 Trail Blazers, '08 Celtics, '08 Rockets, '08 Lakers, '08 Spurs, '10 Celtics, '10 Lakers, '10 Trail Blazers, '13 Heat |
| 1:45.6 | '82 Georgetown, '82 North Carolina, '84 Team USA, '84 NBA Stars, '88 Hawks, '88 Lakers, ProAm, Freelance Practice, Midnight, All Star, SL |
| 1:50.9 | Australia FB, United States FB, Germany FB, France FB, Greece FB, Spain FB, Canada FB, Philippines FB, Brazil FB, Puerto Rico FB, South Sudan FB, Slovenia FB |
| 1:56.9 | Custom Playbook 1 through Custom Playbook 20, then back to 76ers |

This recording establishes the visible Edit Plays catalog. Confirm that
the Coaching playbook selector exposes the same target before wiring
automatic writes. Website values shared by two visible entries require a
stable identifier or an explicit choice during review.

**Coaching → Playbook check (2026-11-29, build `6AFF76E7:42B86000`).** The
user confirmed that **'03 Lakers** also appears twice in the Roster Creator
**Coaching → Playbook** selector, matching Edit Plays. The duplicate is not
specific to Edit Plays, so Trace cannot resolve the website's `03 Lakers`
value by name alone.

**Resolved by live read-only comparison (2026-11-29, same build).** The user
changed one team's Coaching → Playbook in Roster Creator. The second-listed
Philadelphia 76ers team has head coach Nick Nurse. Trace's reader then
compared every team's head-coach staff record (team `+0xF70` role 0 slot,
staff `+0x122`, low 9 bits) against a baseline taken just before. Only that
coach changed each time:

| Selection | Stored PlaybookID |
| --- | --- |
| Baseline | 229 ('03 Mavericks) |
| Second **'03 Lakers** (between '03 Mavericks and '03 Sonics) | **230** |
| First **'03 Lakers** (between TOR Tempo and Team 2) | **57** (`TEAM1_PLAYBOOK`) |

The first entry is the first custom team-playbook slot, which this roster
displays as '03 Lakers Playbook. The website's `03 Lakers` belongs with the
historical entry, **230**. Value 57 is the stored value for the site's legacy
`Team Playbook 1`, and it is shown under the slot's current name. In the
baseline, all 30 current-team coaches of the first NBA team block held IDs
0–28 and 38 in enum order, and the decade All-Star coaches held 64. This
confirms the head coach's staff record as the menu's owning record on this
build. Staff and team-section reads are still gated to `6AD2E48C`, and
playbook writes remain disabled.

For the unresolved destinations, pair the Roster Creator menus with an
existing export or offline before/after captures. Use a single starter
swap, distinct changes in the six emphasis rows, and a playbook switch
between two known choices. A playbook switch can identify the destination
field but does not establish the IDs of other playbooks. No evidence from an
assigned coach's Roster Creator record establishes the franchise override.

## Concrete leads

- The installed executable contains 67 TEAMDATA and 190 STAFFDATA named setters, plus a franchise advanced-rotation entry setter and a separate user-setting PlayerMinutes setter. All 259 have retained code references in this audit.
- Complete TEAMDATA::SetLineupPlayerByIndex, TEAMDATA::SetStaff_Internal, STAFFDATA::SetCoachAttribute, and TEAMDATA::SetPlaybookID routines matched the running exact build byte for byte.
- The normal lineup setter writes player references, with one branch supporting 20 entries at the start of TEAMDATA. This agrees with the independently validated team-membership reader.
- Staff assignment uses a role-indexed array of references and additional update logic. Roles must be resolved before assigning names to slots or exposing staff edits.
- STAFFDATA::SetCoachAttribute checks values against 101 and dispatches through 24 attribute indices. Coach-data reflection lists include HelpDefense, RunPlayTendency, ZoneUsage, Tempo, BenchDepth, and other coaching/emphasis properties. Their exact enum-to-offset mapping remains to be traced.
- A separate franchise game-plan definition contains HelpDefense, RunPlayTendency, ZoneUsage, BenchDepth, BenchUtilization, offensive/defensive settings and AdvancedRotation. A roster default and an active game-plan override must not be treated as interchangeable.

## Rotation minutes

The existing raw PLAYERDATA Playing Time field has a matching named setter, whose complete code also matched the running build. Its packed layout is seven bits beginning at player-record +0x12C bit 15. The code accepts a seven-bit numeric argument; that fact alone does not establish the editor's allowed minutes range.

Across all 77 validated teams in the current loaded roster, the per-player raw values summed to exactly 240. This is strong independent evidence that these are rotation-minute allocations, rather than box-score minutes played. No per-player personal data or heap addresses are included here. An exact in-game rotation readout or the rotation-editor getter path would complete the UI interpretation check before exposing it as editable Minutes.

The GLOBALDATA_PERSISTENT_PER_USER::SetPlayerMinutes name was investigated and rejected as an allocation mapping: its input check permits only two values, so the name alone is not evidence of a player's assigned minute count.

## Next work

### Roster Creator cross-check

The custom eight-player Philadelphia 76ers entry (`game-team-38` in the
observed Trace session) and the NBA 2K27 Roster Creator both showed Nick Nurse
with Help Defense 74, Run Plays Frequency 62, and Zone Usage Frequency 8.
Three other entries shared the same team display name. Use the roster and
coach to disambiguate captures. The session's team ID is a reference for this
comparison only.

The supplied Rotations screenshot shows PG, SG, SF, PF and C in the first
five rows and numbered bench slots 6 through 8. All eight rows show 30
minutes. The menu exposes Swap Players. This identifies the intended
starter operations and provides a baseline for an offline swap comparison.
The Coaching screenshot shows **76ers Playbook** on its Playbook row.
The Emphasis screenshot confirms all six website row names and shows, in
order, Neutral Offensive Focus, Shoot At Will, Some Crash, Others Get
Back, Limit Perimeter Shots, Play Physical Defense, and Run In Transition.
The rebounding label "Some Crash, Others Get Back" matches the site's
"Some Crash, Others Run Back" wording. These screenshots establish the
visible menu choices. The stored fields still require matching data.

The controlled starter swap produced two separate local 2K27 roster saves.
Both use the `EBNH` file header. The second file is eight bytes longer, and
about 98% of the eight-byte blocks in the first file match after shifting the
comparison by one block. The player and team names do not appear as plain
text. The remaining changes do not identify which game fields were updated
because the save payload has no verified decoder in Trace. The raw saves
stay outside the repository.

Offline analysis of executable build `6AFF76E7:42B86000` identifies a
five-position starter lookup separate from the roster membership list.
`TEAMDATA::GetStarterByIndex` and `TEAMDATA::GetStarterByPosition` both
read the same five player references, and the `PLAYERDATA_POSITION` enum
maps indices 0–4 to PG, SG, SF, PF and C. The native starting lineup
builder calls `SetLineupPlayerByIndex` for the five-slot lineup and also
updates the separate starter lookup. The two local saves do not establish
which other records Roster Creator updates when swapping. This evidence
applies to the installed build and does not authorize a roster write.

The installed game's manifest locates `loc/english.iff` in archive `0A`.
Offline decoding with the game's shipped Oodle library recovered the
`TEXT.VCLOCALIZEDATA` member. It contains the UTF-16 labels
`1976-77 Philadelphia 76ers` and `2000-01 Philadelphia 76ers`.
The Roster Creator screenshot uses the shorter `'76-'77 Philadelphia 76ers`
form, which did not occur literally in this localization member. The link
from a roster team record to a localization entry remains unverified.
Team type fields alone do not identify the season. Keep the one-team label
disabled until there is a general team identity mapping.

The executable's named team fields include `OriginalId`, `OriginalType`,
`ClassicTeamEndYear`, `HistoricSeasons`, and `SpecialTeamDataIndex`.
The roster schema also names a `SPECIALTEAMDATA` collection and cross-links.
These names support testing a team identity based on franchise, category,
and season, or a lookup through the special-team collection. They do not
establish field values, uniqueness, or the label lookup used by the menu.

Offline review of the installed executable with PE timestamp `0x6AD2E48C`
found the `SetSpecialTeamDataIndex` assertion on a deserialization path.
The preceding code reads a signed 32-bit input, clamps it to -128 through
127, and stores one byte at `+0x135C` relative to that routine's destination.
The same destination receives the nickname, city, and abbreviation at the
three offsets independently observed from the player-linked membership object.
Trace checks the full deserializer's fingerprint on the supported build and
exports the signed byte as `metadata.special_team_data_index` after validating
team membership and rereading the byte for consistency. Its stability and
uniqueness were checked on two live exports containing 136 and 154 teams.
All 290 entries returned `-1`, including all 136 name-and-membership matches
and every Philadelphia variant. The value is consistent but cannot distinguish
teams in either roster. It is diagnostic metadata only. The next candidates
are `OriginalId`, `OriginalType`, and `ClassicTeamEndYear`.

The user checked the main 2K roster and excluded these localization labels:
1966-67 76ers, 2002-08 Pistons, 2003-04 Jazz, 2005-06 Wizards,
2006-07 SuperSonics, 2010-11 Magic, 2012-13 Lakers, and 2019-20 Lakers.
The separate 2003-04 Pistons, 2006-07 Wizards, and 1995-96 SuperSonics
remain candidates. This check does not establish Trace record IDs.

| Roster Creator area | Evidence and remaining verification |
| --- | --- |
| Coaching | Lineup Performance Factor was 75 in both 2K and Trace, supporting the display label for the existing Lineup Form Factor field. Existing staff property evidence names BenchDepth, BenchUtilization, PreferencePlayerAge, and PreferenceSystemProficiency. Compare those candidates with the 2K values 10, 49, 60, and 45 before enabling edits. |
| Emphasis | The staff property inventory contains POEOffense/2/3 and POEDefense/2/3. Their relationship to the six menu rows and their choice values are unverified. The baseline screen showed Neutral Offensive Focus, Shoot At Will, Some Crash, Others Get Back, Limit Perimeter Shots, Play Physical Defense, and Run In Transition. |
| Assign Plays | Trace's four player Vitals Play Type slots have independent exact-build evidence. Mofe Michaels showed None in all four Roster Creator priorities. A player with distinct non-empty priorities is needed to verify the field correspondence and slot order. Play Initiator and Touches already have player mappings. |
| Edit Plays | The 76ers Playbook selection and its 75 entries were visible in 2K. The existing playbook selector evidence leaves editing the contents and validating the relationship between the two screens open. |
| Staff | Compare Nick Nurse's Offensive Coaching 87, Defensive Coaching 85, Business 50, Charisma 70, and Analytics 70 with Trace's editable ratings. Sports Medicine 73 needs a separate check against the current Coach Training label. The contract editor displayed Years Left 3 and Salary $9M while the Staff card displayed 3 years/$27M. YearsLeft and Wage are named property candidates. Team Style showed High IQ, Two-Way, Skills, and three Balanced preferences; remaining rows and choice mappings are open. |
| Rotations | The user confirmed all eight players show 30 minutes in both Trace and the main 2K Rotations list. Michaels showed 28 in the separate timeline. The timeline, lineup order, and minute writes still require their own validation. |

The user confirmed the Coaching baseline values in 2K and reported that the
remaining sliders were not visible in Trace. Trace renders the fields supplied
by the loaded record's field order. In the current source, Lineup Form Factor
can appear there when the expanded coaching readout is available. The other
four candidate sliders and the six categorical Emphasis settings have no
supported Trace controls. Staff is satisfactory for the current workflow.
Sports Medicine was observed in 2K at Staff > Head Coach > Edit Staff >
Attributes. No Trace equivalent has been confirmed.

For Assign Plays, compare 2K priorities and Trace Vitals for a player with
distinct populated slots. Prioritize Coaching and Emphasis for further mapping.

1. Resolve the 24 coaching attribute indices and active team-to-staff linkage, then read the matching coach values.
2. Distinguish roster coaching defaults from franchise game-plan overrides.
3. TRACE the rotation-editor read path and advanced-rotation identity/timeline representation.
4. Add readouts first, then reviewed team/linked-object transactions only after identity, range, dependency, journaling, rollback and Undo behavior are supported.


## Original identity cross-roster validation — November 22, 2026

Two fresh exports through Trace's existing read-only load endpoint contained
154 teams / 5,111 players and 136 teams / 5,115 players. Both identity fields
were verified present on all 154 entries before switching the game roster.
The exports match the earlier original and different-roster captures by team
name and complete player-name membership (a sorted multiset, retaining repeated
names). All 136 shared team signatures are unique in both captures.

| Check | First roster | Second roster | Across 136 matched teams |
| --- | --- | --- | --- |
| `original_team_type` | 154 present, 9 distinct | 136 present, 8 distinct | 136 unchanged |
| `original_team_id_candidate` | 154 present, 154 distinct | 136 present, 136 distinct | 136 unchanged |
| `(type, ID candidate)` | 154 distinct, no collisions | 136 distinct, no collisions | 136 unchanged |
| Trace discovery ID | — | — | All 136 changed |

Type alone collides and cannot identify a season. The pair is supported as a
lookup key for the observed exact build, although the ID remains named a
candidate: this comparison does not establish a general native getter or
guarantee uniqueness in all possible custom rosters.

| Philadelphia entry | Type | ID candidate | First Trace ID | Second Trace ID |
| --- | --- | --- | --- | --- |
| Custom/current | 0 | 0 | `game-team-38` | Absent |
| All-Time | 27 | 770 | `game-team-1` | `game-team-0` |
| 1976-77 | 1 | 594 | `game-team-90` | `game-team-72` |
| 2000-01 | 1 | 595 | `game-team-117` | `game-team-99` |

The custom/current entry is distinct within the first roster but absent from
the second, so its cross-roster stability was not tested. Both Classic entries
and the All-Time entry retained their keys. `special_team_data_index` remained
`-1` throughout. `ClassicTeamEndYear` remains unmapped and is not inferred from
the ID value.

`team_identity.py` now joins the previously established 66 Classic and 30
All-Time reference matches to these keys. Sixty Classic labels came from the
prior video/player matching, six from the previously accepted historical
membership matches; the All-Time matches likewise reuse the prior review.
No new video review was needed. Automatic display labels require this exact
build, diagnostic metadata from a validated game read, a cataloged pair, the
observed base name, and a unique pair within the loaded roster. Unknown keys,
renamed teams and duplicate keys retain their original names. The raw `name`,
`team_id`, coaching snapshots and write paths are unchanged. Display labels
are separate metadata used by team lists, search, headings and team selectors.
Source changes require restarting Trace and loading the game roster again.

The two fresh exports and detailed comparison are retained under the ignored
local `data/team-identity-2026-11-22/` folder. No personal roster or process
addresses are added to the catalog. Both loads reported writes disabled.

Verification: 41 focused identity, team-reader and UI tests passed, along with
JavaScript syntax validation. Applying the catalog offline produced 96 unique
labels in each captured roster. A further live read through an isolated
loopback server running the updated source returned 136 teams, all 96 expected
labels, the three distinct historical/All-Time Philadelphia labels, and
`writes_enabled: false`; the temporary server was then closed.
The 47 coaching-transaction, roster and packaging-path checks also passed;
the HTTP session test required loopback access and a workspace-local temp
folder because the default sandbox and Windows temp-folder permissions
blocked its initial runs.

### Roster coaching follow-up

The four remaining slider candidates have named byte descriptors on
this build. Trace now exports their raw values under
`metadata.coach_property_diagnostics` when the descriptors and coach record
validate. The fields are separate from the coaching controls and write map.

| Native property | Staff offset | Prior Philadelphia menu value to compare |
| --- | --- | --- |
| `BenchDepth` | `0x158` | 10 |
| `BenchUtilization` | `0x150` | 49 |
| `PreferencePlayerAge` | `0x152` | 60 |
| `PreferenceSystemProficiency` | `0x183` | 45 |

Confirm the four values against Roster Creator for the same assigned coach.
Use a second team with different slider values to help distinguish the fields. The six
`POEOffense` and `POEDefense` properties share a packed word, but the menu row
order and choice IDs still need separate evidence. `Wage` and `YearsLeft`
also have named descriptors. Their display units and interpretation still
need verification.

## Initial Teams implementation

Teams now presents exactly Rotation, Coaching Emphasis, and Staff. Details and
Metadata remain preserved in JSON rather than appearing as these tabs. Edit
Plays / Assign Plays are deliberately outside this implementation.

`team_sections.py` adds derived read-only sections during game roster loading:

- Rotation follows the validated team member order and reads Playing Time from
  each player, preserving zero minutes. Totals are calculated from actual data;
  240 is an observed roster result, not a hardcoded replacement.
- Coaching Emphasis reads the assigned Coach role's Help Defense, Run Plays
  Frequency, Zone Usage Frequency, and Tempo. It is explicitly labeled Coach
  defaults. Franchise/game-plan overrides are not resolved by this view.
- Staff shows assigned role/name pairs. The 32 role IDs come from the explicit
  native STAFFDATA_JOB enum table. The TEAMDATA staff setter confirms the
  role-indexed reference array; the referenced staff record must agree with
  its slot through the verified five-bit Job field.

Reflection descriptors independently identify FirstName, LastName, Job and the
four coaching fields by name CRC, offset and width. The coaching descriptors'
uint8_t type tags resolve to canonical u8 during startup; both aliases have
explicit CRCs and the offsets/width/remaining descriptor header must match.
The coach setter also writes the corresponding one-byte fields and checks the
0-100 domain. Full native routines, role table and descriptor headers are
checked against the running exact build before readouts are offered.

Team membership, source-player names/team links, staff-slot arrays, staff
names/job/data and minute values are checked for movement during the read.
Unknown values are omitted and displayed as unavailable rather than zero.
Only portable names, role IDs, player IDs and numeric readouts reach JSON;
heap pointers remain internal. No write allowlist or transaction path is
extended. These controls have no edit handlers. Search works within each tab.


Live verification of the completed tabs loaded 3,741 players and 77 teams.
All 77 teams supplied Rotation, Coaching Emphasis, and Staff readouts, including
605 validated assigned staff records. Each team's observed minutes totaled
240. An unchanged game preview planned zero writes, with writes disabled.
The regression run reported 295 passed and the same two unrelated existing
updater/website-test failures. Focused team-reader and UI tests passed, covering
code/metadata mismatches, type aliases, moved references, missing values, zero
minutes/zone usage, search, and prevention of editable controls.

## Coaching write support

The complete `STAFFDATA::SetCoachAttribute` routine and independently named
reflection descriptors establish sixteen individual byte fields, each accepting
whole numbers from 0 through 100:

- Help Defense, Run Plays Frequency, Zone Usage Frequency, Tempo.
- Off-ball Defense Aggressiveness, On-ball Defense Aggressiveness, Fastbreak,
  Crash Boards, Double Team Frequency.
- Inside Shot Tendency, Close Shot Tendency, Mid-range Shot Tendency,
  Three-point Shot Tendency, Drive Tendency, Post Up Tendency,
  Alley-oop Tendency.

Only those controls become editable, after fresh exact-build code/property,
team identity, coach identity and ownership checks pass. These are assigned
coach defaults; no franchise game-plan override is implied. The other coach
attribute indices remain unsupported rather than being inferred from nearby
bytes. Rotation, staff assignment/name editing and playbooks remain read-only.

Ownership checks enumerate all team roots referenced by the loaded roster,
including unnamed roots. Shared coaches, overlapping records, changed player
links or staff assignments, and uncertain identities fail closed. Runtime
addresses remain private, outside JSON workspaces. Both live editing and
Review Game Writes use the existing transaction engine, including mixed
player/coaching batches, journaling, full-region readback, rollback and exact
Undo/Redo. Unrelated fresh staff bytes are preserved.

Automated fake-memory tests cover all sixteen controls, range validation,
mixed transactions, Undo/Redo, partial-write rollback, changed code/metadata,
stale identities/ownership, unnamed-team sharing, overlapping records, and
read-only previews. UI tests cover staging, live-edit requests, expected old
values, error pausing and the flattened workspace change review. Development
verification against the running game uses read-only loads and previews;
it does not perform in-game write tests or claim manual confirmation of these
new controls.

The completed read-only live check loaded 3,741 players and 77 named teams.
All 77 teams passed ownership/identity validation for all sixteen controls;
ownership enumeration included 78 team roots. An unchanged preview produced
zero changes and a single staged coaching edit produced exactly one coaching
change. Game write authorization remained disabled throughout.

The final regression run reported 326 passed and the same two pre-existing
failures: the updater archive case for `TRACE/trc+.exe` and the website API
mock serialization case. Coaching transaction, team reader and UI checks
passed; JavaScript syntax validation also passed.

## November 1 extension

The [unattended audit](unattended-mapping-2026-11-01.md) adds sixteen more
controls, bringing supported coach values to 32. Lineup Form Factor appears
under Coaching Emphasis. Seven coach ratings and eight system proficiencies
appear under Staff; assignment/name entries stay read-only. Complete native
attribute/system setter bodies, their dispatch tables, and the additional
named property headers are now pinned. The original coaching setter's two
dispatch tables are also checked explicitly. All 77 observed teams passed
the expanded mapping checks using read-only game access.

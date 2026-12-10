# Trace: next steps and handoff

Reviewed November 29, 2026. This is a project-level index of current follow-up work, based on the repository notes and recent Trace chats. The linked investigation docs remain the detailed evidence; update this index as work is completed.

## Start here

Trace is a local Windows roster editor and synchronization tool for NBA 2K27. Read [AGENTS.md](../AGENTS.md), [README.md](../README.md), and [architecture.md](architecture.md) before changing behavior.

**The working tree already contains extensive uncommitted changes and new files.** Inspect `git status` and the relevant diffs before editing. Preserve existing work; do not reset, clean, or replace it. Do not commit or publish unless asked.

**December 9, 2026: new Steam build `6B0F74C0:40DB1000`.** The port is done; see [new-build-procedure.md](new-build-procedure.md). The roster root is `0x9AF24E8` (count 5,670, validated live). Overall/position, 204 teams, rotation, staff, coach readouts and animation names load. All team proofs were relocated offline. **Writes are enabled** (user-approved, Dec 9) with the same fields as 6AFF76E7, on readback evidence (procedure step 5A). Still to do: the first real Sync from TRC on this build, reviewed in the preview and confirmed on one player in 2K.

The most urgent open issue was game-build compatibility. The latest investigation found the installed game at `6AFF76E7:42B86000`; the shipped roster profile and most runtime mappings are verified for `6AD2E48C:36532000`. A recent offline comparison found 54 player setter offsets and masks still match, even though their code moved. This does not verify the active roster lookup or authorize reads/writes on the new build.

## Prioritized next steps

### 1. Resolve the newer-build roster access blocker

- Keep the new build unsupported for game access until its roster lookup is independently validated. Confirm the player table address, record stride, name layout, and a sample of distinct players against the currently loaded roster.
- Reproduce the reported missing-upgrade case using the exact in-game roster and the roster Trace loaded. The latest chat confirmed that Quandre LeMeatly, Kyle Thomas, and Aaron Guangdong had TRC upgrades but were absent from the saved Trace roster and still at 40 OVR in 2K. Thug Christie was present and appeared in earlier write history. First determine why those players were omitted from the loaded roster; this evidence points to roster loading, but the cause is still unknown.
- Only after roster discovery is verified, review which sync fields can safely use the newer build's evidence. Keep writes opt-in, build-specific, reviewed, and fail-closed. A matching setter offset alone is not enough.
- Xbox app installs may deny direct executable reads. If reproducing the friend's connection issue, establish whether the executable is readable through a supported install. Do not bypass package protection, change permissions to defeat it, or assume Xbox and Steam builds share mappings.

**November 29 check.** Trace's read-only status and diagnostics on the running Steam game still report `6AFF76E7:42B86000`, `array_source: unsupported build`, and no writes. The community fallback root at `module_base + COMMUNITY_ROOT_RVA` now reads `0x5F4B434548435F54`, which is the ASCII text `T_CHECK_` rather than a pointer. That RVA does not carry over to this build.

**Missing-player evidence so far (offline, unconfirmed).**
- The TRC snapshot `player_snapshot_S16_703p.json` (user Downloads) lists all three players. The Nov 22 game load `data/team-identity-2026-11-22/roster-a.json` (5,111 players) contains none of them under any spelling. It does contain Thug Christie (slot 1438, 64 OVR), Quantavious Adewale-LeMeatly (1387), and Dooltah Lemeatly (1391).
- That load also has 65 slots named `TRC Template`, all at 40 OVR and mixed in among renamed TRC players. The user confirmed that in 2K the three players now show their real names. If they were renamed from templates after the Nov 22 load, that load is simply stale. This has not been verified, and the roster from the latest chat has not been located.
- `GameConnection.load` (`src/trace_app/game.py`) stops at the first slot with an empty last name and caps the read at `MAX_ROSTER_SLOTS` (6,000), because the table's real length is unknown on the profile and observed-pointer paths. A blank slot before a player drops that player and everyone after them. This remains a candidate cause until a fresh load on a supported build can be compared slot by slot.
- **Offline count search, November 29 (unverified leads only).** The community path (root, then +168, then count at +16 and table at +24) would give a real player count. A static scan of the on-disk `6AFF76E7` executable looked for code that loads a `.data` global and then dereferences +0xA8. The top globals were RVA `0x9AF14E8` (31 sites), `0xA47C128` (22), and `0xB322390` (16). `0x9AF14E8` lies about 0x94620 past the old community RVA `0x9A5CEC8`. The scan found no complete +0xA8 then +0x10/+0x18 chain in `.text`. The executable also has a second, 0x35B06400-byte executable and writable `.data` section, which suggests code that is unpacked at runtime and that a static scan cannot see. 
- **Confirmed November 29 (user-approved read-only probe).** RVA `0x9AF14E8`, then +168, gives count **5,670** and a table that passes name validation. Its first records are Tyrese Maxey, V.J. Edgecombe, and Jaylen Brown, the same as earlier loads. `0xA47C128` gave an invalid count, and `0xB322390` resolved to a null roster pointer. Within the 5,670 counted slots, slots 2705, 4111, 5111, 5112, 5155, and 5156 are blank. Two of those match the earlier stop points: 2,705 in `roster-lookup-readonly.json`, and 5,111 in the Nov 22 load. Aaron Guangdong (5222), Kyle Thomas (5231), and Quandre LeMeatly (5238) all sit after the 5111/5112 gap. **This confirms the cause: the first-empty-name stop dropped them.** The record just past the count is garbage text, which supports the count as the table end.
- **Fix (uncommitted).** `COMMUNITY_ROOT_RVAS` in `game.py` maps `6aff76e7:42b86000` to `0x9AF14E8`. When the roster comes from a validated count, `load` skips blank slots instead of stopping. This build now loads through the read-only `validated community path`. Writes stay disabled until this build's fields are separately verified. A full in-app load on the live game is still to be checked. Team, coaching, body, and college reads use the old build's offsets and may be wrong or empty on this build.
- **Added November 29 (uncommitted):** the stop is no longer silent. After the read stops, `_roster_end_warnings` checks later slots read-only. When any of them hold valid names, or the read reached the safety limit, the load result includes `warnings`. The UI shows them in a toast and at the top of the preview and TRC-sync warning lists. Players past the stop are still not loaded or made editable. Loading them safely needs the game's own player count for that build, which is mapping work that still needs evidence.

See [architecture.md](architecture.md), [setter-audit-2k27.md](setter-audit-2k27.md), and [team-mapping-notes.md](team-mapping-notes.md). The latest chat was **“Fix players missing from roster sync.”**

### 2. Finish the immediate game-plan/playbook check

- **Done November 29:** the user confirmed that **’03 Lakers** appears twice in **Coaching → Playbook** too, as recorded in [team-mapping-notes.md](team-mapping-notes.md). Keep it unmapped.
- **Resolved November 29 (live, read-only):** the Coaching → Playbook selection is stored on the head coach's staff record (`+0x122`, 9 bits). The historical ’03 Lakers stores **230**. The earlier ’03 Lakers is the `TEAM1_PLAYBOOK` slot and stores **57**. The website’s `03 Lakers` maps to 230. The old-build team and staff layouts read correctly on `6AFF76E7`: 204 teams, names, and coaches. Trace still gates those reads to the old build. 
- **Team, staff, and playbook reads enabled on `6AFF76E7` (November 29, uncommitted, read only).**
  - `player_summary.SUMMARY_BUILDS` now includes this build. Overall and position matched the 6AD2E48C load for all 1,425 uniquely named players compared, and the team list gives 204 validated teams.
  - `team_sections` now keeps per-build proofs. The 47 property descriptors and the POE table are byte-identical at +0x22F90. Five code proofs were relocated offline with displacement-masked unique matches: SetStaff_Internal, SetCoachAttribute, SetAttribute, SetSystemAbilityByIndex, and SetPlayingTime. Each is pinned by its new hash and re-checked against the running process at load.
  - A live load enables `staff`, `coach_diagnostics`, `coach_emphasis`, and the new `coach_playbook` (team metadata `coach_playbook_id`, shown on the Staff tab).
  - **Rotation enabled (same day).** SetLineupPlayerByIndex was recompiled in this build, with a different prologue and stack frame, so it has no byte-equivalent match. It is identified as the only code that references the `TEAMDATA::SetLineupPlayerByIndex` string, at 0x2F28F5D inside 0x2F28E40–0x2F294AE per `.pdata`. It keeps the 5-way dispatch and the 20-slot bound. It is pinned by a whole-function hash. A live load gives rotation for all 204 teams; classic teams total 240 minutes. **Confirmed by the user:** the Cedric Stinson Phoenix Suns order and minutes in 2K's Rotations screen match Trace. Nash, Davis, Marion, Chambers, and Stoudemire are at 30, the two Johnsons at 15, and the next five at 10, for 240 total.
  - **Player writes enabled on `6AFF76E7` (November 29, uncommitted, opt-in per Apply).** The user edited one field per section on Aaron Guangdong in Roster Creator. A read-only record diff matched the profile exactly: Driving Layup 25→26, Driving Layup Tendency 0→10, Rise Up →Bronze, Jumpshot Base 0→4, Close Left →Hot (2), and Play Type 1 →Isolation (1). No unexplained bits changed; only heap pointers moved, from a game restart. `COMMUNITY_WRITE_BUILDS` now allows the counted roster path to carry write fields for this build, and pins a 128-record name fingerprint as `roster_identity`. The approved layouts are the four section hashes (attributes 52, tendencies 99, badges 69, signatures 78 fields) plus Close Left and Play Type 1. Those two use the new per-field `also_verified_builds` profile key, read by `Field.verified_for`. Names, body, college, the other hot zones, other vitals, and accessory setters stay read only on this build. **First live write confirmed:** with the user's approval, Aaron Guangdong Speed 25→26 went through `preview`/`apply`. The preview contained exactly one change. It was journaled in `data/game_updates.jsonl`, read back as 26 with the neighboring Driving Layup unchanged, and the user confirmed 2K shows Speed 26.
  - **Game-plan player fields (2026-11-30).** A second capture on Aaron Guangdong changed exactly Play Type 2 → Low Post (8), Play Type 3 → Cutter (11), Play Type 4 → 3PT (15), Play Initiator 1→0, and Touches 0→60. No other bits changed. Play Types 2–4 and Play Initiator are now writable on this build. Touches was already writable as a tendency.
  - **Coach defaults (2026-11-30).** All four staff-setter dispatch tables were relocated offline. Each was found as the same-position RIP-relative `lea` in the relocated function, and every jump target sits at the same offset from the function start as on 6AD2E48C. They are pinned in `BUILD_DISPATCH_PROOFS`. A live load enables `coaching` reads on 174 of 204 teams. Nick Nurse's emphasis matches the earlier screenshot baseline. `coaching.py` now accepts this build: the lineup proof is per build, and the empty-sentinel check is replaced by the pinned count. Ownership validation passes, and 174 teams report writable coach fields. **First coaching write confirmed (user-approved):** Nick Nurse's 76ers Run Plays Frequency 62→63 went through `preview`/`apply`. The preview contained exactly one change. It was journaled, read back as 63 with Zone Usage, Help Defense, and Tempo unchanged, and the user confirmed 2K's Coaching screen shows 63.
  - **Playbook and emphasis write path (2026-11-30, uncommitted).** The 6AD2E48C code shows `TEAMDATA::SetPlaybookID` writes only the head coach's (team +0xF70 slot 0) staff +0x122 low 9 bits, for IDs below 0x171. There is no separate team field. The POE copiers store each emphasis as a 5-bit slot of staff +0x144, for values below 0x16. `team_sections.COACH_CHOICE_FIELDS` / `COACH_CHOICES` add Playbook (the Russell Cup labels, with '03 Lakers' → 230 and 'Team Playbook 1' → 57) and the six emphasis rows, as masked writes through the existing coach transaction. Preview and live edits accept only listed choices. Undo may restore any value inside the native bound. Only 6AFF76E7 has a choice table, and a live load reports both as writable on 174 teams. The UI shows them as drop-downs. **Confirmed live (user-approved):** one Apply set Nick Nurse's 76ers Playbook 0→230 ('03 Lakers) and Offensive Tempo 9→7 (Patient Offense). Both were journaled and read back, the other five emphasis slots were unchanged, and the user confirmed both in 2K's Coaching screen.
  - **Russell Cup game-plan import (2026-11-30, uncommitted in both repos).**
    - Site (`TheRussellCup/logs/views.py`): `download_full_roster` adds `gameplans` alongside the unchanged `"teams": []`, so older Trace releases still work. Each entry is the **submitted** `TeamLogs` strategy and lineup (never drafts), with lineup player names, for teams whose lineup includes a requested player. The endpoint has no login check today, so anyone with the URL can read these plans. The user accepted this for now.
    - Trace: `website.fetch_export_with_gameplans` → `/api/trc/export` returns `gameplans` → the UI passes them to `/api/import` (merge) → `gameplan.apply_gameplans`. That function matches each plan to exactly one game team through its lineup players' team links (same-named teams such as the four Phoenix Suns are told apart by membership). It then fills the preview scope with coach choices and sliders, plus each starter's Touches, Play Initiator, and Play Types 1–4. Ambiguous or unknown players, mixed teams, out-of-range Touches, unknown play types, and unmapped fields become warnings. Run Plays is passed through on the same 0–100 scale; the site caps it at 25.
    - **Positions and partial-roster plans (2026-12-05).** A live capture on Tyrese Maxey (PG/SG → SF/None) changed only Position and Secondary Position in 0x12D, plus the game's cached rating floats; POSITIONEDITED stayed 0. Both fields are writable on 6AFF76E7. The site export adds `vitals` (`Position` = site position, `Secondary Position` = "None") and a `roster` list of site player names per game plan. `apply_gameplans` now gives every uniquely matched lineup player their settings wherever they are, and sends coach settings to the game team holding most of the roster + lineup names (tie or no match skips only the coach settings). Maxey's position in the user's roster was changed for the capture; restore it in Roster Creator if needed.
    - A preview-only dry run on the live game matched a sample plan to the Jordan Ott Suns and produced 33 changes with no warnings. Nothing was applied.
    - **Site tests not run:** `.env` sets `DATABASE_URL`, so `manage.py test` targets that PostgreSQL server. The test run stopped at "permission denied to create database". On SQLite, a migration fails with Postgres-only SQL. Run the new `FullRosterDownloadTests` test against a local Postgres instance only.
    - Starters (who starts and in what order) are not written; per the user, only the five lineup players matter for now.
    - **Deployed 2026-11-30:** the site change is commit `f9d4eb92`, merged with GitHub `main` as `dffc88fc`. Heroku deployed it from GitHub with deployment status success. A live `fetch_export_with_gameplans(['Aaron Guangdong'])` returned his player data and one Phoenix Suns plan: playbook 76ers, Run Plays 25, lineup Teddy Lee / Z.K Wrigley III / Aaron Guangdong / Bron Gallow / Alonzo Kaiser. Not yet checked: whether that lineup resolves to one game team. The in-game Suns roster read earlier listed different players, so expect a "different game teams" or "not in the loaded roster" warning until the game roster matches the site.
  - Superseded: `coaching` coach defaults and coaching writes were previously off on this build, because the dispatch tables are not relocated, and `special_team_index`, because the deserializer is not relocated.
  - Next: relocate those proofs. Then consider a reviewed playbook write through the existing transaction path.
- Keep the broader unresolved game-plan mappings tracked there: six coaching emphasis choices, playbook contents, staff attributes/contracts, and rotation-minute interpretation each need their own evidence. The 217-entry Edit Plays inventory is not proof that every entry is selectable through Coaching → Playbook.

The latest chat was **“Compare game plan with Trace.”** It identified the duplicate and explicitly left this menu check as the next action.

### 3. Validate the Play Now automation prototype

- Static inspection has not established a direct launch command that accepts custom matchup or roster data. Internal executable leads are documented, but remain leads.
- A normal-menu run previously reached opening play with a local custom roster. The current OCR script, [scripts/play_now.ps1](../scripts/play_now.ps1), has a synthetic self-test, but live screen recognition and input with the script remain unverified.
- First run its self-test, then try a stock-team smoke test with the game already open. Confirm each menu transition, team, and all ten ordered starters. Only then test a disposable custom-roster matchup.
- Separately verify persistence of player values, team membership, starter slots, and rotation edits. None of those write paths was established by the successful tipoff test.

See [play-now-investigation.md](play-now-investigation.md) and [team-mapping-notes.md](team-mapping-notes.md). Recent chats: **“Investigate NBA 2K27 Play Now startup”** and **“Automate 2K Play Now.”**

### 4. Continue animation coverage from the evidence queue

- The current audit resolves 487 of 555 signature requests; 68 remain unresolved. Use [animation-verification-queue.md](animation-verification-queue.md) for the exact remaining labels and safe observation procedure.
- Highest-value user-side observations are same-field **Learn name** checks for the five unresolved layup names and the listed descriptive dunk labels. Do not write candidate IDs to test them.
- Keep the four unresolved controls (Aggressive Breakdown Combos, Dunk Emotion, Escape Moves, and Post Spin Shot) separate until the menu-to-field relationship is observed. Do not substitute a similar field or enum.

See also [animation-sync-gaps.md](animation-sync-gaps.md) and [signature-menu-observations.md](signature-menu-observations.md).

### 5. Close remaining team and contract readout checks

- Continue the open Roster Creator comparisons in [team-mapping-notes.md](team-mapping-notes.md), especially the team identity candidates and remaining coaching/rotation relationships.
- Read-only exports now include eight contract fields and six coaching emphasis slots. The latest identity-key chat left salary display verification open because the player editor showed a black screen; salaries remain raw in Trace. Compare those values with the normal in-game display before changing formatting or enabling edits.
- Treat team labels, roster defaults, and active franchise overrides as separate until evidence ties them together.

### 6. Planned: overwrite NBA players with a TRC template player (Project 1, not started)

Goal: make many target players, such as the NBA players, copies of a chosen "TRC Template" player without editing each one by hand.
- **Option A, preferred to investigate first:** 2K27 Roster Creator has a player **import/export** feature. The user's fallback is importing the template into each player manually. Look for a way to drive or reuse that feature, such as the file it exports or the code path it uses, so the game copies a player itself, face and body included. This needs research; nothing is known about its file format or code yet.
- **Option B, available now:** a field-level copy through Trace's existing preview/apply. It copies every field writable on the build (attributes, tendencies, badges, signatures, Touches, Initiator, play types) from the template to each target. It must never copy raw records: team, body, college, and face references must stay with each target. Names, body, college, the other hot zones, and appearance stay uncopied until verified.
- Open questions for the user: which targets (all NBA players, certain teams, or a list); which fields each target keeps (name, height, position); and whether TRC sync renames them afterward.

### 7. Started 2026-12-01: full 2K27 animation list in Trace and the website (Project 2)

**Step 1 result (2026-12-01, offline).** `scripts/extract_animation_enums.py` on the `6AFF76E7` executable produced exactly the shipped catalog: 53 enums, 4,756 choices, 71 field layouts, with nothing added or renumbered. The executable holds 118 `SIG_*` names. 66 of them are not bound: 51 `…_WITH_NO_CHANGE` placeholders, 13 Blacktop dances plus the Blacktop pass and stand entries, and `SIG_INVALID`. That leaves only `SIG_ALLEYOOP` and `SIG_MOVEMENT_ABILITY` as possible unmapped categories to examine. The catalog now lists `also_verified_builds: ["6AFF76E7:42B86000"]` and `signature_catalog._table` honors it, so animation names resolve on the current build (uncommitted). The real gap is on the website: `simulation/data/animations.json` holds only the 2K25-era Jumpshots (719), Dunks (143), and Pre-Games (149), plus gear lists. Purchasable rolls (`AnimationOption`) exist only in the production database.

**Master list (2026-12-01, uncommitted in both repos).** `scripts/export_animation_master_list.py` writes `TheRussellCup/simulation/data/animations_2k27.json`: 72 fields (71 animations plus Chew Gum), 8,513 choices, grouped as in Trace. Each field carries its 2K menu name, and each choice carries its label, native ID, native symbol, and `label_source`. Labels are "reference" (4,975, reviewed readable names) or "symbol" (3,538, title-cased internal names). Release 1/2, Pre-Game, Ambient, Emote, Free Fall, Jumpball Ritual, Release Timing, and Step Through Shot are symbol-only, so they need readable labels before players see them on the site. `tests/test_animation_master_list.py` checks that every label resolves to its ID through `signature_catalog.resolve`. 666 of the site's 719 2K25 jumpshot names match a 2K27 Jumpshot Base label exactly.

**Readable labels, pass 1 (2026-12-01, uncommitted).** `SIG_SHOT_RELEASE` (Release 1 and 2) has exactly the same symbol-to-ID table as `SIG_SHOT_JUMPER`, so it reuses Jumpshot Base's 784 glossary labels. The field-scoped Harry Giles review stays on Jumpshot Base only. Release Timing and Step Through Shot have plain-word labels from their own symbols. The catalog stays ASCII-escaped. Reference labels rose from 4,975 to 6,553 of 8,513. Still internal names only, 931 choices: Pre-Game 1/2 (153), NBA Jumpball Ritual (31), Ambient Package 1–3 (190), Free Fall Style (65), Emote Drb (52), Emote Tt (60). The NBA 2K HQ glossary and its dataset repo have no groups for these. Readable names need 2K menu observations: a recording that scrolls each Roster Creator list, matched to native order like the Edit Plays recording.

**Pre-Game and Jumpball labelled from live IDs (2026-12-01, uncommitted).** A user-approved, read-only memory search found Roster Creator's working copy of the player being edited. It was polled while the user stepped through each menu, and the results were paired by menu position with the recorded menu names (see `signature-menu-observations.md`). All 151 selectable Pre-Game choices and all 31 Jumpball choices now carry the 2K menu names, checked against 29 and 11 independent symbol anchors. Pre-Game IDs 14 (`CURRY_RUNS`) and 24 (`ANTETOKOUNMPO_LOOSEN_UP_V2`) are not offered by Roster Creator. Reference labels now cover 6,884 of 8,513. Still internal-only, and absent from Roster Creator: Ambient 1–3, Free Fall, Emote Drb, Emote Tt. Dunk Emotion is on the Misc page but has no Trace mapping yet.

**Website side (2026-12-01, uncommitted in TheRussellCup).** User decisions:
- Add all 22 roster-editable 2K27 categories the site lacked, priced and grouped like the closest existing option.
- Retire Aggressive Breakdown Combos, Escape Moves, Post Spin Shot, and the site's separate Dunk Package 1 (2K27's first dunk slot is Go-To). Refund equipped players their logged XP cost, or the current price once if no priced purchase was logged.
- Keep values with no exact 2K27 name and flag them for staff.

Implementation:
- `AnimationOption.retired`, migration `0076`, `.active()` used by the player market, care-package lists, the roll endpoint, and the animation library. Retired rows are kept, so `ModificationPurchaseLog` history isn't cascade-deleted. Admin can list, filter, and edit `retired`.
- `players/animations_2k27.py` reads `simulation/data/animations_2k27.json`.
- `generate_player_file` never exports retired categories.
- `manage.py migrate_animations_2k27` is a dry run unless `--apply --staff <username>`. It updates choice lists, adds the new categories, retires and refunds with a `PaymentLog` type XP, normalizes exact-match spellings, and writes a CSV of flagged values. It is idempotent.
- Tests: `players/tests_animations_2k27.py`.
- Site tests run locally only with a scratch settings module (in-memory SQLite, migrations disabled) because `.env`'s `DATABASE_URL` points at Postgres. Never run `manage.py test` without overriding it.
- **Applied in production 2026-12-01.** The change was deployed as TheRussellCup `110e244d` with migration `0077`. `heroku run python manage.py migrate_animations_2k27 --apply --staff Zach` ran after a reviewed dry run, and the user chose refunds as is. Results: 44 choice lists updated, 22 categories added, and 3 retired. Dunk Package 1 had no production row; 4 stored values were removed with 0 XP refunded. 273 refunds totalled 276,000 XP to 169 players, mostly 1,000 XP at the current price because few purchases logged a cost. 110 spellings were normalized and 259 values flagged. A follow-up dry run reported 0 changes. Most flags are Layup Package (54) and Signature Size-Up (55, including 21 Steve Francis), where Trace's 2K27 labels are still internal names. Readable labels for those fields would clear most of them.
- `heroku run` exits 1 on this machine even when the command succeeds. Rely on the printed summary line. The jumpshot model fields (`player.jumpshot` etc.) are not normalized; the export prefers `signatures`.

Steps: (1) extract every animation category and choice, with native IDs, offline from the `6AFF76E7` executable, new categories included; (2) confirm each category with one user in-game edit and record diff, then enable writes for that build; (3) replace the site's 2K25-era animation lists with the 2K27 master list, add the new categories, and map existing player values by exact name, flagging the rest for staff instead of guessing; (4) carry animations through TRC sync like badges.

### 8. Idea: appearance editor (feasibility only, 2026-12-01)

An offline string and reflection scan of the `6AFF76E7` executable found the face-sculpt layout in one property table (RVA around `0x89E9450`–`0x89E9A40`, type CRC `237695873`). It has 56 one-byte fields in a 56-byte record:
- Head/Skull/Ear/Brow/Eyes/Nose/Cheek/Mouth/Chin/Teeth presets.
- Fine sliders such as SkullWidth/Height, EarRotation/Scale, BrowPosition/Prominence, EyesSize/Distance/Angle, the eyelids, Upper/Lower NoseWidth, Upper/Middle/Lower NoseProminence, Cheek widths, MouthWidth, the lip thickness and prominence, the chin widths and position, and the teeth.
- HeadWidth and CapType.

Each entry has a name CRC, offset, bits, and shift, the same descriptor shape used for the verified coach and staff fields. EyeColor (+0x34) and EyebrowType live in other appearance tables. Unknown so far:
- where each player's face record lives (pointer from the player record, or a separate table);
- how the UI's slider scale maps to the stored byte;
- what each preset ID is called;
- whether sliders apply to scanned NBA faces (`ScannedMorphData`) or only to created faces.

**Planned for the next session.** The user will open a created player in Roster Creator. The roster loaded on 2026-12-01 was a standard NBA roster without the TRC players. Method:
1. Read-only, snapshot that player's table record and the data behind every valid pointer in it, two levels deep and 0x600 bytes each. Skip pointers into the player table itself.
2. The user changes one face slider by a clear amount (for example Nose → Upper Nose Width), then leaves the player editor so the game commits it.
3. Re-read and diff to locate the 56-byte face record.

If nothing in the pointed data changes, fall back to the Roster Creator working-copy search used for Pre-Game.

Next step: a user-approved, read-only live capture. The user changes one face slider in Roster Creator, and a diff finds the record, the same way the Pre-Game working copy was found. The website's `faces.json` was not found in TheRussellCup or sibling repos; ask the user where it lives.

**Face record located (2026-12-05, `6AFF76E7:42B86000`, read-only).** The user edited custom player Madison Macy (slot 157) in Roster Creator.
- *Not in the player record.* Upper Nose Width 5→20 changed no byte in the 0x4F8 record or in the 7 blocks it points to (two levels, first 0x100 bytes of each).
- *Descriptor layout.* Offline, the property table entries are 40 bytes: name CRC32, type CRC `0x0E2AF381`, u32 word offset, size 4, then `00 08 <shift> 24` (8 bits at bit shift 0/8/16/24), then 1. Byte offset = word offset + shift/8. Named so far by CRC: SkullWidth 2, SkullHeight 3, EarRotation 7, EarScale 8, BrowProminence 10, BrowPosition 13, EyesSize 15, EyesDistance 16, EyesAngle 17, **UpperNoseWidth 22**, LowerNoseWidth 23, Upper/Middle/LowerNoseProminence 25/26/27, MouthWidth 32 (44 entries read at RVA `0x89E9400`–`0x89E9AB8`; the rest still need names).
- *Live search.* With approval, three ~9 GiB read-only snapshots of private RW memory (VirtualQueryEx/ReadProcessMemory only) were taken at slider 20, 10, 15. Only one 56-byte window matched: byte 22 read **255 / 127 / 191**, i.e. stored = round-down(slider × 12.75), so the 0–20 slider spans 0–255. The other 55 bytes stayed fixed and are mostly 0x7F (the slider midpoint, 10). Several heap objects point at exactly the window start (`0x245353AF508` in that session), confirming the record boundary; one holder object has the face at +0x70 and a second block (0x68 bytes earlier) at +0x78.
- *Container.* The face record is not free-standing. `0x245353AEFA8` held a byte-exact copy of Madison Macy's 0x4F8 player record (identical to the roster-table record), followed by a 0x68-byte block (from +0x4F8; floats 1.0 at +0x500) and then the 56-byte face at **copy + 0x560**. The roster-table record itself never changed. A reverse pointer walk (five levels, ±0x200 windows) found no pointer path from the table record to the container.
- *Still open.*
  - Is this container the roster's stored appearance, or Roster Creator's cached copy? Earlier work found 22 copies of Maxey's record while the editor was open, and the snapshots covered only private RW memory, so a mapped-memory original can't be ruled out. Test in a fresh 2K session, without opening Roster Creator: find copies of Madison Macy's record by name bytes and read copy+0x560+22. If it reads 191 (slider 15), the container holds the saved face.
  - How to find a given player's container: a root, a hash map, or an index.
  - Names for the remaining descriptor CRCs.
  - Whether scanned NBA faces use the same record.
  - The 2K session ended in a crash after the snapshots, so these checks need a new session.
- *Caution.* The first comparison memory-mapped all three snapshots at once; with the game running this preceded a crash of both. Stream snapshots in small chunks instead.

## Guardrails for the next session

- Keep Trace loopback-only and local.
- Do not guess memory addresses, enum IDs, player matches, or game behavior. A field stays read-only until the evidence supports the specific build and operation.
- Read-only live research through Trace's own reader is allowed while the user has the game open in offline mode with EAC disabled (see [AGENTS.md](../AGENTS.md)). Ask before launching Cheat Engine, debuggers, or memory scanners. Keep automated tests offline. Do not bypass Easy Anti-Cheat or Xbox package protections yourself.
- Imports/previews must not write to the game. Preserve validation, journaling, readback, rollback, and undo/redo guarantees.

## Recent chat trail

- **Fix players missing from roster sync** — newer-build setter comparison; roster discovery remains the blocker.
- **Investigate TRACE error** and **Fix game connection check feedback** — the shown build was not one with validated roster pointers; Xbox executable read denial is a compatibility issue, not a reason to bypass protection.
- **Compare game plan with Trace** — next action is the ’03 Lakers count in Coaching → Playbook.
- **Investigate NBA 2K27 Play Now startup** — internal launch route still unverified; previous offline restart test did not run.
- **Verify NBA 2K27 team identity keys** — eight contract fields and six emphasis values are available read-only; salary display check remains open.
- **Map NBA Animations** — animation build/release work is reflected in the current 0.6.0 materials; unresolved names remain in the queue above.


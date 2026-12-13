# Bringing up a new NBA 2K27 build

Use this procedure when a game update changes the executable. Trace pins every game mapping to an exact build fingerprint, `TIMESTAMP:SIZEOFIMAGE` from the PE header. A new build is unsupported until each piece below is proven again. The procedure was worked out on `6AFF76E7:42B86000` (Nov 29–30, 2026) and reused on `6B0F74C0:40DB1000` (Dec 9, 2026), where the whole port, writes included, took one session.

Read [AGENTS.md](../AGENTS.md) first. Offline steps read only the on-disk executable. Live steps are read-only and need the game open in offline mode. Writes are never enabled from offline evidence alone.

## Automatic adaptation (since 2026-12-13)

For player record fields, College / From and Body, a new build usually needs no port. `src/trace_app/build_support.py` runs when a roster loads on a build with no pinned support. Every step is read only:

1. **Roster root.** It scans the module's `.data` section for globals whose `root -> +168 -> count/table` chain reaches a player table that passes name validation. Exactly one distinct table must validate, or the build stays unsupported. On 6B0F74C0 the full scan took about 3 s and found only `0x9AF24E8`, the root pinned by hand on Dec 9.
2. **Reference.** Every load on a build that has writable fields saves a snapshot to `build_support/reference.json` beside the journal, in local app data. The snapshot holds that build's writable record values for every uniquely named player. A load on a less-supported build never replaces a fuller snapshot.
3. **Field evidence.** Each reference field is compared with the same profile offsets on the new build, player by player. A field opens when all of these hold:
   - at least 200 players match by name
   - agreement is at least 90% and Cohen's kappa is at least 0.85
   - at least 50 matching values differ from the field's most common value

   A field with no variation stays read only. An attributes, tendencies, badges or signatures section opens as a whole when at least 3 of its fields pass and none fails (kappa below 0.5 with enough variation). Names open only if the three name-state companions also pass.
4. **Saved result.** The root and evidence are saved as `build_support/<BUILD>.json`. Later connects reuse it, as long as each field's profile layout is unchanged. The roster identity fingerprint still pins every write. Writes still need **Start live editing** or a reviewed **Apply to game**.
5. **College / From.** The reference also saves each player's college label. On the new build, the labels behind each player's college reference must pass the same agreement test. The college catalog is then rebuilt and validated at every load, exactly as on a pinned build.
6. **Body.** While the game runs a pinned Body build, the reference also saves:
   - each player's Body values
   - the three wingspan proof functions, read from the running game and checked against their pinned digests

   On the new build:
   - Height must pass the agreement test, and no Body slider may fail it.
   - Each function must have exactly one match in the running game's `.text`. The match uses the shipped `BODY_CODE_SHAPE` (masked displacement ranges and operand roles, no game code), so no disassembler is needed.
   - The operands must lead to all five constants, byte-identical, and to one model global.
   - The model must validate.
   - Trace's own wingspan formula must reproduce the stored wingspan for at least 50 players.

7. **Face.** While the game runs a face build, the reference also saves each player's 56-byte face entry. On the new build (`GameConnection._adapt_face`, read only):
   - **Descriptors.** All 56 face-sculpt descriptors must be found in the running module's data, by name CRC32 and entry shape. Each must have the expected byte, width and bit shift, and they must share one type word and sit within one table. The running game replaces the on-disk type CRC (`0E2AF381`) with a runtime value, so only that value's consistency is checked.
   - **Pointer.** Exactly one 8-aligned record offset must hold pointers that form a valid face array: distinct, at 0x3C steps from one start, under 12,000 entries, and outside the player table. On 6B0F74C0 this is +0x70.
   - **Values.** Each face byte is compared with the reference for the same uniquely named players. No byte may fail, and at least 30 must pass (`FACE_MIN_PASSED`).

   When all of that passes, the build is registered for face reads with its pointer offset. Face writes stay research-only on every build.

8. **Team list.** While the game runs a team build, the reference also saves each player's overall rating and each uniquely named team's coach values. On the new build (`team_support.adapt_teams`), overall must pass the player agreement test, and at least 90% of the reference's uniquely named teams must validate with the same name. That opens the team list, positions and overall ratings.
9. **Rotation, staff and coaching.** On a build with the shipped `TEAM_CODE_SHAPE` (6B0F74C0 and builds relocated against it), the reference also saves the six team proof functions and the four dispatch tables. Each is checked against its pinned digest, and each table entry is stored as an offset from its function. On the new build (`team_sections.relocate_team_proofs`):
   - Each function must have exactly one masked match in `.text`.
   - Each dispatch table, reached through its function's `lea`, must hold the same function-relative entries.
   - All 47 property descriptors must match at one uniform shift in the module data, and the emphasis label table must match its pinned hash at that shift.
   - Every team section must then verify, and the coach values of at least 20 teams must match the reference (95% overall, 90% for Playbook).

   When that passes, the build is registered for rotation, staff and coach defaults, and coaching writes go through the same journaled path as on a pinned build. The team deserializer proof is pinned only on 6AD2E48C, so the special team index stays off.
10. **Animation names.** Trace re-runs the animation catalog extraction (`animation_extract.extract_registered`) on the executable file, which takes about 11 s once per build. The file must be the running build, and its native enums, symbol/value pairs, field bindings and Chew Gum primitive must be identical to the shipped catalog, the same evidence each `also_verified_builds` entry has.

   A failed check is retried once per Trace session, and checks that passed are kept.

Live check on 2026-12-13, with 6B0F74C0 reported as unknown: all 388 pinned fields opened, College and Body included. College matched for 1,470 of 1,470 players; Body reproduced 172 wingspans. Face (simulated the same way against the running game): descriptors found at RVA `0x89EA400`; +0x70 was the only valid pointer offset; 52 of 56 bytes passed and 4 were inconclusive (LowerTeethGap, UpperTeethGap, HeadWidth and ExpressionRigIndex, which barely vary); none failed. A shuffled reference failed 52 bytes and was rejected. Team list, team sections and animations (the same simulation, 2026-12-13): overall matched for 1,470 of 1,470 players and all 59 uniquely named teams were found. Every team proof relocated to exactly the pinned 6B0F74C0 function, table and descriptor shift, and coach values matched for 50 of 50 teams. The load showed the same 204 teams, 174 coaching sections and 6,786 writable coaching values as the pinned build, and the catalog re-extraction matched. A later session restored all of it from the saved file alone. The game data and user's game code stay in local app data and are never shipped.

The manual procedure below is still needed for the following:
- any of the checks above that fails (`body_proofs` and the team proofs in `port_build.py`; `COLLEGE_BUILDS` after a live label comparison; the animation catalog's `also_verified_builds`)
- the special team index (team deserializer proof)
- a build whose record layout actually moved, which shows up as failing fields in the saved evidence
- pinning a build for users who have no saved reference: a first-time user, or one who updated 2K before ever loading a roster in this Trace version

## 1. Fingerprint the installed executable

```powershell
$env:PYTHONPATH = 'src'; python -c "from trace_app.windows_memory import file_build; print(file_build(r'D:\Program Files (x86)\Steam\steamapps\common\NBA 2K27\NBA2K27.exe'))"
```

If the result is already a key in `COMMUNITY_ROOT_RVAS` (`src/trace_app/game.py`), Trace already supports it.

## 2. Offline evidence: one command

```powershell
python scripts/port_build.py "D:\Program Files (x86)\Steam\steamapps\common\NBA 2K27\NBA2K27.exe" --previous 6B0F74C0:40DB1000
```

`--previous` is the newest build Trace already supports. The script needs capstone, either installed or in `data/diagnostics/analysis_libs`. It also needs the local 6AD2E48C audits `data/diagnostics/team-setter-code-audit.json` and `named-setter-code-audit.json`. These are not in git; keep them. The run takes about a minute and prints JSON:

| Output | What it proves | Where it goes |
| --- | --- | --- |
| `roster_root_candidates` | `.data` globals that code dereferences at `+0xA8`, ranked. On both ports the top three were the same globals, shifted by a small constant. | Candidates for step 3 only. Not a mapping yet. |
| `property_delta` | One uniform shift at which all 47 team/staff descriptors and the POE table match. Expect one entry with `mismatched: []` and `poe_table: true`. | `PROPERTY_RVA_DELTAS` in `team_sections.py`. `BUILD_POE_TABLES` follows from it. |
| `code_proofs` | A unique match for each of five setters, with only RIP-relative and branch displacements masked. A string result means no unique match. Stop and investigate. | `BUILD_CODE_PROOFS[build]` as `(rva, size, sha256)`. |
| `lineup_candidates` | `TEAMDATA::SetLineupPlayerByIndex`, recompiled since 6AD2E48C. It is the only function referencing its name string. Expect exactly one candidate, the same size as before (1,646), the same `ref_offset` (`0x11d`), and `cmp_r8d_0x14: true`. | `BUILD_CODE_PROOFS[build]['TEAMDATA::SetLineupPlayerByIndex']`. |
| `dispatch_proofs` | Each coach dispatch table. Its table-relative entries, rebased to the previous build, reproduce that build's pinned digest exactly. | `BUILD_DISPATCH_PROOFS[build]`. |
| `animation_catalog` | `extract_animation_enums.py` output equals the shipped catalog. All three values must be `true`. | Add the build to `also_verified_builds` in `config/signature_values_2k27.json` and update `also_verified_note`. |
| `body_proofs` | The three 6AD2E48C wingspan functions, each a unique masked match. Their RIP-relative operands give the five model constants (byte-identical) and the model global. Needs the local `data/diagnostics/body-*-functions.json` audits. Any `error` key means stop. | `BODY_PROOFS[build]` in `player_body.py`. Then confirm live that the model loads and that `body_editable` players exist (about 3% of players, as on 6AD2E48C). |

If a step fails, fall back to the manual reasoning in [next-steps-handoff.md](next-steps-handoff.md) section 1 and the team-section comments in `team_sections.py`. Common causes: a setter was recompiled (use the string-reference method), or the descriptors moved non-uniformly.

## 3. Live read-only checks (game open, offline mode)

```powershell
python scripts/check_build_live.py --candidates 0x9AF24E8 0xA47D128 0xB323390
```

Pass the `roster_root_candidates`. Exactly one should print `(table_address, count)`. The count was 5,670 on both ports. Then run the full check with that root:

```powershell
python scripts/check_build_live.py --root 0x9AF24E8 --baseline data/team-identity-2026-11-22/roster-a.json --previous 6B0F74C0:40DB1000
```

The full check opens gates only inside its own process and reports:
- the first player names, which should be the same as before: Tyrese Maxey, V.J. Edgecombe, Jaylen Brown
- 204 teams, with rotation, staff and coaching sections
- overall/position agreement with a saved load
- how many of the values Trace last journaled on the previous build still read back unchanged.

On 6B0F74C0 the results were 1,377 of 1,423 summaries, with the rest explained by rating changes since the baseline, and about 1,270 of 1,320 journaled values. Large disagreement means the record layout moved. Stop there.

## 4. Pin the read-only support

- `COMMUNITY_ROOT_RVAS` in `game.py`: the validated root, with a dated comment giving the count and first players.
- `SUMMARY_BUILDS` in `player_summary.py`: enables overall, position and teams.
- `team_sections.py`: delta, code, lineup and dispatch proofs from step 2.
- The animation catalog's `also_verified_builds`.
- Tests: copy the per-build tests in `tests/test_connections.py`, `tests/test_team_sections.py` and `tests/test_signature_catalog.py`.

The new build is now loadable and read-only: players, overalls, teams, rotation, staff, coach readouts and animation names.

## 5. Enabling writes

Trace is useless for syncing without writes, so do this step in the same session. Writes need the user's approval for the build. There are two ways to get the evidence.

**A. Readback evidence (fast; used on 6B0F74C0).** The step 3 command with `--previous` compares every value Trace last journaled on the previous build with the same offsets on the new build. That includes build-gated fields and coach settings. Patch the previous build's `COACH_CHOICES` in for the check, as in the coaching comment in `team_sections.py`. On 6B0F74C0:
- 1,268 player values matched, across all four sections, Play Types, Play Initiator, Position and Close Left.
- Five teams matched every coach value, playbook and emphasis included.
- The remaining differences were valid in-range values from later edits.

If the match is that strong, show the user the numbers. With their approval, copy the previous build's entries:
- `game.py`: `OBSERVED_BUILD_WRITABLE_FIELDS`, `APPROVED_BUILD_SECTION_LAYOUTS` and `COMMUNITY_WRITE_BUILDS`.
- `config/offsets_2k27.json`: `also_verified_builds` on the 8 build-restricted fields (Positions, Play Initiator, Play Types 1–4, Close Left).
- `ui/app.js`: the position-refresh build list.
- `coaching.py`: `COACHING_BUILDS` and `COUNTED_ROSTER_BUILDS`.
- `team_sections.py`: `COACH_CHOICES[build]`.

Enable nothing beyond the previous build's set. Check live that status reports `can_write` with the same writable-field count (306) and that coaching is writable on 174 teams.

**B. In-game capture (slower; needed if A is weak or a field is new).** Run `python scripts/capture_record.py before "<player>" capture.json`. Have the user change one field per section in Roster Creator, save, then run `python scripts/capture_record.py after capture.json`. Every change must map to the intended profile field, with no unexplained bits except heap pointers or cached rating floats. This is how 6AFF76E7 was enabled (Aaron Guangdong, Nov 29–Dec 5).

Either way, the first sync is the user's normal **Sync from TRC**: they review the preview before **Apply to game**, then glance at one player in 2K. Never write a candidate value just to test a mapping.

Record each finding and its build in [architecture.md](architecture.md) and [next-steps-handoff.md](next-steps-handoff.md).

## Build history

| Build | Roster root | Descriptor delta | Notes |
| --- | --- | --- | --- |
| `6AD2E48C:36532000` | observed pointers / profile | 0 | Original mapping build |
| `6AFF76E7:42B86000` | `0x9AF14E8` | `+0x22F90` | Lineup setter recompiled; writes confirmed Nov 29–Dec 5 |
| `6B0F74C0:40DB1000` | `0x9AF24E8` | `+0x23F90` | Code ~`+0xD0` from 6AFF76E7; ported Dec 9 in one session; writes enabled on readback evidence (5A) |

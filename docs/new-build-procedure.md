# Bringing up a new NBA 2K27 build

Use this procedure when a game update changes the executable. Trace pins every game mapping to an exact build fingerprint, `TIMESTAMP:SIZEOFIMAGE` from the PE header. A new build is unsupported until each piece below is proven again. The procedure was worked out on `6AFF76E7:42B86000` (Nov 29–30, 2026) and reused on `6B0F74C0:40DB1000` (Dec 9, 2026), where the whole port, writes included, took one session.

Read [AGENTS.md](../AGENTS.md) first. Offline steps read only the on-disk executable. Live steps are read-only and need the game open in offline mode. Writes are never enabled from offline evidence alone.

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

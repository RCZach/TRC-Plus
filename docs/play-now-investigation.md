# Offline Play Now investigation

## Direct launch

The installed executable's PE build is `6AD2E48C:36532000`. Its four named
exports are `AmdPowerXpressRequestHighPerformance`, `D3D12SDKPath`,
`D3D12SDKVersion` and `NvOptimusEnablement`.
`GetCommandLineW` and `CommandLineToArgvW` are present in the import names.
An on-disk ASCII and UTF-16LE search for `-playnow`, `-quickgame`,
`-quickplay`, `-roster`, `-hometeam` and `-awayteam` found only
unrelated score field names and diagnostic text. This was a literal
search. The command-line parser and its accepted arguments remain unresolved.

`playnow_tempdata.vcc` appears near `PLAYNOW_MINIROSTER::Populate` and
`PlayNow_TempData_SetupTeamsForMatch`. `playnow.vcc` appears near
`PlayNow_ResetDefaultRoster`. The last-selected-teams key sits with
other saved-selection keys. These are consistent with internal state.
Neither VCC name appeared in the installed archive manifest or as a loose
file in the inspected installation data directory. The manifest does
list Play Now landing, game start, loading and team selection assets.
The inspected Quick Game and team options records have a `VCZ` wrapper
and an embedded ZIP-style header. A standard ZIP reader could not open the
records as supplied. Their decoded contents and runtime consumers remain
unverified. No external matchup or roster input was established.

Two more specific main-menu leads were decoded offline from archive `0M`
using the installed Oodle library. The ZIP inside each VCZ record contained
one stored member, `NBAMainMenu_PlayNow_GameStart.VCUIELEMENT` (894 bytes)
or `NBAMainMenu_PlayNow_GameStartDummyNav.VCUIELEMENT` (902 bytes).
Their printable ASCII fields included `rootName`, `Group`, `stateList`,
`flags` and `totalElements`. Neither member exposed a readable command,
roster filename input, or home/away arguments. These particular names
identify UI elements. How the game activates them remains unresolved.

The executable also contains `scriptCommandLineArgs` among cloth-tool
options, `CommandlineSwitches` among engine configuration fields, and
`DemoModeNumGamesPlayed` among user profile fields. Inspection of their
neighboring strings found no syntax for submitting an offline matchup.

### Startup and idle checks

Two native game-window captures 87 seconds apart showed News selected on
the main menu. The background animation advanced. Neither capture showed
the team introductions. No game input was sent between captures. This
sample only covers the observed interval and tab.

On-disk inspection of functions calling the imported `GetCommandLineA`
identified references to graphics setup, shader compilation and
`VideoSettings.cfg`. The local video configuration contained no matching
roster, team, matchup or Play Now settings. This check did not resolve
all indirect or wide-character command-line handling.

The installed Steam SDK DLL exports launch-command and launch-query
functions. The game executable contains a Steam rich-presence join
callback type. Neither establishes an offline matchup handler. The
helper `mod.exe` contains a usage example with IFF asset filenames.
The automation functions found under `TKWORLD` name world locations,
activities and courts. None of those findings supplied a runnable
command with a local roster and two teams.

A static check of direct call and jump references to the routine containing
`PlayNow_TempData_SetupTeamsForMatch` found four candidate caller functions.
Two referenced identifiable Play Now Online paths, the pregame readiness
handler and a Sony tournament start handler. The other two had no readable
names in this check. The offline team-selection initializer referenced
`teamselect.vcc` and `PLAYNOW`. The connection between the offline Start
Game action and the matchup setup routine remains unverified.

## Trace capabilities

| Area | Existing support | Missing evidence |
| --- | --- | --- |
| Player values | Import a local TRC export and merge uniquely matched players into the loaded workspace. Supported mapped values can go through opt-in, reviewed, build-validated writes. | Persistence from a Play Now roster load into a match. |
| Team membership | Local JSON assignments and validated live membership reads. | Live team assignment and paired membership updates. |
| Starting order | Quick Play shows five position slots. Trace supports individual position and Forced Non-Starter values. | Trace writes for the five explicit lineup slots. Membership list order alone does not establish starter order. |
| Rotation | Exact-build read-only minutes. A prior roster matched the main rotation list, with a discrepancy in the separate timeline. | Rotation writes and match behavior. |

## Normal menu prototype

The initial prototype used native Windows input with one action per inspected
screenshot. Click targets were taken from the game window's current screenshot.
The observed route was main menu → Play Now → Enter Mode → Quick Play →
Enter Quick Play → team selection. Wait for the team screen to show both team
categories and five position slots. Team selection exposes Load Roster, whose
picker lists Official 2K Roster, User-Created Roster and Injury-Free Roster.
Advance from team selection opens a separate screen with Start Game, Edit
Lineups and Edit Uniforms.

The first Quick Play entry showed Chicago at Philadelphia. Explicitly
selecting Official 2K Roster returned to team selection with Milwaukee at
Philadelphia. Philadelphia showed the same five on both screens
(Maxey, Edgecombe, Brown, James and Embiid). The official picker label
alone did not prove a pristine roster was loaded. The comparison establishes
that team selection can change after a roster load, so a launcher must verify
the selected teams and five position slots after loading.

The Bucks–76ers baseline passed the loading animation and reached on-court
play. Windows intermittently showed Not Responding during loading, and
the match continued without a second Start Game input. Escape and Enter
did not open the in-game pause menu with the controller assigned to the
home side. The user returned the game to the main menu.

## Local custom roster

Quick Play → Load Roster → User-Created Roster opens the 2K Share browser.
On this screen, clicking the R1 glyph advanced from Hot to New, then from
New to My Files. Clicking the My Files tab label did not switch tabs in
this session. The picker displayed both a local and a published entry
named `TRC BETA`. Selecting the row marked Local loaded the existing save
without opening Create a Roster. The picker also displayed public listings
on this machine. Operation with network access disconnected was not tested.
The matchup itself used local Quick Play.

| Slot | Milwaukee | Philadelphia before load | Philadelphia after local load |
| --- | --- | --- | --- |
| PG | Ryan Rollins | Tyrese Maxey | Mofe Michaels |
| SG | Tyler Herro | V.J. Edgecombe | Big Chunky |
| SF | Kyle Kuzma | Jaylen Brown | Gekyume Tupanga |
| PF | Jaime Jaquez Jr. | LeBron James | Kelly Jordan |
| C | Myles Turner | Joel Embiid | Dragule D.Misawa |

The Milwaukee column records the lineup after the local load. Before load,
Brayden Burries was PG and Jericho Sims was PF.

Backing out to the Play Now landing screen and re-entering Quick Play
restored both baseline starting fives while retaining Milwaukee and
Philadelphia as the selected teams. The reset is observable across that
round trip. The exact call or point within the transition remains
unverified. Reloading the local save restored the custom fives.

Advance followed by Edit Lineups showed all five Philadelphia custom
starters in the same order. No edit was made to the saved roster. Left-click
on Back or Advance, numpad 3 and Escape did not dismiss Edit Lineups with
the controller assigned to Philadelphia. Right-click on Back returned to
the pregame action menu.

The Windows accessibility tree during the baseline load exposed only the
window chrome. The prototype used visual checks from a fresh screenshot
before each action. It ran through the existing normal menu controls in
the agent session. That run preceded the OCR prototype below.

For a launcher, require the expected menu label and current selection at
each transition. On My Files, require exactly one matching roster name
marked Local. Check away/home teams and all ten ordered slots after the
roster picker closes, then check the pregame action menu before issuing
Start Game once. Treat the loading animation and temporary
Not Responding title as intermediate states. Confirm the match on the
court rather than reporting success when Start Game accepts input.

The local `TRC BETA` game reached the opening jump ball and first-quarter
play without input after Start Game. Dragule D.Misawa was identified by
the on-court name label at center, Myles Turner by his jersey as he
reached for the jump ball, and Big Chunky and Tyler Herro by their jerseys
at the jump. The first possession showed Ryan Rollins's on-court label
and a running first-quarter clock at 7:58, MIL 0–PHI 0. All ten ordered
slots were checked on team selection. The opening screenshots did not
independently identify every starter. No Trace writes or game save edits
were performed, so player-value persistence after a Trace write, team
membership writes, explicit starter-slot writes and rotation writes
were outside the verified result.

## OCR launcher prototype

`scripts/play_now.ps1` turns the verified route into a local command.
It reads the foreground game window with Windows English OCR and checks
the expected menu before each click. On My Files, it requires one visible
match marked Local. It then checks both teams and all ten ordered
starter names. With `-StartGame`, it waits for the pregame action menu,
clicks Start Game once, and reports opening play only after reading a
decreasing first-quarter clock. Unrecognized screens and lineup
mismatches stop the script with an error.

Run from the repository with Windows PowerShell and NBA 2K27 in the
same English 1602 × 932 window layout used in the investigation.
Prepare a match JSON with this shape. Use team and player names as
shown on the Quick Play selection screen. Starter arrays run from PG
through C.

```json
{
  "roster": "TRC BETA",
  "away": {
    "team": "Milwaukee Bucks",
    "starters": ["Ryan Rollins", "Tyler Herro", "Kyle Kuzma", "Jaime Jaquez Jr.", "Myles Turner"]
  },
  "home": {
    "team": "Philadelphia 76ers",
    "starters": ["Mofe Michaels", "Big Chunky", "Gekyume Tupanga", "Kelly Jordan", "Dragule D.Misawa"]
  }
}
```

```powershell
powershell.exe -NoProfile -File scripts/play_now.ps1 -SelfTest
powershell.exe -NoProfile -File scripts/play_now.ps1 -MatchFile path/to/match.json -Verbose
powershell.exe -NoProfile -File scripts/play_now.ps1 -MatchFile path/to/match.json -StartGame -Verbose
```

After invoking a match run, bring the main menu forward with Play Now
selected during the five-second countdown. The default mode loads the
roster and stops on team selection. The start mode also starts the
match and watches the clock. Both modes require an existing local
roster and the intended teams already selected after the roster load.
An external caller can use the command's exit status and output without
integrating with a streaming service.

The OCR self-test passed with generated screen regions for menu text,
local and published duplicate names, ambiguous local names, ordered
starters, a wrong starter, and valid and invalid clock text. Live
screen recognition and input with this script remain unverified.
Starting the NBA 2K27 process, changing selected teams, and applying
player values or lineup settings remain outside the prototype.

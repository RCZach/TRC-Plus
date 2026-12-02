# Supplied NBA 2K27 Signature menu screenshots

These observations describe the user-supplied menu screenshots in this mapping
session. No game process access was used. The player's name and executable
fingerprint are not visible, so displayed selections are not paired with IDs
or saved as player-specific numeric observations. The exact-build native field
and enum proofs remain in `config/signature_values_2k27.json`.

## Corrections established by the menus

Go-To Dunk Package and Crossover Combos are still displayed in 2K27. Earlier
descriptions that treated all seven unmatched export keys as renamed/removed
game controls were too broad: some are simply different names in Trace.

| Export/menu name | Existing canonical Trace field | Basis |
| --- | --- | --- |
| Go-To Dunk Package | Dunk Package 1 | Displayed first, followed by Dunk Package 2, 3, 4, 5; native first-slot reflection and enum binding already established |
| Crossover Combos | Iso Cross Combo | Displayed combo control, distinct from the separately displayed Hesitation Cross Combo and Double Cross Combo; native IsoCrossCombo binding already established |
| Regular Breakdown Combos (export) | Breakdown Combos | Compatibility name for the regular breakdown control; current menu separately labels Moving Breakdown Combos |

These are field-name translations only. They do not copy old offsets, ordinal
IDs, or another field's name dictionary. Conflicting alias/canonical values in
one document are rejected. Import sources are canonicalized before merging so
their intended first-slot changes replace the loaded first-slot value, rather
than becoming an unrelated extra key. Other dunk slots remain independent.

## Other observed labels accepted as aliases

Lower/Base, Upper Release 1, Upper Release 2, Animation Blending, NBA Jumpball
Ritual, Crossover Escape, Between the Legs Escape, Behind the Back Escape,
Misdirection Hesitation, Misdirection Crossover, Misdirection Behind Back,
Hesitation Cross Combo, Double Cross Combo, Moving Behind the Back Launch,
Moving Cross Spin, In and Out, Moving Lateral Hesitation, Moving Stepback
Cross, and Moving LateralStepback now translate to their existing canonical
Trace fields. Spelling/case/spacing normalization does not change field layouts.

## Unresolved controls and conversion choices

- **Aggressive Breakdown Combos:** not displayed under that exact name in
  these screenshots. Moving Breakdown Combos is a separate control, but its
  existence does not establish equivalence. No automatic translation is made.
- **Escape Moves:** several escape controls are displayed: Hesitation,
  Crossover, Between the Legs, and Behind the Back. The old single category is
  not broadcast to these controls or arbitrarily assigned to one of them.
- **Dunk Emotion:** the menu explicitly displays Intense. Its native packed
  flag and Intense/Calm interpretation still require independent confirmation;
  the screenshot alone does not establish a numeric ID or bit polarity.
- **Post Spin Shot:** the supplied Post Game screen shows Post Fade, Post Hook,
  Post Hop Shot and Post Go-To Shot. No automatic substitution is made for the
  older Post Spin Shot category.

The screenshots also show Motion Style=Base, Chew Gum=Off, and a mixture of
Basic/Default Small/Big/None selections in other fields. These are readable
labels only, not new numeric observations. No ID is inferred from list order.

## Coverage after these translations

An offline check of the same 32-player export now resolves 484 of 555 Signature
requests, up from 439. The 45 additional matches are 17 first-slot dunks, all
15 crossover-combo requests, and 13 regular breakdown requests. The first-slot
Takeover Dunk Package label and Breakdown Combos: Kemba Walker still lack
qualified name mappings. The remaining 71 requests are inventoried in
[animation-sync-gaps.md](animation-sync-gaps.md).

## Signature: Misc menu recording (2026-12-01, build 6AFF76E7:42B86000)

Source: a user screen recording of Roster Creator → Edit NBA Player → Signature Editor → **Signature: Misc**
(Motion Style, Pre-Game 1, Pre-Game 2, NBA Jumpball Ritual, Dunk Emotion, Chew Gum). Frames were
sampled every 0.1 s and the highlighted choice was cropped and deduplicated.

- **The menus are alphabetical, not native order.** Position cannot pair a name with an ID.
- **Pre-Game 1/2** (`SIG_PREGAME_INTRO`, 153 native values): 140 names were captured. None equals a native
  symbol (for example `GEN_BACKFLIP2`, `JBRUNSON_INTRO`, `GEN_STANCH_WAX`), so none is enabled. "Welcome To The
  Land" 3, 5, 7, 8, and 9 did not appear; entries may have been skipped while scrolling or hidden by the menu.
- **NBA Jumpball Ritual** (`SIG_JUMPBALL_STAND`, 31 values): all 31 names were captured. None and the 10 player
  names equal native symbols and are now catalog labels. The 20 generic names correspond to `TIP_INTRO_V01`–`V20`
  in an unknown order and remain unlabeled.
- **Dunk Emotion** is on this page (values seen: Intense, Normal) but has no Trace mapping.
- Ambient Package 1–3, Free Fall Style, and the two Emote fields are not on any Roster Creator page.
- To pair the rest, read the stored ID while stepping through a menu. Use **Learn name** or a read-only poll
  of the player record while the user steps one choice at a time, if Roster Creator writes on each step.
  Pair positions only from observed IDs, never from symbol similarity.

### SIG_PREGAME_INTRO menu order as displayed

None, A True King, Ankle Breaker, Backflip Elevated, Backflip Grounded, Backhand Chest Bump, Ballistic Kicks, Boxing Exercise, Boxing Match, Brow And Mustache, Brunson Warmup, Bump And Jump, Bunny Hop, Business Trip 1, Business Trip 2, Cabbage Patch, Championship Belt, Check Me Out, Chicago Son, Chicken Dance, Chop, Chop, Dash Of Salt, Disco Fever, Do It For Rocco, Don't Leave Me, Dunk On You, Excited High Fives, Finish High, Flex And Point, Foot Grab, Foot Lock, Gametime 1, Gametime 2, Get Hip, Gone Fishing, Hand Stand, High Low, Hit Dem Folks 1, Hit Dem Folks 2, Hit Em With The Shoulders, Home Run Hit, Hype Crowd - Chest Pump, Hype Crowd - I Can't Hear You, Hype Crowd - Let's Hear It, Hype Crowd - Louder, Hype Crowd - Our House, Hype Crowd - Rally, I Can't Hear You, In Deuce We Trust, Inspect Ball 1, Inspect Ball 2, Jackpot, Jokic Warmup, Just Hanging 1, Just Hanging 2, Karate Time, Kickoff, Kneel And Focus, LeBron's Powder Toss, Left Hanging, Left Hanging Again, Love You Bro, Mayor Of Wade County, Moving On Up, Mr. Triple Double, Multiple Dabs, On Camera, One Two Three Shake, Pattycake Shake, Point To Sky 1, Point To Sky 2, Prep For Paolo, Proper One Hand Shake, Proper Two Hand Shake, Punching Bag, Push Ups, Rim Hang - Flex, Rim Hang - Swing Out, Rim Hang - Tap, Rock Paper Scissors, Rock With Me 1, Rock With Me 2, Rocket Run 1, Rocket Run 2, Salute, Shake Up, Shove Off, Show Me Your Moves, Snap Dance, Socially Awkward, Son Of The 6, Speed Of Light, Splash Brother Sprint, Spread Your Wings, Stanchion - Beat It, Stanchion - Focus, Stanchion - Head Bang, Stanchion - Lean Back, Stanchion - Punch Bag, Stanchion - Punch Kick, Stanchion - Punch Out 1, Stanchion - Punch Out 2, Stanchion - Wax On, Sticky Fingers, Superhero, Take A Bow, The Big German, The Big Ticket 1, The Big Ticket 2, The Big Tiny Handshake, The Greek Freak, The Process, The Revival, The Robot, The Salsa, The Wheelbarrow, They Can't See Us, Thrice And Dab, Thrice And Pray, Touchdown Pass, Trust My Buddy, Twice And Fight, Two Front Two Back, Uncross Arms, Wavy, Welcome To The Land 1, Welcome To The Land 10, Welcome To The Land 2, Welcome To The Land 4, Welcome To The Land 6, West Coast Walkin', Windmill Armbar, With Ball - Around Back, With Ball - Baseball, With Ball - Bowling, With Ball - Dance, With Ball - Football, With Ball - Hit Head, With Ball - Scratch, With Ball - Weigh It

### SIG_JUMPBALL_STAND menu order as displayed

None, Jalen Brunson, Kobe Bryant, Stephen Curry, Kevin Garnett, James Harden, Kyrie Irving, DeAndre Jordan, Dirk Nowitzki, Victor Wembanyama, Russell Westbrook, 360 Spin, Arms Behind, Calf Stretch, Cooking, Cross Arms, Focus, Hand Sign, Hands On Knees, Hops, Jersey Point, Jumping Jacks, Jumps, Point, Push-Ups, Rally Crowd, Shoe Scratch, Shoe Wipe, Stretch Arms, Swing Arms, Warm Hands

## Live ID capture (2026-12-01, build 6AFF76E7:42B86000, user-approved, read only)

Roster Creator edits a working copy of the player record, not the roster table, while the editor is open.
A user-approved read-only search of committed private memory found 22 copies of Tyrese Maxey's record.
Polling them while the user stepped one choice per second showed one working copy whose Pre-Game 1 or
Jumpball value changed on every press (at least 0.96 s apart). No other copy changed.

- **NBA Jumpball Ritual:** all 31 menu positions paired with IDs. The 11 names that equal native symbols
  landed exactly on those symbols, which validates the alignment. All 31 are catalog labels.
- **Pre-Game 1/2:** the full in-game cycle has 151 IDs (the enum has 153).
  The transcription from the first video has only 140 names. Positions 0–39 (None … Hit Em With The
  Shoulders) align with unique anchors (Backflip, Brunson Warmup = `JBRUNSON_INTRO`, Foot Grab/Lock, Hit Dem
  Folks V1/V2), so those 40 are catalog labels. After that, the six `GEN_HYPECROWD_*` IDs sit one position
  after the six "Hype Crowd" names, so a name is missing near Home Run Hit and 11 names are missing in total.
  A slow, complete recording of the menu pairs the rest by position with the IDs below.
- IDs 14 (`CURRY_RUNS`) and 24 (`ANTETOKOUNMPO_LOOSEN_UP_V2`) never appear in the menu cycle; Roster Creator does not offer them.

### Pre-Game 1 IDs in menu order, starting at None

0, 57, 129, 93, 92, 82, 78, 130, 131, 69, 5, 132, 133, 25, 20, 134, 94, 51, 15, 95, 33, 58, 50, 12, 49, 96, 73, 36, 71, 135, 136, 26, 28, 97, 137, 105, 72, 17, 18, 19, 16, 98, 107, 110, 106, 109, 111, 108, 99, 61, 2, 3, 8, 35, 4, 65, 66, 68, 77, 138, 100, 9, 139, 140, 76, 11, 84, 60, 74, 141, 87, 79, 21, 22, 27, 29, 63, 1, 80, 81, 142, 101, 143, 144, 145, 83, 42, 53, 54, 64, 34, 146, 147, 7, 149, 40, 75, 56, 59, 55, 113, 116, 112, 119, 118, 117, 114, 115, 120, 13, 148, 102, 10, 6, 67, 41, 23, 62, 70, 103, 104, 150, 39, 85, 86, 151, 152, 88, 89, 90, 37, 43, 30, 44, 45, 46, 47, 48, 38, 31, 32, 52, 91, 122, 124, 123, 121, 125, 126, 127, 128

### Pre-Game resolved (2026-12-01)

The first video's deduplication merged names differing only in a final digit. The user then read out the gaps:
Inspect Ball 3, Just Hanging 3, Point To Sky 3–5, and Welcome To The Land 3, 5, 7, 8, 9 (the group runs 1, 10, 2–9).
A frame check found the 11th: Hit Dem Folks 3. That corrected the earlier provisional label: "Hit Em With The
Shoulders" is `CJMCCOLLUM_SWINGARMS`, not `RWESTBROOK_HITDEMFOLK_V3`. The complete 151-name menu, paired by position
with the captured ID cycle, agrees with all 29 independent symbol anchors checked across the list, so all 151 are
catalog labels. Full menu order:

None, A True King, Ankle Breaker, Backflip Elevated, Backflip Grounded, Backhand Chest Bump, Ballistic Kicks, Boxing Exercise, Boxing Match, Brow And Mustache, Brunson Warmup, Bump And Jump, Bunny Hop, Business Trip 1, Business Trip 2, Cabbage Patch, Championship Belt, Check Me Out, Chicago Son, Chicken Dance, Chop, Chop, Dash Of Salt, Disco Fever, Do It For Rocco, Don't Leave Me, Dunk On You, Excited High Fives, Finish High, Flex And Point, Foot Grab, Foot Lock, Gametime 1, Gametime 2, Get Hip, Gone Fishing, Hand Stand, High Low, Hit Dem Folks 1, Hit Dem Folks 2, Hit Dem Folks 3, Hit Em With The Shoulders, Home Run Hit, Hype Crowd - Chest Pump, Hype Crowd - I Can't Hear You, Hype Crowd - Let's Hear It, Hype Crowd - Louder, Hype Crowd - Our House, Hype Crowd - Rally, I Can't Hear You, In Deuce We Trust, Inspect Ball 1, Inspect Ball 2, Inspect Ball 3, Jackpot, Jokic Warmup, Just Hanging 1, Just Hanging 2, Just Hanging 3, Karate Time, Kickoff, Kneel And Focus, LeBron's Powder Toss, Left Hanging, Left Hanging Again, Love You Bro, Mayor Of Wade County, Moving On Up, Mr. Triple Double, Multiple Dabs, On Camera, One Two Three Shake, Pattycake Shake, Point To Sky 1, Point To Sky 2, Point To Sky 3, Point To Sky 4, Point To Sky 5, Prep For Paolo, Proper One Hand Shake, Proper Two Hand Shake, Punching Bag, Push Ups, Rim Hang - Flex, Rim Hang - Swing Out, Rim Hang - Tap, Rock Paper Scissors, Rock With Me 1, Rock With Me 2, Rocket Run 1, Rocket Run 2, Salute, Shake Up, Shove Off, Show Me Your Moves, Snap Dance, Socially Awkward, Son Of The 6, Speed Of Light, Splash Brother Sprint, Spread Your Wings, Stanchion - Beat It, Stanchion - Focus, Stanchion - Head Bang, Stanchion - Lean Back, Stanchion - Punch Bag, Stanchion - Punch Kick, Stanchion - Punch Out 1, Stanchion - Punch Out 2, Stanchion - Wax On, Sticky Fingers, Superhero, Take A Bow, The Big German, The Big Ticket 1, The Big Ticket 2, The Big Tiny Handshake, The Greek Freak, The Process, The Revival, The Robot, The Salsa, The Wheelbarrow, They Can't See Us, Thrice And Dab, Thrice And Pray, Touchdown Pass, Trust My Buddy, Twice And Fight, Two Front Two Back, Uncross Arms, Wavy, Welcome To The Land 1, Welcome To The Land 10, Welcome To The Land 2, Welcome To The Land 3, Welcome To The Land 4, Welcome To The Land 5, Welcome To The Land 6, Welcome To The Land 7, Welcome To The Land 8, Welcome To The Land 9, West Coast Walkin', Windmill Armbar, With Ball - Around Back, With Ball - Baseball, With Ball - Bowling, With Ball - Dance, With Ball - Football, With Ball - Hit Head, With Ball - Scratch, With Ball - Weigh It

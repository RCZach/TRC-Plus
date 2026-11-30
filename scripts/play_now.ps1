# Windows PowerShell 5.1. Uses Windows OCR and ordinary mouse input.
[CmdletBinding(DefaultParameterSetName = 'Match')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Match')]
    [string] $MatchFile,
    [Parameter(ParameterSetName = 'Match')]
    [switch] $StartGame,
    [Parameter(Mandatory, ParameterSetName = 'Test')]
    [switch] $SelfTest
)

$ErrorActionPreference = 'Stop'
if ($PSVersionTable.PSEdition -ne 'Desktop') {
    throw 'Run with Windows PowerShell (powershell.exe).'
}

Add-Type -AssemblyName System.Drawing, System.Runtime.WindowsRuntime
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class PlayNowWindow {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    public struct Point { public int X, Y; }
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr window, int attribute, out Rect rect, int size);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr window, uint flags);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
}
'@

$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$language = [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime]::new('en-US')
$ocr = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]::TryCreateFromLanguage($language)
if (-not $ocr) { throw 'Windows English (United States) OCR is unavailable.' }
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and
        $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name.StartsWith('IAsyncOperation') } |
    Select-Object -First 1
if (-not $asTask) { throw 'Windows OCR async support is unavailable.' }

function Wait-WinRt($Operation, [type] $ResultType) {
    $task = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    if (-not $task.Wait(5000)) { throw 'Windows OCR timed out.' }
    $task.Result
}

function Read-Region($Frame, [int] $X, [int] $Y, [int] $Width, [int] $Height) {
    $crop = [Drawing.Bitmap]::new($Width * 2, $Height * 2)
    $graphics = [Drawing.Graphics]::FromImage($crop)
    $stream = [IO.MemoryStream]::new()
    try {
        $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.DrawImage($Frame, [Drawing.Rectangle]::new(0, 0, $crop.Width, $crop.Height),
            [Drawing.Rectangle]::new($X, $Y, $Width, $Height), [Drawing.GraphicsUnit]::Pixel)
        $crop.Save($stream, [Drawing.Imaging.ImageFormat]::Png)
        $stream.Position = 0
        $randomAccess = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
        try {
            $operation = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($randomAccess)
            $decoder = Wait-WinRt $operation ([Windows.Graphics.Imaging.BitmapDecoder])
            $bitmap = Wait-WinRt ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
            try {
                (Wait-WinRt ($ocr.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])).Text
            } finally { $bitmap.Dispose() }
        } finally { $randomAccess.Dispose() }
    } finally {
        $stream.Dispose()
        $graphics.Dispose()
        $crop.Dispose()
    }
}

function Normalize([string] $Value) {
    $Value.ToLowerInvariant() -replace '[^\p{L}\p{Nd}]', ''
}

function Region-Is($Frame, $Region, [string] $Expected) {
    (Normalize (Read-Region $Frame @Region)) -ceq (Normalize $Expected)
}

function Find-LocalRoster($Frame, $Rows, [string] $Expected) {
    $matchingRows = @(foreach ($y in $Rows) {
        if (Region-Is $Frame @(80, $y, 240, 40) $Expected) {
            $owner = Read-Region $Frame 322 $y 250 40
            if ($owner -match '\(\s*Local\s*\)\s*$') { $y + 20 }
        }
    })
    if ($matchingRows.Count -ne 1) {
        throw "Expected one visible local roster named '$Expected', found $($matchingRows.Count)."
    }
    $matchingRows[0]
}

function Confirm-Lineup($Frame, $Match) {
    foreach ($side in @('away', 'home')) {
        $teamX, $playerX = if ($side -eq 'away') { 414, 526 } else { 910, 958 }
        $team = $Match.$side
        if (-not (Region-Is $Frame @($teamX, 118, 325, 50) $team.team)) {
            throw "Could not verify the $side team '$($team.team)' on team selection."
        }
        for ($i = 0; $i -lt 5; $i++) {
            $observed = Read-Region $Frame $playerX (279 + 74 * $i) 124 59
            $expected = $team.starters[$i]
            if ((Normalize $observed) -cne (Normalize $expected)) {
                throw "Could not verify $side starter slot $($i + 1). Expected '$expected', read '$observed'."
            }
        }
    }
    $true
}

function Read-ClockSeconds([string] $Clock, [string] $Quarter) {
    if ((Normalize $Quarter) -ceq '1st' -and $Clock -match '^\s*(\d{1,2})\s*:\s*([0-5]\d)\s*$') {
        60 * [int] $Matches[1] + [int] $Matches[2]
    }
}

if ($SelfTest) {
    $fixture = [Drawing.Bitmap]::new(570, 240)
    $graphics = [Drawing.Graphics]::FromImage($fixture)
    $font = [Drawing.Font]::new('Arial', 19)
    try {
        $graphics.Clear([Drawing.Color]::White)
        $graphics.DrawString('Start Game', $font, [Drawing.Brushes]::Black, 20, 0)
        foreach ($row in @(62, 120, 180)) {
            $graphics.DrawString('TRC BETA', $font, [Drawing.Brushes]::Black, 82, $row)
        }
        $graphics.DrawString('Owner (Local)', $font, [Drawing.Brushes]::Black, 324, 62)
        $graphics.DrawString('Owner', $font, [Drawing.Brushes]::Black, 324, 120)
        $graphics.DrawString('Owner (Local)', $font, [Drawing.Brushes]::Black, 324, 180)
        if (-not (Region-Is $fixture @(10, 0, 180, 44) 'Start Game') -or
            (Region-Is $fixture @(10, 0, 180, 44) 'Play Now Online')) { throw 'Screen text check failed.' }
        if ((Find-LocalRoster $fixture @(60, 118) 'TRC BETA') -ne 80) { throw 'Local row check failed.' }
        try {
            $null = Find-LocalRoster $fixture @(60, 118, 178) 'TRC BETA'
            throw 'Duplicate local row was accepted.'
        } catch {
            if ($_.Exception.Message -notmatch 'found 2\.$') { throw }
        }
        if ((Read-ClockSeconds '7:58' '1st') -ne 478 -or
            $null -ne (Read-ClockSeconds '7:58' '2nd') -or
            $null -ne (Read-ClockSeconds '7:88' '1st')) { throw 'Game clock check failed.' }
        Write-Output 'Windows OCR, local roster guards and game clock parser passed.'
    } finally {
        $font.Dispose()
        $graphics.Dispose()
        $fixture.Dispose()
    }
    $fixture = [Drawing.Bitmap]::new(1602, 932)
    $graphics = [Drawing.Graphics]::FromImage($fixture)
    $graphics.TextRenderingHint = [Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $font = [Drawing.Font]::new('Arial', 14)
    $sample = @{
        away = @{ team = 'Visitor Team'; starters = @('Adam One', 'Brian Two', 'Chris Three', 'David Four', 'Eric Five') }
        home = @{ team = 'Home Team'; starters = @('Fred Six', 'Greg Seven', 'Hugo Eight', 'Ivan Nine', 'John Ten') }
    }
    try {
        $graphics.Clear([Drawing.Color]::White)
        $graphics.DrawString($sample.away.team, $font, [Drawing.Brushes]::Black, 420, 124)
        $graphics.DrawString($sample.home.team, $font, [Drawing.Brushes]::Black, 920, 124)
        for ($i = 0; $i -lt 5; $i++) {
            foreach ($side in @('away', 'home')) {
                $x = if ($side -eq 'away') { 530 } else { 962 }
                $name = $sample.$side.starters[$i] -replace ' ', "`n"
                $graphics.DrawString($name, $font, [Drawing.Brushes]::Black, $x, (282 + 74 * $i))
            }
        }
        $null = Confirm-Lineup $fixture $sample
        $sample.home.starters[4] = 'Wrong Player'
        try {
            $null = Confirm-Lineup $fixture $sample
            throw 'Incorrect starting lineup was accepted.'
        } catch {
            if ($_.Exception.Message -notmatch 'home starter slot 5') { throw }
        }
        Write-Output 'Ordered lineup verification passed.'
    } finally {
        $font.Dispose()
        $graphics.Dispose()
        $fixture.Dispose()
    }
    return
}

$match = Get-Content -Raw -LiteralPath $MatchFile | ConvertFrom-Json
if (-not (Normalize $match.roster)) { throw 'Specify the local roster name.' }
foreach ($side in @('away', 'home')) {
    $team = $match.$side
    $names = @($team.starters | ForEach-Object { Normalize $_ })
    if (-not (Normalize $team.team) -or $names.Count -ne 5 -or $names -contains '' -or
        @($names | Select-Object -Unique).Count -ne 5) {
        throw "Specify the $side team and five distinct starters in PG, SG, SF, PF, C order."
    }
}

Write-Host 'Focus NBA 2K27 on the main menu with Play Now selected. Starting in five seconds.'
Start-Sleep -Seconds 5
$null = [PlayNowWindow]::SetProcessDPIAware()
$gameWindow = [PlayNowWindow]::GetForegroundWindow()
[uint32] $gameProcessId = 0
$null = [PlayNowWindow]::GetWindowThreadProcessId($gameWindow, [ref] $gameProcessId)
if (-not $gameProcessId -or (Get-Process -Id $gameProcessId).ProcessName -ne 'NBA2K27') {
    throw 'NBA 2K27 must be in the foreground before the countdown ends.'
}

function Get-GameRect {
    $rect = New-Object PlayNowWindow+Rect
    if ([PlayNowWindow]::GetForegroundWindow() -ne $gameWindow -or
        [PlayNowWindow]::DwmGetWindowAttribute($gameWindow, 9, [ref] $rect, 16) -ne 0) {
        throw 'Could not read the foreground NBA 2K27 window bounds.'
    }
    if ($rect.Right - $rect.Left -ne 1602 -or $rect.Bottom - $rect.Top -ne 932) {
        throw 'This prototype requires the observed 1602 x 932 game window, including its title bar.'
    }
    $rect
}

function Get-Frame($Rect) {
    $image = [Drawing.Bitmap]::new(1602, 932)
    $graphics = [Drawing.Graphics]::FromImage($image)
    try {
        $graphics.CopyFromScreen($Rect.Left, $Rect.Top, 0, 0, $image.Size)
    } catch {
        $image.Dispose()
        throw
    } finally { $graphics.Dispose() }
    $image
}

function Invoke-Step([string] $Description, [scriptblock] $Check, [int] $X = -1, [int] $Y = -1) {
    $timeout = [Diagnostics.Stopwatch]::StartNew()
    while ($timeout.Elapsed.TotalSeconds -lt 15) {
        $before = Get-GameRect
        $frame = Get-Frame $before
        try { $verified = & $Check $frame } finally { $frame.Dispose() }
        if ($verified) {
            if ($X -lt 0) { return }
            $after = Get-GameRect
            if ($before.Left -ne $after.Left -or $before.Top -ne $after.Top) {
                throw 'Game window moved during verification.'
            }
            $point = New-Object PlayNowWindow+Point
            $point.X = $after.Left + $X
            $point.Y = $after.Top + $(if ($Y -ge 0) { $Y } else { [int] $verified })
            if ([PlayNowWindow]::GetAncestor([PlayNowWindow]::WindowFromPoint($point), 2) -ne $gameWindow -or
                -not [PlayNowWindow]::SetCursorPos($point.X, $point.Y)) {
                throw 'The verified click target is unavailable.'
            }
            $null = Get-GameRect
            [PlayNowWindow]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
            Start-Sleep -Milliseconds 60
            [PlayNowWindow]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
            Write-Verbose $Description
            Start-Sleep -Milliseconds 650
            return
        }
        Start-Sleep -Milliseconds 350
    }
    throw "No verified screen for '$Description'."
}

function Test-TeamSelection($Frame) {
    (Region-Is $Frame @(272, 852, 110, 31) 'Load Roster') -and
    (Region-Is $Frame @(416, 852, 83, 31) 'Advance')
}

function Test-Tab($Frame, $X, [string] $Label) {
    $color = $Frame.GetPixel($X + 9, 290)
    $color.R -gt 140 -and $color.G -gt 140 -and $color.B -lt 110 -and
        (Region-Is $Frame @($X, 282, 113, 44) $Label)
}

function Wait-ForOpeningPlay {
    $timeout = [Diagnostics.Stopwatch]::StartNew()
    $previousSeconds = $null
    while ($timeout.Elapsed.TotalSeconds -lt 180) {
        $frame = Get-Frame (Get-GameRect)
        try {
            $quarter = Read-Region $frame 757 887 40 23
            $clock = Read-Region $frame 763 850 75 33
            $seconds = Read-ClockSeconds $clock $quarter
        } finally { $frame.Dispose() }
        if ($null -ne $seconds -and $null -ne $previousSeconds -and $seconds -lt $previousSeconds) {
            Write-Output "Opening play confirmed by the advancing first-quarter scoreboard clock ($clock)."
            return
        }
        $previousSeconds = $seconds
        Start-Sleep -Milliseconds 900
    }
    throw 'Start Game was clicked, but first-quarter play could not be confirmed. No second launch was attempted.'
}

Invoke-Step 'Enter Play Now' {
    param($f)
    (Region-Is $f @(194, 365, 275, 57) 'Play Now') -and
    (Region-Is $f @(244, 595, 117, 29) 'Enter Mode')
} 287 610
Invoke-Step 'Enter Quick Play' {
    param($f)
    (Region-Is $f @(553, 360, 310, 67) 'Quick Play') -and
    (Region-Is $f @(610, 594, 177, 31) 'Enter Quick Play')
} 594 608
Invoke-Step 'Open Load Roster' { param($f) Test-TeamSelection $f } 315 868
Invoke-Step 'Open User-Created Roster' {
    param($f)
    (Region-Is $f @(202, 174, 426, 67) 'Roster Picker') -and
    (Region-Is $f @(608, 284, 391, 58) 'User-Created Roster')
} 801 360
Invoke-Step 'Switch Hot to New' { param($f) Test-Tab $f 201 'Hot' } 135 304
Invoke-Step 'Switch New to My Files' { param($f) Test-Tab $f 376 'New' } 135 304
Invoke-Step 'Load the local roster' {
    param($f)
    $color = $f.GetPixel(565, 290)
    if ($color.R -gt 140 -and $color.G -gt 140 -and $color.B -lt 110 -and
        (Region-Is $f @(554, 282, 163, 44) 'My Files')) {
        Find-LocalRoster $f @(402, 458, 514, 570, 626, 682, 738, 794) $match.roster
    }
} 135
Invoke-Step 'Verify teams and ordered starters' {
    param($f)
    if (Test-TeamSelection $f) { Confirm-Lineup $f $match }
} $(if ($StartGame) { 448 } else { -1 }) 868

if ($StartGame) {
    Invoke-Step 'Start Game' {
        param($f)
        (Region-Is $f @(840, 166, 330, 47) 'Start Game') -and
        (Region-Is $f @(840, 228, 330, 47) 'Edit Lineups') -and
        (Region-Is $f @(840, 290, 330, 47) 'Edit Uniforms')
    } 1006 190
    Write-Verbose 'Start Game clicked. Waiting for first-quarter play.'
    Wait-ForOpeningPlay
} else {
    Write-Output 'Local roster and both starting fives verified. Stopped on team selection.'
}

# Produce the evaluation dumps. Crashes go through WER LocalDumps, the way a user's
# crash reaches them; hangs are dumped from outside by cdb, the way someone dumps a
# frozen process. Writes dumps\<arch>-<scenario>[-<threads>]-<mini|full>.dmp
param([string]$Root = (Resolve-Path .).Path)
$ErrorActionPreference = 'Continue'
$dumps = Join-Path $Root 'dumps'
New-Item -ItemType Directory -Force $dumps, (Join-Path $Root 'wer') | Out-Null

$cdb = @(
    'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe',
    "$env:LOCALAPPDATA\Microsoft\WindowsApps\cdbX64.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
"cdb: $cdb"

$werKey = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\scenarios.exe'
New-Item -Force $werKey | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting' -Name DontShowUI -Value 1 -Type DWord
Start-Service WerSvc -ErrorAction SilentlyContinue
"WerSvc: $((Get-Service WerSvc).Status)"

function Invoke-Crash($arch, $scenario, $kind) {
    $exe = Join-Path $Root "out\$arch\scenarios.exe"
    $tmp = Join-Path $Root "wer\$arch-$scenario-$kind"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    Set-ItemProperty $werKey -Name DumpFolder -Value $tmp -Type ExpandString
    Set-ItemProperty $werKey -Name DumpType -Value ($(if ($kind -eq 'full') { 2 } else { 1 })) -Type DWord
    Set-ItemProperty $werKey -Name DumpCount -Value 5 -Type DWord
    $p = Start-Process $exe -ArgumentList $scenario -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(60000)) { "  $scenario did not crash in 60 s"; $p.Kill() }
    "  exit 0x{0:x8}" -f $p.ExitCode
    $file = $null
    for ($i = 0; $i -lt 60 -and -not $file; $i++) {
        Start-Sleep -Seconds 1
        $file = Get-ChildItem $tmp -Filter *.dmp -ErrorAction SilentlyContinue | Select-Object -First 1
    }
    if ($file) {
        Start-Sleep -Seconds 2
        $dest = Join-Path $dumps "$arch-$scenario-$kind.dmp"
        Move-Item $file.FullName $dest -Force
        "  WER dump $dest $((Get-Item $dest).Length)"
    } else {
        "  no WER dump for $arch $scenario $kind"
    }
}

function Invoke-Hang($arch, $scenario, $threads) {
    $exe = Join-Path $Root "out\$arch\scenarios.exe"
    $name = if ($threads) { "$arch-$scenario-$threads" } else { "$arch-$scenario" }
    $log = Join-Path $Root "wer\$name.out"
    $argList = if ($threads) { "$scenario $threads" } else { $scenario }
    $p = Start-Process $exe -ArgumentList $argList -PassThru -WindowStyle Hidden -RedirectStandardOutput $log
    $ready = $false
    for ($i = 0; $i -lt 60 -and -not $ready; $i++) {
        Start-Sleep -Milliseconds 500
        $ready = (Test-Path $log) -and ((Get-Content $log -Raw) -match 'READY')
    }
    if (-not $ready) { "  $name never printed READY" }
    Start-Sleep -Seconds 2
    $mini = Join-Path $dumps "$name-mini.dmp"
    $full = Join-Path $dumps "$name-full.dmp"
    & $cdb -pv -p $p.Id -c ".dump /o /mhtu $mini; .dump /o /ma $full; qd" | Select-Object -Last 3
    if (-not $p.HasExited) { $p.Kill() }
    foreach ($f in $mini, $full) { if (Test-Path $f) { "  $f $((Get-Item $f).Length)" } else { "  missing $f" } }
}

# Opaque scenario codes, so neither the file name nor argv tells the bug.
if ($env:CASESET -eq 'pools') {
    "crash k21 (poolcorrupt)"
    Invoke-Crash 'x64' 'k21' 'mini'
    "hang k22 (tpshutdown)"
    Invoke-Hang 'x64' 'k22' $null
    "hang k23 (flagspin)"
    Invoke-Hang 'x64' 'k23' $null
    "hang k24 (u8loop)"
    Invoke-Hang 'x64' 'k24' $null
    "crash k25 (bitflip)"
    Invoke-Crash 'x64' 'k25' 'full'
    Remove-Item (Join-Path $dumps 'x64-k2[234]-full.dmp') -ErrorAction SilentlyContinue
    if ($env:RERECORD) {
        "hang k8 (spin, to re-record the test transcripts)"
        Invoke-Hang 'x64' 'k8' $null
        "hang k12 400 (chain, to re-record the test transcript)"
        Invoke-Hang 'x64' 'k12' 400
        Remove-Item (Join-Path $dumps 'x64-k12-400-full.dmp') -ErrorAction SilentlyContinue
    }
} elseif ($env:CASESET -eq 'modules') {
    "crash k16 (vendorov)"
    Invoke-Crash 'x64' 'k16' 'full'
    "crash k17 (hook)"
    Invoke-Crash 'x64' 'k17' 'full'
    "crash k18 (unload)"
    Invoke-Crash 'x64' 'k18' 'mini'
    "crash k19 (stale)"
    Invoke-Crash 'x64' 'k19' 'mini'
    "crash k20 (uafgone)"
    Invoke-Crash 'x64' 'k20' 'mini'
    "crash k15 (overrun, to re-record the test transcript)"
    Invoke-Crash 'x64' 'k15' 'full'
} elseif ($env:CASESET -eq 'hard') {
    "crash k14 (race)"
    Invoke-Crash 'x64' 'k14' 'mini'
    "crash k15 (overrun)"
    Invoke-Crash 'x64' 'k15' 'full'
    "hang k12 400 (chain)"
    Invoke-Hang 'x64' 'k12' 400
    "hang k13 (starve)"
    Invoke-Hang 'x64' 'k13' $null
    "hang k9 (orphan, missed once in the first comparison)"
    Invoke-Hang 'x64' 'k9' $null
} else {
    foreach ($s in 'k1', 'k2', 'k3', 'k4', 'k5', 'k6') {
        "crash $s"
        Invoke-Crash 'x64' $s 'mini'
    }
    foreach ($s in 'k7', 'k8', 'k9', 'k10', 'k11') {
        "hang $s"
        Invoke-Hang 'x64' $s $null
    }
    "hang k10 300"
    Invoke-Hang 'x64' 'k10' 300
}
Get-ChildItem $dumps | ForEach-Object { "{0,-40} {1,12}" -f $_.Name, $_.Length }

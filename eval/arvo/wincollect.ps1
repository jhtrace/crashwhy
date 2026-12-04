# Build the ARVO bugs listed in winpicks.txt with MSVC and crash each on its PoC, the way a
# Windows user meets it: WER LocalDumps writes a full dump. A bug that does not crash a
# plain build is run once more with full page heap on (what a Windows developer turns on to
# catch heap corruption), and that is recorded.
#   pwsh eval/arvo/wincollect.ps1 <ab-results arvo dir> <out dir>
param([string]$Src, [string]$Out)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force $Out, "$Out\work", "$Out\bin", "$Out\wer" | Out-Null
Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting' -Name DontShowUI -Value 1 -Type DWord
Start-Service WerSvc -ErrorAction SilentlyContinue
$status = @()
foreach ($line in Get-Content eval\arvo\winpicks.txt) {
  $lid = ($line -split '\s+')[0]
  if (-not $lid -or $lid.StartsWith('#')) { continue }
  "=== $lid"
  $port = "$Src\$lid\port"
  python eval\arvo\winport.py $lid "$Src\meta.json" $port "$Out\work" "$Out\bin"
  $exe = Get-ChildItem "$Out\bin\$lid" -Filter *.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $exe) { $status += "$lid build-failed"; continue }
  $name = $exe.Name
  $wer = "HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\$name"
  $ifeo = "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\$name"
  $got = $null
  foreach ($mode in 'plain', 'pageheap') {
    if ($mode -eq 'pageheap') {
      New-Item -Force $ifeo | Out-Null
      Set-ItemProperty $ifeo -Name GlobalFlag -Value 0x02000000 -Type DWord
      Set-ItemProperty $ifeo -Name PageHeapFlags -Value 0x3 -Type DWord
    }
    $tmp = "$Out\wer\$lid-$mode"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    New-Item -Force $wer | Out-Null
    Set-ItemProperty $wer -Name DumpFolder -Value $tmp -Type ExpandString
    Set-ItemProperty $wer -Name DumpType -Value 2 -Type DWord
    Set-ItemProperty $wer -Name DumpCount -Value 3 -Type DWord
    $p = Start-Process $exe.FullName -ArgumentList "`"$port\poc`"" -WorkingDirectory "$Out\bin\$lid" -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(120000)) { "  $mode timed out"; $p.Kill() }
    "  $mode exit 0x{0:x8}" -f $p.ExitCode
    $file = $null
    for ($i = 0; $i -lt 30 -and -not $file; $i++) {
      Start-Sleep -Seconds 1
      $file = Get-ChildItem $tmp -Filter *.dmp -ErrorAction SilentlyContinue | Select-Object -First 1
    }
    if ($file) { Start-Sleep -Seconds 3; $got = $mode; Move-Item $file.FullName "$Out\bin\$lid\crash.dmp" -Force; break }
  }
  Remove-Item -Force -Recurse $ifeo -ErrorAction SilentlyContinue
  if ($got) { $status += "$lid crashed-$got $name" } else { $status += "$lid no-crash $name" }
}
$status | Set-Content "$Out\status.txt"
$status

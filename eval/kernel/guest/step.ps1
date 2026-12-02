# Runs at every logon: keep the dump of the scenario that crashed last boot, then start the
# next scenario (which crashes the machine, or hangs it for the host to dump with an NMI).
$ErrorActionPreference = 'Continue'
$log = 'C:\dumps\step.log'
function Serial($m) {
    try {
        $p = New-Object System.IO.Ports.SerialPort 'COM1', 115200
        $p.Open(); $p.WriteLine("$(Get-Date -Format HH:mm:ss) $m"); $p.Close()
    } catch {}
}
function Log($m) { "$(Get-Date -Format o) $m" | Add-Content $log; Serial $m }
$scenarios = @(Get-Content C:\stage\scenarios.txt | Where-Object { $_.Trim() })
$n = [int](Get-Content C:\stage\state.txt)
Log "logon, state $n"

if ($n -gt 0) {
    $prev = $scenarios[$n - 1].Split(' ')[0]
    for ($i = 0; $i -lt 48 -and -not (Test-Path C:\Windows\MEMORY.DMP); $i++) { Start-Sleep 5 }
    $last = -1
    for ($i = 0; $i -lt 60 -and (Test-Path C:\Windows\MEMORY.DMP); $i++) {
        $size = (Get-Item C:\Windows\MEMORY.DMP -ErrorAction SilentlyContinue).Length
        if ($size -and $size -eq $last) { break }
        $last = $size; Start-Sleep 5
    }
    if (Test-Path C:\Windows\MEMORY.DMP) {
        Move-Item C:\Windows\MEMORY.DMP "C:\dumps\$prev-kernel.dmp" -Force
        Log "kept $prev-kernel.dmp ($last bytes)"
    } else {
        Log "no MEMORY.DMP for $prev"
        Get-WinEvent -FilterHashtable @{ LogName = 'System'; Id = 41, 1001, 6008, 45, 46, 49, 161 } -MaxEvents 5 -ErrorAction SilentlyContinue |
            ForEach-Object { Log "event $($_.Id): $(($_.Message -split "`n")[0])" }
    }
    $mini = Get-ChildItem C:\Windows\Minidump\*.dmp -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    if ($mini) { Move-Item $mini.FullName "C:\dumps\$prev-mini.dmp" -Force; Log "kept $prev-mini.dmp" }
}

if ($n -ge $scenarios.Count) {
    Log 'all scenarios done'
    Stop-Computer -Force
    return
}
($n + 1) | Set-Content C:\stage\state.txt
$name, $code = $scenarios[$n].Split(' ')
Log "start $name ($code)"
New-Item -Force 'HKLM:\SYSTEM\CurrentControlSet\Services\fabnet\Parameters' | Out-Null
Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\fabnet\Parameters' -Name Scenario -Value ([int]$code) -Type DWord
# Flush the state and the log to disk before the machine goes down.
Write-VolumeCache C -ErrorAction SilentlyContinue
$out = (sc.exe start fabnet) -join ' '
Log "sc start: $out"
Log "query: $((sc.exe query fabnet) -join ' ')"
Log 'started'
Write-VolumeCache C -ErrorAction SilentlyContinue

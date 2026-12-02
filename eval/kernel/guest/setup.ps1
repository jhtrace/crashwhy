# First logon in the evaluation guest: stage the drivers, turn on test signing and kernel
# dumps, keep logging on automatically, and run step.ps1 at every logon. Then power off.
param([string]$Password)
$ErrorActionPreference = 'Continue'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force C:\stage, C:\dumps | Out-Null
Copy-Item "$src\*" C:\stage -Recurse -Force
Start-Transcript C:\dumps\setup.log
function Serial($m) {
    try {
        $p = New-Object System.IO.Ports.SerialPort 'COM1', 115200
        $p.Open(); $p.WriteLine("$(Get-Date -Format HH:mm:ss) $m"); $p.Close()
    } catch {}
}
Serial 'setup start'

Serial "testsigning: $(bcdedit /set testsigning on)"
Serial "root: $(certutil -f -addstore Root C:\stage\test.cer | Select-Object -Last 1)"
Serial "publisher: $(certutil -f -addstore TrustedPublisher C:\stage\test.cer | Select-Object -Last 1)"

$cc = 'HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl'
Set-ItemProperty $cc -Name CrashDumpEnabled -Value 2 -Type DWord      # kernel memory dump
Set-ItemProperty $cc -Name NMICrashDump -Value 1 -Type DWord          # an NMI bugchecks (hang dumps)
Set-ItemProperty $cc -Name AutoReboot -Value 1 -Type DWord
Set-ItemProperty $cc -Name Overwrite -Value 1 -Type DWord
Set-ItemProperty $cc -Name AlwaysKeepMemoryDump -Value 1 -Type DWord
Set-ItemProperty $cc -Name MinidumpDir -Value '%SystemRoot%\Minidump' -Type ExpandString
# The page file stays system managed: a kernel dump of this guest fits, and the dump is written there.
Serial "pagefile: $((Get-CimInstance Win32_PageFileUsage | ForEach-Object { $_.Name + ' ' + $_.AllocatedBaseSize + 'MB' }) -join ', ')"

$wl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
Set-ItemProperty $wl -Name AutoAdminLogon -Value '1'
Set-ItemProperty $wl -Name DefaultUserName -Value 'Administrator'
Set-ItemProperty $wl -Name DefaultPassword -Value $Password
Remove-ItemProperty $wl -Name AutoLogonCount -ErrorAction SilentlyContinue
Set-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run' -Name step `
    -Value 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\stage\step.ps1'
# Server Manager at logon only slows each boot down.
Get-ScheduledTask -TaskName ServerManager -ErrorAction SilentlyContinue | Disable-ScheduledTask | Out-Null

Copy-Item C:\stage\contosoflt.sys, C:\stage\fabnet.sys C:\Windows\System32\drivers\ -Force
Serial "drivers: $((Get-ChildItem C:\Windows\System32\drivers\fabnet.sys, C:\Windows\System32\drivers\contosoflt.sys | ForEach-Object { $_.Name + ' ' + $_.Length }) -join ', ')"
Serial "create: $(sc.exe create fabnet type= kernel start= demand binPath= System32\drivers\fabnet.sys)"
'0' | Set-Content C:\stage\state.txt
Stop-Transcript
Serial 'setup done'
shutdown /s /t 5

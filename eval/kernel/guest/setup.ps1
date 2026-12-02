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
Import-Certificate C:\stage\test.cer -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
Import-Certificate C:\stage\test.cer -CertStoreLocation Cert:\LocalMachine\TrustedPublisher | Out-Null

$cc = 'HKLM:\SYSTEM\CurrentControlSet\Control\CrashControl'
Set-ItemProperty $cc -Name CrashDumpEnabled -Value 2 -Type DWord      # kernel memory dump
Set-ItemProperty $cc -Name NMICrashDump -Value 1 -Type DWord          # an NMI bugchecks (hang dumps)
Set-ItemProperty $cc -Name AutoReboot -Value 1 -Type DWord
Set-ItemProperty $cc -Name Overwrite -Value 1 -Type DWord
Set-ItemProperty $cc -Name AlwaysKeepMemoryDump -Value 1 -Type DWord
Set-ItemProperty $cc -Name MinidumpDir -Value '%SystemRoot%\Minidump' -Type ExpandString
# A fixed page file big enough for a kernel dump of this 6 GB guest.
$cs = Get-CimInstance Win32_ComputerSystem
Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $false }
Get-CimInstance Win32_PageFileSetting | Remove-CimInstance -ErrorAction SilentlyContinue
New-CimInstance -ClassName Win32_PageFileSetting -Property @{ Name = 'C:\pagefile.sys'; InitialSize = 8192; MaximumSize = 8192 } | Out-Null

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

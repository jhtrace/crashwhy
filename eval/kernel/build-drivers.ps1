# Build and test-sign the evaluation drivers with the WDK on the runner.
# Output: out\drivers\{fabnet.sys,fabnet.pdb,contosoflt.sys,test.cer}
$ErrorActionPreference = 'Stop'
$kits = 'C:\Program Files (x86)\Windows Kits\10'
$ver = Get-ChildItem "$kits\Include" -Directory |
    Where-Object { Test-Path "$($_.FullName)\km\ntddk.h" } |
    Sort-Object { [version]$_.Name } | Select-Object -Last 1
if (-not $ver) { throw "no WDK kernel headers under $kits\Include" }
$v = $ver.Name
"WDK $v"
$km = "$kits\Include\$v\km"
$inc = "/I`"$km`" /I`"$km\crt`" /I`"$kits\Include\$v\shared`""
$lib = "$kits\Lib\$v\km\x64"
$out = 'out\drivers'
New-Item -ItemType Directory -Force $out, out\kobj | Out-Null

$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -property installationPath
$cmd = "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul"
$cflags = "/nologo /c /kernel /Zi /O2 /W3 /GS- /Gy /D_AMD64_ /DAMD64 /D_WIN64 /DNTDDI_VERSION=0x0A00000C /D_WIN32_WINNT=0x0A00 /DPOOL_NX_OPTIN=1 $inc"
$lflags = "/nologo /DRIVER /SUBSYSTEM:NATIVE /NODEFAULTLIB /DEBUG /INCREMENTAL:NO /OPT:REF /MACHINE:X64 /LIBPATH:`"$lib`" ntoskrnl.lib hal.lib"

cmd /c "$cmd && cl $cflags /Fo:out\kobj\contosoflt.obj /Fd:out\kobj\contosoflt-cl.pdb examples\kernel-scenarios\contosoflt.c && link $lflags /ENTRY:DriverEntry /OUT:$out\contosoflt.sys /PDB:out\kobj\contosoflt.pdb /IMPLIB:out\kobj\contosoflt.lib out\kobj\contosoflt.obj"
if ($LASTEXITCODE) { throw "contosoflt build failed" }
cmd /c "$cmd && cl $cflags /Fo:out\kobj\fabnet.obj /Fd:out\kobj\fabnet-cl.pdb examples\kernel-scenarios\fabnet.c && link $lflags /ENTRY:DriverEntry /OUT:$out\fabnet.sys /PDB:$out\fabnet.pdb out\kobj\fabnet.obj out\kobj\contosoflt.lib"
if ($LASTEXITCODE) { throw "fabnet build failed" }

# A throwaway test-signing certificate: the guest boots with testsigning on.
$cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=mcp-windbg eval test signing' `
    -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddDays(30)
Export-Certificate -Cert $cert -FilePath "$out\test.cer" | Out-Null
$signtool = Get-ChildItem "$kits\bin\*\x64\signtool.exe" | Sort-Object FullName | Select-Object -Last 1
foreach ($f in 'contosoflt.sys', 'fabnet.sys') {
    & $signtool.FullName sign /fd sha256 /sha1 $cert.Thumbprint "$out\$f"
    if ($LASTEXITCODE) { throw "signing $f failed" }
}
Get-ChildItem $out | ForEach-Object { "{0,-20} {1,10}" -f $_.Name, $_.Length }

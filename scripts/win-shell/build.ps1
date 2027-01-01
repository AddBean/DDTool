$ErrorActionPreference = 'Stop'
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'Install Visual Studio C++ x64 build tools and Windows SDK' }
$dev = Join-Path $vs 'Common7\Tools\VsDevCmd.bat'
$stage = 'build\menu-identity'
New-Item -ItemType Directory -Force $stage | Out-Null
cmd.exe /d /c "call `"$dev`" -arch=x64 -host_arch=x64 && cl /nologo /std:c++17 /EHsc /MT /O2 /LD scripts\win-shell\menu.cpp /Fobuild\menu.obj /Fedist\DDTool\DDToolMenu.dll shell32.lib shlwapi.lib ole32.lib uuid.lib advapi32.lib /link /DEF:scripts\win-shell\menu.def /IMPLIB:build\menu.lib"
if ($LASTEXITCODE) { throw 'Menu DLL build failed' }
Copy-Item assets\tray_icon.png dist\DDTool\MenuLogo.png
[xml]$xml = Get-Content -Raw "$PSScriptRoot\AppxManifest.xml"
cmd.exe /d /c "call `"$dev`" -arch=x64 -host_arch=x64 && cl /nologo /std:c++17 /EHsc /MT scripts\win-shell\check.cpp /Fobuild\menu-check.obj /Febuild\menu-check.exe ole32.lib uuid.lib shell32.lib advapi32.lib"
if ($LASTEXITCODE) { throw 'Menu smoke test build failed' }
foreach ($node in $xml.SelectNodes("//*[local-name()='Class']")) {
    $clsid = $node.GetAttribute('Id')
    & .\build\menu-check.exe (Resolve-Path dist\DDTool\DDToolMenu.dll).Path "{$clsid}"
    if ($LASTEXITCODE) { throw "Menu COM smoke test failed at step $LASTEXITCODE for $clsid" }
}
if ($env:DDTOOL_MENU_PUBLISHER) { $xml.Package.Identity.Publisher = $env:DDTOOL_MENU_PUBLISHER }
$xml.Save((Join-Path $PWD "$stage\AppxManifest.xml"))
$bin = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\makeappx.exe" |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty DirectoryName
$package = 'dist\DDTool\DDToolMenu.msix'
& "$bin\makeappx.exe" pack /o /nv /d $stage /p $package
if ($LASTEXITCODE) { throw 'Menu MSIX build failed' }
$xml.Package.Identity.Publisher | Set-Content -Encoding UTF8 dist\DDTool\DDToolMenu.publisher
if ($env:DDTOOL_SIGNED_MENU) {
    Copy-Item -LiteralPath $env:DDTOOL_SIGNED_MENU -Destination $package -Force
    Copy-Item "$PSScriptRoot\DDTool-Windows-x64-Menu.cer" dist\
    Copy-Item "$PSScriptRoot\DDTool-Windows-x64-Menu.cer" dist\DDTool\
} elseif ($env:DDTOOL_MENU_CERT_SHA1) {
    & "$bin\signtool.exe" sign /sha1 $env:DDTOOL_MENU_CERT_SHA1 /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $package
    if ($LASTEXITCODE) { throw 'Menu MSIX signing failed' }
} else {
    Move-Item $package build\DDToolMenu-unsigned.msix -Force
    New-Item -ItemType Directory -Force dist\DDTool\MenuDev | Out-Null
    Copy-Item "$stage\AppxManifest.xml" dist\DDTool\MenuDev
    Write-Warning 'No DDTOOL_MENU_CERT_SHA1. Windows 11 modern menu requires Developer Mode.'
}

Set-Location -LiteralPath $PSScriptRoot
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
& "$fw\csc.exe" /nologo /target:exe /platform:x64 /codepage:65001 /out:controls.exe /main:MiniBridge /r:"$fw\WPF\WindowsBase.dll" /r:"$fw\WPF\UIAutomationClient.dll" /r:"$fw\WPF\UIAutomationTypes.dll" /r:System.Web.Extensions.dll opensky\windows-helper.cs Bridge.cs
if($LASTEXITCODE -ne 0){throw "Controls build failed"}
& "$fw\csc.exe" /nologo /target:winexe /platform:x64 /codepage:65001 /win32icon:Keyline.ico /out:Keyline.exe /r:System.Windows.Forms.dll Launcher.cs
if($LASTEXITCODE -ne 0){throw "Launcher build failed"}

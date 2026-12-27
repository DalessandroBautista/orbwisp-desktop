# Arma el paquete para Microsoft Store en .\build\store, con lo que dejó windows.ps1 en build\app\orbwisp.
# La Store lo firma al publicarlo. Los tres datos STORE_* salen de Partner Center › Identidad del producto.
# Con -Test instala una copia con un certificado descartable y la revisa. Usarlo sólo en una PC de pruebas.
param([switch]$Test)
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\.."
function Run($exe) { & $exe @args | Out-Host; if ($LASTEXITCODE) { throw "$exe terminó con $LASTEXITCODE" } }
$name = if ($env:STORE_NAME) { $env:STORE_NAME } else { "OrbWisp.Prueba" }
$publisher = if ($env:STORE_PUBLISHER) { $env:STORE_PUBLISHER } else { "CN=OrbWisp Prueba" }
$publisherName = if ($env:STORE_PUBLISHER_NAME) { $env:STORE_PUBLISHER_NAME } else { "OrbWisp" }
$v = (Select-String -Path pyproject.toml -Pattern '^version = "(.*)"').Matches[0].Groups[1].Value
$kit = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\makeappx.exe" | Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1).DirectoryName
$out = "$PWD\build\store"; $files = "$out\files"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item $files -ItemType Directory | Out-Null
Run uv run --frozen python empaquetar\store\iconos.py "$files\Assets"
$xml = (Get-Content empaquetar\store\AppxManifest.xml -Raw -Encoding utf8)
$esc = { param($s) [Security.SecurityElement]::Escape($s) }
$xml = $xml.Replace("@NAME@", (& $esc $name)).Replace("@PUBLISHER@", (& $esc $publisher)).Replace("@PUBLISHER_NAME@", (& $esc $publisherName)).Replace("@VERSION@", $v)
[IO.File]::WriteAllText("$files\AppxManifest.xml", $xml)
Run "$kit\makepri.exe" createconfig /cf "$out\pri.xml" /dq es-AR /pv 10.0.0 /o
# Sin esto separa los íconos grandes en otro índice, que sólo sirve dentro de un .msixbundle.
$pri = [xml](Get-Content "$out\pri.xml" -Raw)
$split = $pri.resources.SelectSingleNode("packaging")
if ($split) { $pri.resources.RemoveChild($split) | Out-Null; $pri.Save("$out\pri.xml") }
Run "$kit\makepri.exe" new /pr $files /cf "$out\pri.xml" /mn "$files\AppxManifest.xml" /of "$files\resources.pri" /o
# El índice va antes de copiar la app: sólo tiene que ver los íconos.
Copy-Item build\app\orbwisp\* $files -Recurse
$msix = "$out\orbwisp-$v-store.msix"
& "$kit\makeappx.exe" pack /d $files /p $msix /o | Select-Object -Last 3 | Out-Host
if ($LASTEXITCODE) { throw "makeappx terminó con $LASTEXITCODE" }
if (Test-Path "$files\resources.*.pri") { throw "El índice de íconos quedó partido" }
if (-not $Test) { exit 0 }

$copy = "$out\prueba\orbwisp.msix"
New-Item "$out\prueba" -ItemType Directory | Out-Null
Copy-Item $msix $copy
$cert = New-SelfSignedCertificate -Type Custom -Subject $publisher -KeyUsage DigitalSignature -CertStoreLocation Cert:\CurrentUser\My `
  -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
Export-Certificate -Cert $cert -FilePath "$out\prueba\cert.cer" | Out-Null
Import-Certificate "$out\prueba\cert.cer" -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
Run "$kit\signtool.exe" sign /fd SHA256 /sha1 $cert.Thumbprint $copy
Add-AppxPackage $copy
$family = (Get-AppxPackage $name).PackageFamilyName
$alias = "$env:LOCALAPPDATA\Microsoft\WindowsApps\$family\orbwisp.exe"
$p = Start-Process $alias -ArgumentList "--revisar" -PassThru
if (-not $p.WaitForExit(180000)) { $p.Kill(); throw "La revisión no terminó" }
$report = "$env:LOCALAPPDATA\Packages\$family\LocalState\claude-live-revision.txt"
Get-Content $report -Encoding utf8 | Out-Host
$bad = (Select-String -Path $report -Pattern '^MAL' -Encoding utf8)
if (-not (Select-String -Path $report -Pattern 'bien  paquete' -Encoding utf8)) { throw "No corrió como paquete o falló la prueba del paquete" }
Get-AppxPackage $name | Remove-AppxPackage
if ($bad) { throw "Hay piezas con problemas" }

# Arma el instalador en .\dist. Va en Windows con uv e Inno Setup 6.
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\.."
$v = (Select-String -Path pyproject.toml -Pattern '^version = "(.*)"').Matches[0].Groups[1].Value
uv run -q --with pyinstaller==6.22.3 pyinstaller --noconfirm --log-level WARN --distpath build\app --workpath build\tmp empaquetar\claude-live.spec
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" /Q "/DVersion=$v" empaquetar\windows.iss
exit $LASTEXITCODE

param([string]$Destination = (Join-Path $PSScriptRoot 'dist'))
$ErrorActionPreference = 'Stop'
$taskRoot = $PSScriptRoot
$taskDist = [IO.Path]::GetFullPath($Destination)
python -m PyInstaller --noconfirm --onefile --windowed --name StreetViewPhotoStudio --distpath $taskDist --workpath (Join-Path $taskRoot 'build') --specpath $taskRoot --copy-metadata streetlevel --collect-all customtkinter --exclude-module torch --exclude-module pyequilib --exclude-module equilib --exclude-module matplotlib --exclude-module pandas --exclude-module IPython --exclude-module pytest --exclude-module cv2 --exclude-module sympy --exclude-module notebook --exclude-module transformers (Join-Path $taskRoot 'main.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

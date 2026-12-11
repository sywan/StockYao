# Windows PowerShell 5.1+ / PowerShell 7; Docker Desktop Linux containers required.
[CmdletBinding()]
param(
  [Parameter(Position=0)][ValidateSet('help','export','install','update','import-data','resume','rollback-data')][string]$Action='help',
  [Parameter(Position=1)][string]$Package,
  [Parameter(Position=2)][string]$Destination,
  [string]$Source,
  [switch]$ReplaceData
)
$ErrorActionPreference='Stop'
$Tools=$PSScriptRoot
$Image='stockyao-transfer:0.60'
function Docker-Run {
  & docker @args
  if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE). Read the error above before retrying." }
}
if ($Action -eq 'help') {
  Write-Host 'Export: .\migration\stockyao.ps1 export full|code|data [output-folder] -Source existing-project'
  Write-Host 'Install/update: .\migration\stockyao.ps1 install|update package.tar.gz destination-folder'
  Write-Host 'Data replacement: .\migration\stockyao.ps1 import-data package.tar.gz existing-project -ReplaceData'
  Write-Host 'Resume: .\migration\stockyao.ps1 resume - existing-project [-ReplaceData]'
  Write-Host 'Rollback: .\migration\stockyao.ps1 rollback-data data/backups/.../previous-data existing-project -ReplaceData'
  exit
}
Docker-Run info
Docker-Run compose version
Docker-Run build -t $Image $Tools
if ($Action -eq 'export') {
  if ($Package -notin @('full','code','data')) { throw 'Choose full, code or data' }
  if (-not $Source) { $Source=Split-Path $Tools -Parent }
  $Source=(Resolve-Path -LiteralPath $Source).Path
  if (-not $Destination) { $Destination=Join-Path $Tools 'packages' }
  New-Item -ItemType Directory -Force -Path $Destination | Out-Null
  $Output=(Resolve-Path -LiteralPath $Destination).Path
  Push-Location -LiteralPath $Source
  try {
    if ($Package -eq 'code') {
      Docker-Run run --rm --volume "${Source}:/project" --volume "${Output}:/output" $Image export code /project /output
    } else {
      Docker-Run compose run --rm --no-deps -T --volume "${Source}:/project" --volume "${Output}:/output" --volume "${Tools}:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py export $Package /project /output
    }
  } finally { Pop-Location }
  Write-Host "Packages: $Output"
  exit
}
if (-not $Package -or -not $Destination) { throw 'Specify archive and destination installation folder' }
if ($Action -in @('import-data','rollback-data') -and -not $ReplaceData) { throw 'This replaces ALL target saved research/settings/data. Backups are retained. Add -ReplaceData to proceed.' }
if ($Action -notin @('resume','rollback-data')) {
  $Archive=(Get-Item -LiteralPath $Package -ErrorAction Stop).FullName
  if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) { throw "Archive is not a file: $Archive" }
  $Checksum="$Archive.sha256"
  if (-not (Test-Path -LiteralPath $Checksum -PathType Leaf)) { throw "Missing companion checksum: $Checksum. Copy it beside the archive without renaming it." }
  $InputFolder=Split-Path $Archive -Parent
  $File=Split-Path $Archive -Leaf
  Write-Host "Archive on Windows: $Archive"
  Write-Host "Checksum on Windows: $Checksum"
  $Check='import pathlib,sys; a=pathlib.Path(sys.argv[1]); c=pathlib.Path(str(a)+".sha256"); print("Archive in Docker:",a,a.is_file()); print("Checksum in Docker:",c,c.is_file()); sys.exit(0 if a.is_file() and c.is_file() else 3)'
  Docker-Run run --rm --mount "type=bind,source=$InputFolder,target=/input,readonly" --entrypoint python $Image -c $Check "/input/$File"
  if ($Action -eq 'install' -and (Test-Path -LiteralPath $Destination) -and @(Get-ChildItem -LiteralPath $Destination -Force).Count -gt 0) { throw "Installation folder must be empty: $Destination. Choose a new folder; do not delete existing data blindly." }
}
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$Destination=(Resolve-Path -LiteralPath $Destination).Path
if ($Action -notin @('resume','rollback-data')) {
  Docker-Run run --rm --mount "type=bind,source=$InputFolder,target=/input,readonly" --mount "type=bind,source=$Destination,target=/destination" $Image apply "/input/$File" /destination $Action
}
Push-Location -LiteralPath $Destination
try {
  if ($Action -eq 'rollback-data') {
    Docker-Run compose stop
    Docker-Run compose run --rm --no-deps -T --volume "${Destination}:/project" --volume "${Tools}:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py rollback /project $Package
  } elseif ($Action -ne 'import-data') { Docker-Run compose build api frontend }
  if ($Action -eq 'install') {
    Docker-Run compose run --rm --no-deps -T --volume "${Tools}:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py check-empty
  }
  if (Test-Path -LiteralPath 'data/migration-pending.json') {
    Docker-Run compose stop
    $RestoreArgs=@()
    if ($ReplaceData) { $RestoreArgs=@('--replace-data') }
    Docker-Run compose run --rm --no-deps -T --volume "${Destination}:/project" --volume "${Tools}:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py restore /project @RestoreArgs
  }
  Docker-Run compose up -d api frontend
  Docker-Run compose ps
  Docker-Run compose port frontend 5173
  Write-Host 'Started. Open http://127.0.0.1:<actual frontend port>/ shown above.'
} finally { Pop-Location }

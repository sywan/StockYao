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
  if ($LASTEXITCODE -ne 0) { throw "Docker failed (exit $LASTEXITCODE). Services/data have not been deleted. Read the error above." }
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
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$Destination=(Resolve-Path -LiteralPath $Destination).Path
if ($Action -notin @('resume','rollback-data')) {
  $Archive=(Get-Item -LiteralPath $Package).FullName
  $InputFolder=Split-Path $Archive -Parent
  $File=Split-Path $Archive -Leaf
  Docker-Run run --rm --volume "${InputFolder}:/input:ro" --volume "${Destination}:/destination" $Image apply "/input/$File" /destination $Action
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

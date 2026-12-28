param([Parameter(Mandatory=$true)][string]$Output)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Output){throw 'Use a new build directory'}
$dir=New-Item -ItemType Directory -Path $Output
Copy-Item "$PSScriptRoot/AICADClient" -Destination $dir.FullName -Recurse
Copy-Item "$PSScriptRoot/AICADNative" -Destination $dir.FullName -Recurse
Copy-Item "$PSScriptRoot/CATIAV5Level.lvl" -Destination $dir.FullName
& "$PSScriptRoot/build.cmd" $dir.FullName
if($LASTEXITCODE){throw "CAA build failed. See $Output/mkmk.log"}

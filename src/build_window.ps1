param([switch]$Design)
$ErrorActionPreference='Stop'
$builder=Join-Path $PSScriptRoot 'build_window.py'
if($Design){& python $builder --design}else{& python $builder}
if($LASTEXITCODE -ne 0){throw 'Desktop view build failed'}

param(
    [string]$JavaPath = 'java'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$jarPath = Join-Path $projectRoot '.tools/plantuml.jar'
if (-not (Test-Path -LiteralPath $jarPath)) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $jarPath) -Force | Out-Null
    Invoke-WebRequest -Uri 'https://github.com/plantuml/plantuml/releases/download/v1.2026.10/plantuml.jar' -OutFile $jarPath
}
$diagramPaths = @(Get-ChildItem -LiteralPath (Join-Path $projectRoot 'docs/diagrams') -Filter '*.puml' -Recurse | ForEach-Object FullName)
foreach ($format in @('-tpng', '-tsvg')) {
    & $JavaPath '-Djava.awt.headless=true' '-DPLANTUML_LIMIT_SIZE=12000' -jar $jarPath -charset UTF-8 $format -failfast2 @diagramPaths
    if ($LASTEXITCODE -ne 0) { throw "PlantUML failed: $format" }
}
Write-Output "Rendered $($diagramPaths.Count) diagrams as PNG and SVG."

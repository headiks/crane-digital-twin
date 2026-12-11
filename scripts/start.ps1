param([switch]$NoBuild)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
$previousBuildKit = $env:DOCKER_BUILDKIT
$previousBake = $env:COMPOSE_BAKE
try {
    # Docker BuildKit on Windows fails with non-ASCII workspace paths.
    if ($projectRoot -match '[^\x00-\x7F]') {
        $env:DOCKER_BUILDKIT = '0'
        $env:COMPOSE_BAKE = 'false'
    }
    if ($NoBuild) { docker compose -f infra/docker-compose.yml up -d --wait --wait-timeout 120 }
    else { docker compose -f infra/docker-compose.yml up -d --build --wait --wait-timeout 120 }
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose failed. Check Docker Desktop and its logs.' }
    Write-Host 'Emulator: http://localhost:5173'
    Write-Host 'Monitor:  http://localhost:5174'
} finally {
    $env:DOCKER_BUILDKIT = $previousBuildKit
    $env:COMPOSE_BAKE = $previousBake
    Pop-Location
}

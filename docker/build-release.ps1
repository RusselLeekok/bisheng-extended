param(
    [string]$Version = (Get-Date -Format "yyyyMMdd-HHmm"),
    [string]$BackendImage = "",
    [string]$FrontendImage = "",
    [string]$OutputRoot = "deploy-package",
    [switch]$IncludeBaseImages,
    [switch]$SkipBuild,
    [switch]$SkipSave
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$DockerDir = Join-Path $RepoRoot "docker"
$ReleaseDir = Join-Path $RepoRoot (Join-Path $OutputRoot "lingrong-$Version")
$ImageDir = Join-Path $ReleaseDir "images"
$UserManualFile = (-join ([char[]](0x7075, 0x878D, 0x90E8, 0x7F72, 0x8BF4, 0x660E, 0x6587, 0x6863))) + ".md"

if ([string]::IsNullOrWhiteSpace($BackendImage)) {
    $BackendImage = "lingrong-backend:$Version"
}
if ([string]::IsNullOrWhiteSpace($FrontendImage)) {
    $FrontendImage = "lingrong-frontend:$Version"
}

function Copy-RequiredItem {
    param(
        [string]$Source,
        [string]$Destination
    )

    if (Test-Path $Destination) {
        Remove-Item -LiteralPath $Destination -Recurse -Force
    }

    $Parent = Split-Path -Parent $Destination
    if ($Parent -and -not (Test-Path $Parent)) {
        New-Item -ItemType Directory -Path $Parent | Out-Null
    }

    Copy-Item -LiteralPath $Source -Destination $Destination -Recurse -Force
}

New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
New-Item -ItemType Directory -Path $ImageDir -Force | Out-Null

$envFile = Join-Path $ReleaseDir ".env"
@"
LINGRONG_BACKEND_IMAGE=$BackendImage
LINGRONG_FRONTEND_IMAGE=$FrontendImage
LINGRONG_CONFIG_DIRECTORY=lingrong
LINGRONG_DATA_DIRECTORY=data/lingrong
DOCKER_VOLUME_DIRECTORY=.
"@ | Set-Content -Path $envFile -Encoding utf8

Copy-RequiredItem (Join-Path $DockerDir "docker-compose.yml") (Join-Path $ReleaseDir "docker-compose.yml")
Copy-RequiredItem (Join-Path $DockerDir "docker-compose.deploy.yml") (Join-Path $ReleaseDir "docker-compose.deploy.yml")
Copy-RequiredItem (Join-Path $DockerDir "DEPLOY_CN.md") (Join-Path $ReleaseDir "DEPLOY_CN.md")
Copy-RequiredItem (Join-Path $DockerDir "install-offline.sh") (Join-Path $ReleaseDir "install-offline.sh")
Copy-RequiredItem (Join-Path $DockerDir $UserManualFile) (Join-Path $ReleaseDir $UserManualFile)
Copy-RequiredItem (Join-Path $DockerDir "bisheng") (Join-Path $ReleaseDir "lingrong")
Copy-RequiredItem (Join-Path $DockerDir "mysql\conf") (Join-Path $ReleaseDir "mysql\conf")
Copy-RequiredItem (Join-Path $DockerDir "nginx") (Join-Path $ReleaseDir "nginx")
Copy-RequiredItem (Join-Path $DockerDir "redis") (Join-Path $ReleaseDir "redis")

Push-Location $RepoRoot
try {
    if (-not $SkipBuild) {
        docker compose --env-file $envFile `
            -f "docker/docker-compose.yml" `
            -f "docker/docker-compose.local-build.yml" `
            -p "lingrong-build" `
            build backend frontend
        if ($LASTEXITCODE -ne 0) {
            throw "Docker image build failed."
        }
    }

    $allImages = docker compose --env-file $envFile `
        -f "docker/docker-compose.yml" `
        -f "docker/docker-compose.deploy.yml" `
        -p "lingrong" `
        config --images | Sort-Object -Unique
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to resolve compose image list."
    }

    $appImages = @($BackendImage, $FrontendImage) | Sort-Object -Unique
    $images = if ($IncludeBaseImages) { $allImages } else { $appImages }
    $archiveName = if ($IncludeBaseImages) { "lingrong-all-images.tar" } else { "lingrong-app-images.tar" }

    $images | Set-Content -Path (Join-Path $ImageDir "images.txt") -Encoding utf8
    $appImages | Set-Content -Path (Join-Path $ImageDir "app-images.txt") -Encoding utf8
    $allImages | Set-Content -Path (Join-Path $ImageDir "all-images.txt") -Encoding utf8

    if (-not $SkipSave) {
        foreach ($image in $images) {
            docker image inspect $image *> $null
            if ($LASTEXITCODE -ne 0) {
                docker pull $image
                if ($LASTEXITCODE -ne 0) {
                    throw "Failed to pull required image: $image"
                }
            }
        }

        docker save -o (Join-Path $ImageDir $archiveName) $images
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to save Docker images."
        }
    }
}
finally {
    Pop-Location
}

Write-Host "Release directory: $ReleaseDir"
Write-Host "Backend image: $BackendImage"
Write-Host "Frontend image: $FrontendImage"
if (-not $SkipSave) {
    Write-Host "Image archive: $(Join-Path $ImageDir $archiveName)"
    if (-not $IncludeBaseImages) {
        Write-Host "This is an application upgrade package. Use -IncludeBaseImages for the first full offline deployment package."
    }
}

param(
    [Parameter(Mandatory = $true)]
    [string]$ServerHost,

    [Parameter(Mandatory = $true)]
    [string]$User,

    [string]$RemoteDir = "/opt/green-country-tickets"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Deploying Green Country Christmas Ticket Scanner to $User@$ServerHost`:$RemoteDir ..." -ForegroundColor Cyan

# Ensure remote directory exists (uses OpenSSH; works with SSH key or interactive password prompt)
ssh "$User@$ServerHost" "mkdir -p $RemoteDir"
if ($LASTEXITCODE -ne 0) {
    throw "SSH connection failed. Verify credentials or SSH key access to $User@$ServerHost."
}

# Create a clean tarball excluding build/runtime artifacts and stream it over SSH
Push-Location $ProjectRoot
try {
    tar --exclude="node_modules" --exclude=".venv" --exclude="backend/.venv" --exclude="data" --exclude="backend/data" --exclude="frontend/dist" --exclude="__pycache__" --exclude=".pytest_cache" --exclude=".git" -czf - . | ssh "$User@$ServerHost" "tar -xzf - -C $RemoteDir && cd $RemoteDir && sudo docker compose up -d --build"
    if ($LASTEXITCODE -ne 0) {
        throw "Remote Docker build/startup failed."
    }
}
finally {
    Pop-Location
}

Write-Host "Deployment complete!" -ForegroundColor Green
Write-Host "HTTP:  http://$ServerHost`:8085"
Write-Host "HTTPS: https://$ServerHost`:8443 (recommended for mobile live camera & microphone)"

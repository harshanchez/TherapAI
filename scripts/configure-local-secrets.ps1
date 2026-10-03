[CmdletBinding()]
param(
    [ValidatePattern('^[A-Z][A-Z0-9_]*$')]
    [string]$Name = "GEMINI_API_KEY",
    [switch]$Remove,
    [switch]$LaunchTherapAI
)

$ErrorActionPreference = "Stop"

$configDirectory = Join-Path $env:LOCALAPPDATA "TherapAI"
$secretsPath = Join-Path $configDirectory "secrets.env"
New-Item -ItemType Directory -Path $configDirectory -Force | Out-Null

$entries = [ordered]@{}
if (Test-Path -LiteralPath $secretsPath) {
    foreach ($line in [System.IO.File]::ReadAllLines($secretsPath)) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) {
            continue
        }
        $parts = $trimmed.Split("=", 2)
        $entries[$parts[0].Trim()] = $parts[1].Trim()
    }
}

if ($Remove) {
    $entries.Remove($Name)
}
else {
    $secret = Read-Host "Paste $Name" -AsSecureString
    $credential = [System.Management.Automation.PSCredential]::new($Name, $secret)
    $plainValue = $credential.GetNetworkCredential().Password
    if (-not $plainValue -or $plainValue.Contains("`r") -or $plainValue.Contains("`n")) {
        throw "$Name cannot be empty or contain a newline."
    }
    $entries[$Name] = $plainValue
}

$lines = @(
    "# TherapAI prototype secrets. Managed by configure-local-secrets.ps1."
    "# Never copy this file into the repository or a cloud-synced folder."
)
foreach ($entry in $entries.GetEnumerator()) {
    $lines += "$($entry.Key)=$($entry.Value)"
}
[System.IO.File]::WriteAllLines($secretsPath, $lines, [System.Text.UTF8Encoding]::new($false))

$currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$fileSecurity = [System.Security.AccessControl.FileSecurity]::new()
$fileSecurity.SetOwner($currentIdentity.User)
$fileSecurity.SetAccessRuleProtection($true, $false)
$accessRule = [System.Security.AccessControl.FileSystemAccessRule]::new(
    $currentIdentity.User,
    [System.Security.AccessControl.FileSystemRights]::FullControl,
    [System.Security.AccessControl.AccessControlType]::Allow
)
$fileSecurity.AddAccessRule($accessRule)
Set-Acl -LiteralPath $secretsPath -AclObject $fileSecurity

$plainValue = $null
$credential = $null
$secret = $null
Write-Host "Saved $Name in the user-only file:" -ForegroundColor Green
Write-Host $secretsPath
Write-Host "Restart TherapAI or use Reload secrets in Chat model & privacy."

if ($LaunchTherapAI) {
    $projectRoot = Split-Path -Parent $PSScriptRoot
    Write-Host "Launching TherapAI with the updated secrets file..." -ForegroundColor Cyan
    Start-Process -FilePath "uv" -ArgumentList @("run", "therapai-desktop") -WorkingDirectory $projectRoot
}

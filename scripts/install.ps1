# ScholarFlow installer for Windows (x64), no admin rights needed:
#   irm https://raw.githubusercontent.com/vminh16/scholarflow/main/scripts/install.ps1 | iex
# Downloads the latest setup .exe from GitHub Releases and installs it for the current user.
$ErrorActionPreference = "Stop"
$Repo = "vminh16/scholarflow"

Write-Host "Finding the latest ScholarFlow release..."
$releases = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases"
$asset = $releases | ForEach-Object { $_.assets } | Where-Object { $_.name -like "*x64-setup.exe" } | Select-Object -First 1
if (-not $asset) { throw "No Windows installer found in the releases of $Repo." }

$setup = Join-Path $env:TEMP $asset.name
Write-Host "Downloading $($asset.browser_download_url)"
$ProgressPreference = "SilentlyContinue"  # the progress bar makes Invoke-WebRequest very slow
Invoke-WebRequest $asset.browser_download_url -OutFile $setup
Write-Host "Installing..."
Start-Process $setup -ArgumentList "/S" -Wait
Remove-Item $setup
Write-Host "Done. Open ScholarFlow from the Start menu."

# Publish course pages written in Obsidian to the course site.
# Run from Obsidian with the Shell Commands plugin, or by hand:
#   powershell -ExecutionPolicy Bypass -File publish_course_pages.ps1
#
# 1. Gets the latest from GitHub (Hub publishes land there).
# 2. Copies changed course notes from the vault into this repository (sync_from_vault.py).
# 3. Commits and pushes; GitHub then rebuilds the site.

$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

function Stop-With($msg) { Write-Output "Not published: $msg"; exit 1 }

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") { Stop-With "the course repository is on branch '$branch', not 'main'. Switch it to main first." }

python -c "import yaml" 2>$null
if ($LASTEXITCODE -ne 0) { python -m pip install --quiet pyyaml | Out-Null }

git pull --quiet --rebase --autostash 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-With "couldn't get the latest from GitHub (git pull failed). Open the repository and run git status." }

$sync = python sync_from_vault.py --write 2>&1
if ($LASTEXITCODE -ne 0) { Stop-With ("the sync stopped:`n" + ($sync -join "`n")) }
$summary = ($sync | Select-String -Pattern "^Copied").Line

git add -A
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Output "Nothing to publish: the site already has every course page."; exit 0 }

$files = (git diff --cached --name-only | Measure-Object).Count
git commit --quiet -m "Course pages from Obsidian ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
git push --quiet 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-With "committed $files files but the push failed. Try again, or run git push in the repository." }

Write-Output "Published $files changed files. $summary The site updates in a few minutes."

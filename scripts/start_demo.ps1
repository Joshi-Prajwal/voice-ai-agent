# Start the local demo from any working directory (Windows PowerShell 5.1).
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$frontend = Join-Path $root 'frontend'
$python = Join-Path $root '.venv\Scripts\python.exe'
$project = $env:COMPOSE_PROJECT_NAME
if ([string]::IsNullOrWhiteSpace($project)) { $project = 'voice-ai-agent' }
if ($project -cnotmatch '^[a-z0-9][a-z0-9_-]*$') { throw 'The Docker Compose project name is invalid.' }

$sha = [Security.Cryptography.SHA256]::Create()
try {
    $fingerprint = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($root.ToUpperInvariant()))).Replace('-', '')
} finally {
    $sha.Dispose()
}
$stateFile = Join-Path ([IO.Path]::GetTempPath()) "voice-ai-demo-$fingerprint.json"
$mutex = [Threading.Mutex]::new($false, "Local\VoiceAiDemo-$fingerprint")

function Invoke-QuietNative($executable, [string[]]$arguments) {
    $ErrorActionPreference = 'Continue'
    & $executable @arguments *> $null
    return $LASTEXITCODE
}

function Open-DemoWindow($title, $directory, $command) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes(
        "`$Host.UI.RawUI.WindowTitle = '$title'; $command"
    ))
    Start-Process -FilePath $powershell -WorkingDirectory $directory -WindowStyle Normal -PassThru `
        -ArgumentList '-NoLogo', '-NoProfile', '-NoExit', '-EncodedCommand', $encoded
}

$locked = $false
$opened = @()
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another demo start or stop is already in progress.' }

    $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    $busy = @(8000, 5173 | Where-Object { $_ -in $listeners.Port })
    if ($busy.Count -gt 0) { throw "Cannot start the demo. Port already in use: $($busy -join ', ')." }
    if (Test-Path -LiteralPath $stateFile) {
        $saved = Get-Content -LiteralPath $stateFile -Encoding UTF8 -Raw | ConvertFrom-Json
        foreach ($window in $saved.Windows) {
            $process = Get-Process -Id $window.Id -ErrorAction SilentlyContinue
            if ($process -and $process.ProcessName -eq 'powershell' -and
                [string]($process.StartTime.ToUniversalTime().Ticks) -eq $window.StartTicks) {
                throw 'A demo window is already open. Run stop_demo.ps1 before starting another session.'
            }
        }
        if ($saved.Project -cne $project) { throw 'Stop the previous demo session before starting a different Docker project.' }
    }

    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Create the project .venv and install requirements.txt first.' }
    $docker = (Get-Command docker.exe -CommandType Application).Source
    $npm = (Get-Command npm.cmd -CommandType Application).Source
    $powershell = Join-Path $PSHOME 'powershell.exe'
    if (-not (Test-Path -LiteralPath $powershell -PathType Leaf)) {
        $powershell = (Get-Command powershell.exe -CommandType Application).Source
    }

    $compose = @('compose', '--project-directory', $root, '--project-name', $project)
    Write-Host 'Starting PostgreSQL and MongoDB and waiting for health checks...'
    if ((Invoke-QuietNative $docker ($compose + @('up', '-d', '--wait', '--wait-timeout', '120'))) -ne 0) {
        throw 'Docker Compose could not start healthy databases. Check Docker Desktop and the database ports.'
    }
    Write-Host 'PostgreSQL and MongoDB are healthy.'
    $state = @{ Project = $project; Windows = @() }
    $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile -Encoding UTF8

    Push-Location -LiteralPath $frontend
    try {
        if ((Invoke-QuietNative $npm @('ls', '--all')) -ne 0) {
            Write-Host 'Installing missing frontend packages...'
            if ((Invoke-QuietNative $npm @('install', '--no-save', '--no-audit', '--no-fund')) -ne 0) {
                throw 'npm.cmd could not install the frontend packages.'
            }
        } else {
            Write-Host 'Frontend packages are ready.'
        }
    } finally {
        Pop-Location
    }

    $quotedPython = $python.Replace("'", "''")
    $quotedNpm = $npm.Replace("'", "''")
    $windows = @(
        @{ Title = 'Voice AI API'; Directory = $root; Command = "& '$quotedPython' -m uvicorn app.main:app --host 127.0.0.1 --port 8000" },
        @{ Title = 'Voice AI Frontend'; Directory = $frontend; Command = "& '$quotedNpm' run dev -- --host 127.0.0.1 --port 5173 --strictPort" }
    )
    foreach ($window in $windows) {
        $process = Open-DemoWindow $window.Title $window.Directory $window.Command
        $opened += $process
        $state.Windows += @{ Id = $process.Id; StartTicks = [string]($process.StartTime.ToUniversalTime().Ticks); Title = $window.Title }
        $state | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $stateFile -Encoding UTF8
    }
    Write-Host "Opened API and frontend windows (PIDs $($opened.Id -join ', '))."
    Write-Host 'API: http://127.0.0.1:8000'
    Write-Host 'Demo: http://127.0.0.1:5173'
} catch {
    foreach ($process in $opened) {
        if (-not $process.HasExited) {
            $null = Invoke-QuietNative (Join-Path $env:SystemRoot 'System32\taskkill.exe') @('/PID', [string]$process.Id, '/T', '/F')
        }
    }
    throw
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}

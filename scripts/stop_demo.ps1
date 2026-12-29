# Stop only the windows recorded by start_demo.ps1, then stop its Compose project.
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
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

$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another demo start or stop is already in progress.' }
    if (-not (Test-Path -LiteralPath $stateFile)) {
        Write-Host 'No demo session started by start_demo.ps1 was found.'
        return
    }

    $state = Get-Content -LiteralPath $stateFile -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($state.Project -cnotmatch '^[a-z0-9][a-z0-9_-]*$') { throw 'The recorded Docker Compose project name is invalid.' }
    $taskkill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
    foreach ($window in $state.Windows) {
        $process = Get-Process -Id $window.Id -ErrorAction SilentlyContinue
        if ($process -and $process.ProcessName -eq 'powershell' -and
            [string]($process.StartTime.ToUniversalTime().Ticks) -eq $window.StartTicks) {
            $result = Invoke-QuietNative $taskkill @('/PID', [string]$process.Id, '/T', '/F')
            if ($result -ne 0 -and -not $process.HasExited) { throw "Could not close the demo window with PID $($process.Id)." }
            Write-Host "Closed $($window.Title) (PID $($window.Id))."
        }
    }

    $docker = (Get-Command docker.exe -CommandType Application).Source
    if ((Invoke-QuietNative $docker @('compose', '--project-directory', $root, '--project-name', $state.Project, 'stop')) -ne 0) {
        throw 'Docker Compose could not stop the demo containers. The session was kept so stop_demo.ps1 can be retried.'
    }
    Remove-Item -LiteralPath $stateFile
    Write-Host 'Stopped the demo containers. PostgreSQL and MongoDB volumes were kept.'
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}

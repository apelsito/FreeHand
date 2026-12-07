param([Parameter(Mandatory = $true)][string]$AppDirectory)
$ErrorActionPreference = 'Stop'
$appRoot = (Resolve-Path -LiteralPath $AppDirectory).Path
$app = Join-Path $appRoot 'Freehand.exe'
$resources = Join-Path $appRoot 'resources'
$git = Join-Path $resources 'git'
$cli = Join-Path $resources 'freehand/freehand.exe'
$scratch = Join-Path ([IO.Path]::GetTempPath()) "Freehand smoke $([Guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $scratch | Out-Null

# Only system programs and the bundle are on PATH for this test.
$previousPath = $env:Path
$previousHome = $env:FREEHAND_HOME
$previousSmoke = $env:FREEHAND_DESKTOP_SMOKE
$previousReport = $env:FREEHAND_DESKTOP_SMOKE_REPORT
try {
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
    $env:FREEHAND_HOME = Join-Path $scratch 'state'
    $env:FREEHAND_DESKTOP_SMOKE = '1'
    $env:FREEHAND_DESKTOP_SMOKE_REPORT = Join-Path $scratch 'desktop-result.json'
    & $cli --version
    if ($LASTEXITCODE) { throw 'Bundled CLI did not start.' }

    $env:Path = "$git\cmd;$git\usr\bin;$env:Path"
    & (Join-Path $git 'cmd/git.exe') --version
    if ($LASTEXITCODE) { throw 'Bundled Git did not start.' }
    $bashOutput = & (Join-Path $git 'usr/bin/bash.exe') --noprofile --norc -c 'printf %s Freehand | cat'
    if ($LASTEXITCODE -or $bashOutput -ne 'Freehand') { throw 'Bundled Bash could not run coreutils.' }
    $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"

    $desktop = Start-Process -FilePath $app -WorkingDirectory $scratch -WindowStyle Hidden -PassThru
    if (!$desktop.WaitForExit(90000)) {
        Stop-Process -Id $desktop.Id
        throw 'Freehand Desktop smoke test timed out.'
    }
    if ($desktop.ExitCode -or !(Test-Path -LiteralPath $env:FREEHAND_DESKTOP_SMOKE_REPORT)) {
        throw "Freehand Desktop did not provide a smoke result (exit $($desktop.ExitCode))."
    }
    $result = Get-Content -Raw -LiteralPath $env:FREEHAND_DESKTOP_SMOKE_REPORT | ConvertFrom-Json
    if (!$result.ready -or !$result.page -or $result.bridge -ne 'function' -or !$result.signedIn) {
        throw 'Desktop page, bridge or local session check failed.'
    }
    'Freehand Desktop, native CLI, Git and Bash passed the Windows smoke test.'
} finally {
    # The background service normally survives closing the desktop.
    $statePath = Join-Path $env:FREEHAND_HOME 'web.json'
    if (Test-Path -LiteralPath $statePath) {
        try {
            $state = Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json
            $address = [uri]$state.url
            if ($address.IsLoopback -and $address.Scheme -eq 'http') {
                $headers = @{ Authorization = 'Bearer ' + $state.token }
                Invoke-RestMethod -Uri ([uri]::new($address, '/api/shutdown')) -Headers $headers `
                    -Method Post -ContentType 'application/json' -Body '{}' -TimeoutSec 5 | Out-Null
            }
        } catch {
            Write-Verbose 'Could not stop the temporary smoke-test service.'
        }
    }
    $env:Path = $previousPath
    $env:FREEHAND_HOME = $previousHome
    $env:FREEHAND_DESKTOP_SMOKE = $previousSmoke
    $env:FREEHAND_DESKTOP_SMOKE_REPORT = $previousReport
}

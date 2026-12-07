# Build with Windows x64 Python and package the unmodified Git for Windows distribution.
$ErrorActionPreference = 'Stop'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'Build Freehand on Windows x64.' }

$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$runtime = Join-Path $repo 'desktop/runtime'
$work = Join-Path $repo 'desktop/.pyinstaller'
$gitRuntime = Join-Path $runtime 'git'
$gitAsset = 'PortableGit-2.56.1.2-64-bit.7z.exe'
$gitDigest = '61c3b2828a05e801c8b0f70abfd6df3d8af8c25dfd117d96aadb28f6f326f391'
$gitURL = "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/$gitAsset"
$cache = Join-Path ([IO.Path]::GetTempPath()) 'freehand-windows-build-v013'
$archive = Join-Path $cache $gitAsset
New-Item -ItemType Directory -Force -Path $runtime, $work, $cache | Out-Null

function Get-Sha256([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '')
    } finally {
        $algorithm.Dispose()
        $stream.Dispose()
    }
}

if (!(Test-Path -LiteralPath $archive)) {
    $download = "$archive.$([Guid]::NewGuid().ToString('N')).download"
    try {
        & curl.exe -fLsS --retry 2 -o $download $gitURL
        if ($LASTEXITCODE) { throw 'Could not download PortableGit.' }
        if ((Get-Sha256 $download) -ne $gitDigest) {
            throw 'PortableGit SHA-256 verification failed.'
        }
        Move-Item -LiteralPath $download -Destination $archive -Force
    } finally {
        if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
    }
}
if ((Get-Sha256 $archive) -ne $gitDigest) {
    throw 'Cached PortableGit SHA-256 verification failed.'
}

$gitReady = Join-Path $gitRuntime '.freehand-git-sha256'
if (!(Test-Path -LiteralPath $gitReady) -or (Get-Content -Raw -LiteralPath $gitReady).Trim() -ne $gitDigest) {
    $staging = Join-Path $work "Git runtime $([Guid]::NewGuid().ToString('N'))"
    $extract = Start-Process -FilePath $archive -ArgumentList @('-y', ('-o"' + $staging + '"')) `
        -WindowStyle Hidden -Wait -PassThru
    if ($extract.ExitCode) { throw "PortableGit extraction failed ($($extract.ExitCode))." }
    foreach ($required in 'cmd/git.exe', 'bin/bash.exe', 'usr/bin/bash.exe', 'usr/bin/msys-2.0.dll',
                           'usr/bin/mktemp.exe', 'etc/profile', 'etc/package-versions.txt', 'LICENSE.txt') {
        if (!(Test-Path -LiteralPath (Join-Path $staging $required) -PathType Leaf)) {
            throw "Incomplete PortableGit archive: missing $required"
        }
    }
    if (Test-Path -LiteralPath $gitRuntime) {
        $old = Get-Item -LiteralPath $gitRuntime
        $expectedParent = (Resolve-Path -LiteralPath $runtime).Path
        if ($old.LinkType -or $old.Parent.FullName -ne $expectedParent) {
            throw 'Unexpected Git runtime directory.'
        }
        Remove-Item -LiteralPath $old.FullName -Recurse -Force
    }
    Move-Item -LiteralPath $staging -Destination $gitRuntime
    Set-Content -LiteralPath $gitReady -Value $gitDigest -Encoding ascii
}

$pyinstaller = 'pyinstaller==6.22.3'
Push-Location -LiteralPath $repo
try {
    & uv run --locked --python 3.12 --with $pyinstaller pyinstaller --noconfirm --clean --onedir --name freehand `
        --python-option 'X utf8' `
        --distpath desktop/runtime --workpath desktop/.pyinstaller --specpath desktop/.pyinstaller `
        --collect-all freehand --collect-all anthropic --collect-all prompt_toolkit --collect-all rich `
        --collect-all winpty --exclude-module winpty.tests `
        --hidden-import freehand.terminal_child --hidden-import freehand.__main__ `
        desktop/bundle_entry.py
    if ($LASTEXITCODE) { throw "PyInstaller failed ($LASTEXITCODE)." }
    & uv run --locked --python 3.12 --with $pyinstaller python `
        desktop/scripts/python-licenses.py desktop/runtime/freehand
    if ($LASTEXITCODE) { throw "Could not collect licenses ($LASTEXITCODE)." }
} finally {
    Pop-Location
}

& (Join-Path $runtime 'freehand/freehand.exe') --version
if ($LASTEXITCODE) { throw "Bundled CLI could not start ($LASTEXITCODE)." }

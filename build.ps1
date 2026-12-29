[CmdletBinding()]
param(
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,48}$')][string]$ReleaseFolder,
    [ValidatePattern('^\d+\.\d+\.\d+$')][string]$PythonVersion = '3.14.10',
    [string]$PythonSha256 = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159',
    [ValidatePattern('^$|^\d{6}$')][string]$BuildDate = '',
    [string]$ReleaseTag = '',
    [string]$ReleaseNotes = '',
    [switch]$Prerelease,
    [string]$MirrorBaseUrl = 'https://haruka.cn-nb1.rains3.com/NahidaGIAStudio',
    [string]$UpdateRepo = 'HarukaTea/Nahida-GIAStudio',
    [switch]$NoPythonRuntime
)

$ErrorActionPreference = 'Stop'
$framework = 'net11.0-windows'
$artifacts = Join-Path $PSScriptRoot 'artifacts'
$packaging = Join-Path $artifacts 'packaging'
$distRoot = Join-Path $PSScriptRoot 'dist'
$dist = if ($ReleaseFolder) { Join-Path $distRoot $ReleaseFolder } else { $distRoot }
$output = Join-Path $dist $framework
$outputZip = "$output.zip"
$work = Join-Path $packaging ("net-build-" + [guid]::NewGuid().ToString('N'))
$package = Join-Path $work $framework
$packageBin = Join-Path $package 'bin'
$previous = Join-Path $work 'previous'
$previousZip = Join-Path $work 'previous.zip'
$zip = Join-Path $work "$framework.zip"
$carried = New-Object 'System.Collections.Generic.List[string]'
$stock = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
$installed = $false
$complete = $false
$lock = $null

function Assert-LocalPath([string]$path) {
    $full = [IO.Path]::GetFullPath($path)
    if (!$full.StartsWith($PSScriptRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Path outside the workspace: $path"
    }
    $entry = Get-Item -LiteralPath $full -Force -ErrorAction SilentlyContinue
    if ($entry -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Linked path in release inputs or outputs: $path"
    }
}

function Copy-EngineTree([string]$source, [string]$destination) {
    Assert-LocalPath $source
    [IO.Directory]::CreateDirectory($destination) | Out-Null
    foreach ($item in Get-ChildItem -LiteralPath $source -Force) {
        if ($item.Name -in '__pycache__', 'node_modules', '.runtime', 'artifacts', '_remote_debugging.pyd' -or
            $item.Name -like '*.local.json' -or
            $item.Extension -in '.pyc', '.pdb', '.map' -or
            $item.Name -like 'Microsoft.Web.WebView2.*.xml') { continue }
        if ($item.Extension -eq '.gia' -and $item.FullName.Substring($PSScriptRoot.Length + 1) -notin
            'vendor\miliastra_tools\Template\GPT2Gia_entities.gia', 'vendor\miliastra_tools\Template\GPT2Gia_decorations.gia') { continue }
        Assert-LocalPath $item.FullName
        $target = Join-Path $destination $item.Name
        if ($item.PSIsContainer) { Copy-EngineTree $item.FullName $target }
        else { [IO.File]::Copy($item.FullName, $target) }
    }
}

# Move user-only subtrees on the same volume. In particular a portable library
# can be several GB. The sealed ZIP never sees these directories.
function Move-Additions([string]$sourceDir, [string]$relativeDir) {
    foreach ($item in Get-ChildItem -LiteralPath $sourceDir -Force) {
        $relative = ($relativeDir + '/' + $item.Name).TrimStart('/')
        $target = Join-Path $package $relative
        if ($item.PSIsContainer -and ($stock.Contains($relative) -or [IO.Directory]::Exists($target))) {
            Move-Additions $item.FullName $relative
        } elseif (!$stock.Contains($relative) -and !(Test-Path -LiteralPath $target)) {
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
            Assert-LocalPath $item.FullName
            Assert-LocalPath $target
            Move-Item -LiteralPath $item.FullName -Destination $target
            $carried.Add($relative)
        } elseif ($stock.Count -gt 0 -and !$stock.Contains($relative)) {
            # A new release claims the name of a previously user-owned file.
            # Abort the swap so the user can relocate their copy first.
            throw "New package path conflicts with an existing local addition: $relative"
        }
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    foreach ($path in $artifacts, $packaging, $distRoot, $dist, $output, $outputZip, (Join-Path $packaging 'desktop.lock')) {
        Assert-LocalPath $path
    }
    [IO.Directory]::CreateDirectory($packaging) | Out-Null
    $lock = [IO.File]::Open((Join-Path $packaging 'desktop.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    [IO.Directory]::CreateDirectory($dist) | Out-Null
    [IO.Directory]::CreateDirectory($packageBin) | Out-Null

    Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
    try {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    } finally { Pop-Location }

    $published = Join-Path $work 'published'
    Push-Location -LiteralPath (Join-Path $PSScriptRoot 'desktop')
    try {
        dotnet build NahidaGIAStudio.Patcher -c Release -p:DebugType=None -p:DebugSymbols=false
        if ($LASTEXITCODE -ne 0) { throw 'Patcher build failed' }
        $publishArgs = @('publish', 'NahidaGIAStudio.Desktop', '-c', 'Release', '--self-contained', 'false', '-p:DebugType=None', '-p:DebugSymbols=false', '-p:GenerateDocumentationFile=false', '-o', $published)
        if ($BuildDate) { $publishArgs += "-p:BuildDate=$BuildDate" }
        dotnet @publishArgs
        if ($LASTEXITCODE -ne 0) { throw 'Desktop publish failed' }
    } finally { Pop-Location }
    Copy-EngineTree $published $packageBin
    $loader = Join-Path $packageBin 'WebView2Loader.dll'
    $duplicate = Join-Path $packageBin 'runtimes/win-x64/native/WebView2Loader.dll'
    if ([IO.File]::Exists($duplicate) -and [IO.File]::Exists($loader) -and
        (Get-FileHash -LiteralPath $loader).Hash -eq (Get-FileHash -LiteralPath $duplicate).Hash) {
        Remove-Item -LiteralPath $duplicate
        $runtimesDir = Join-Path $packageBin 'runtimes'
        if ([IO.Directory]::Exists($runtimesDir) -and !(Get-ChildItem -LiteralPath $runtimesDir -Recurse -File -Force)) {
            Remove-Item -LiteralPath $runtimesDir -Recurse -Force
        }
    }

    $backendRoot = Join-Path $PSScriptRoot 'backend'
    foreach ($name in 'server.py', 'launch.py', 'mcp_server.py') {
        Copy-Item -LiteralPath (Join-Path $backendRoot $name) -Destination $packageBin
    }
    Copy-EngineTree (Join-Path $backendRoot 'core') (Join-Path $packageBin 'core')
    foreach ($font in 'DreamHanSansSC-W17.ttf', 'DreamHanSans-OFL.txt') {
        if (![IO.File]::Exists((Join-Path $PSScriptRoot "web/fonts/$font"))) { throw "Missing studio font asset: $font" }
    }
    foreach ($name in 'web', 'docs', 'examples', 'vendor', 'licenses') {
        if ($name -in 'docs', 'examples', 'licenses' -and !(Test-Path -LiteralPath (Join-Path $PSScriptRoot $name))) { continue }
        Copy-EngineTree (Join-Path $PSScriptRoot $name) (Join-Path $packageBin $name)
    }
    foreach ($name in 'core/gia_import.py', 'core/vfx_library.py', 'core/vfx_pack.py', 'core/gia_vfx.py', 'web/editor.html', 'web/vfx.html', 'web/scene-effects.js', 'web/favicon.png', 'web/assets/three-LICENSE.txt') {
        if (![IO.File]::Exists((Join-Path $packageBin $name))) { throw "Missing package asset: $name" }
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (!$NoPythonRuntime) {
        $pythonRuntime = Join-Path $PSScriptRoot 'runtime/python'
        $pythonExe = Join-Path $pythonRuntime 'python.exe'
        if (![IO.File]::Exists($pythonExe)) {
            $pyZipName = "python-$PythonVersion-embed-amd64.zip"
            $pyZip = Join-Path $packaging $pyZipName
            if (![IO.File]::Exists($pyZip)) {
                $pyUrl = "https://www.python.org/ftp/python/$PythonVersion/$pyZipName"
                $pyPart = "$pyZip.part"
                if ([IO.File]::Exists($pyPart)) { Remove-Item -LiteralPath $pyPart -Force }
                Write-Host "Downloading Python $PythonVersion embeddable runtime..."
                if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
                    & curl.exe -fSL --connect-timeout 15 --max-time 180 -o $pyPart $pyUrl
                    if ($LASTEXITCODE -ne 0) { throw "Failed to download $pyUrl" }
                } else {
                    Invoke-WebRequest -Uri $pyUrl -OutFile $pyPart -UseBasicParsing
                }
                Move-Item -LiteralPath $pyPart -Destination $pyZip -Force
            }
            if ($PythonVersion -eq '3.14.10' -and $PythonSha256) {
                $actualHash = (Get-FileHash -LiteralPath $pyZip -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($actualHash -ne $PythonSha256.ToLowerInvariant()) {
                    throw "Python embeddable runtime SHA256 mismatch: $actualHash"
                }
            }
            if ([IO.Directory]::Exists($pythonRuntime)) { Remove-Item -LiteralPath $pythonRuntime -Recurse -Force }
            [IO.Directory]::CreateDirectory($pythonRuntime) | Out-Null
            [IO.Compression.ZipFile]::ExtractToDirectory($pyZip, $pythonRuntime)
        }
        Copy-EngineTree $pythonRuntime (Join-Path $package 'runtime/python')
        $bundledPython = Join-Path $package 'runtime/python/python.exe'
        if (![IO.File]::Exists($bundledPython)) { throw 'Missing bundled runtime/python/python.exe' }
        & $bundledPython -B (Join-Path $packageBin 'server.py') --help | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Bundled Python runtime failed server.py import check' }
    }

    $launcher = Join-Path $package 'NahidaGIAStudio.exe'
    Move-Item -LiteralPath (Join-Path $packageBin 'NahidaGIAStudio.Desktop.exe') -Destination $launcher
    & (Join-Path $PSScriptRoot 'desktop/NahidaGIAStudio.Patcher/bin/Release/net11.0/NahidaGIAStudio.Patcher.exe') $launcher -d bin
    if ($LASTEXITCODE -ne 0) { throw 'Launcher patch failed' }
    foreach ($name in 'LICENSE', 'THIRD_PARTY.md') {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $package
    }
    $readme = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'README.md'))
    $readme = $readme -replace '<p align="center">\s*<img src="assets/(?:nahida-chips\.gif|snowy-liyue-courtyard\.jpg)"[^>]*>\s*</p>\s*', ''
    [IO.File]::WriteAllText((Join-Path $package 'README.md'), $readme)

    [IO.Compression.ZipFile]::CreateFromDirectory($package, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
    if ([IO.Directory]::Exists($output)) {
        if (Get-ChildItem -LiteralPath $output -Force -Recurse -Attributes ReparsePoint | Select-Object -First 1) {
            throw "Linked files in previous release: $output"
        }
        if ([IO.File]::Exists($outputZip)) {
            $old = [IO.Compression.ZipFile]::OpenRead($outputZip)
            try {
                foreach ($entry in $old.Entries) {
                    $name = $entry.FullName.Replace('\', '/').TrimEnd('/')
                    if (!$name.StartsWith("$framework/")) { continue }
                    $relative = $name.Substring($framework.Length + 1)
                    while ($relative -and $stock.Add($relative)) {
                        $slash = $relative.LastIndexOf('/')
                        if ($slash -lt 0) { break }
                        $relative = $relative.Substring(0, $slash)
                    }
                }
            } finally { $old.Dispose() }
        }
    }

    try {
        if ([IO.Directory]::Exists($output)) { [IO.Directory]::Move($output, $previous) }
        if ([IO.File]::Exists($outputZip)) { [IO.File]::Move($outputZip, $previousZip) }
        if ([IO.Directory]::Exists($previous)) { Move-Additions $previous '' }
        [IO.Directory]::Move($package, $output)
        $installed = $true
        [IO.File]::Move($zip, $outputZip)
        $complete = $true
    } catch {
        if ($installed) { [IO.Directory]::Move($output, $package) }
        foreach ($relative in $carried) {
            Move-Item -LiteralPath (Join-Path $package $relative) -Destination (Join-Path $previous $relative)
        }
        if ([IO.Directory]::Exists($previous)) { [IO.Directory]::Move($previous, $output) }
        if ([IO.File]::Exists($previousZip)) { [IO.File]::Move($previousZip, $outputZip) }
        throw
    }
    $manifestPath = Join-Path $dist 'release-manifest.json'
    $versionFile = Join-Path $PSScriptRoot 'web/version.txt'
    $builtVersion = if ([IO.File]::Exists($versionFile)) { ([IO.File]::ReadAllText($versionFile)).Trim() } else { 'dev' }
    $tag = if ($ReleaseTag) { $ReleaseTag.Trim() } else { $builtVersion.Split('+')[0].Trim() }
    $zipItem = Get-Item -LiteralPath $outputZip
    $zipSha256 = (Get-FileHash -LiteralPath $outputZip -Algorithm SHA256).Hash.ToLowerInvariant()
    $nowIso = [DateTimeOffset]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $mirrorBase = $MirrorBaseUrl.TrimEnd('/')
    $mirrorFile = "NahidaGIAStudio-$tag-net11.0-windows.zip"
    $entry = [ordered]@{
        version = $tag
        name = "NahidaGIAStudio $tag"
        isPrerelease = [bool]$Prerelease
        publishedAt = $nowIso
        releaseNotes = $ReleaseNotes
        htmlUrl = "https://github.com/$UpdateRepo/releases/tag/$tag"
        assetName = 'net11.0-windows.zip'
        assetSize = [int64]$zipItem.Length
        sha256 = $zipSha256
        downloadUrl = "$mirrorBase/$mirrorFile"
        fallbackDownloadUrls = @("https://github.com/$UpdateRepo/releases/download/$tag/net11.0-windows.zip")
    }
    $existingStable = $null
    $existingPreview = $null
    if ([IO.File]::Exists($manifestPath)) {
        try {
            $prevDoc = [IO.File]::ReadAllText($manifestPath) | ConvertFrom-Json
            if ($prevDoc.PSObject.Properties['stable']) { $existingStable = $prevDoc.stable }
            if ($prevDoc.PSObject.Properties['preview']) { $existingPreview = $prevDoc.preview }
        } catch {}
    }
    $manifest = [ordered]@{
        schema = 'nahidagia-release-manifest/1'
        generatedAt = $nowIso
        stable = if ($Prerelease) { $existingStable } else { $entry }
        preview = if ($Prerelease) { $entry } else { $existingPreview }
    }
    $manifestJson = ($manifest | ConvertTo-Json -Depth 6) + "`n"
    [IO.File]::WriteAllText($manifestPath, $manifestJson, [Text.UTF8Encoding]::new($false))
    Write-Host "Built $output, $outputZip, and $manifestPath (mirror file: $mirrorFile)"
} finally {
    try {
        if ([IO.Directory]::Exists($work) -and ($complete -or
            (!(Test-Path -LiteralPath $previous) -and !(Test-Path -LiteralPath $previousZip)))) {
            Assert-LocalPath $work
            if ([IO.Path]::GetDirectoryName($work) -ne $packaging) { throw "Unexpected work directory: $work" }
            Remove-Item -LiteralPath $work -Recurse -Force
        }
    } finally {
        if ($lock) { $lock.Dispose() }
        Pop-Location
    }
}

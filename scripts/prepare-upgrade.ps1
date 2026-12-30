param([string]$AppDir, [string]$ErrorFile)

$ErrorActionPreference = 'Stop'
try {
    $root = [IO.Path]::GetFullPath($AppDir)
    $tools = Join-Path $root '_internal\vendor\scrcpy-win64-v4.1'
    $targets = @(
        (Join-Path $root 'DDTool.exe')
        (Join-Path $tools 'scrcpy.exe')
        (Join-Path $tools 'adb.exe')
    )
    $files = $targets + @(
        (Join-Path $tools 'AdbWinApi.dll')
        (Join-Path $tools 'AdbWinUsbApi.dll')
    )

    # Never use adb kill-server: the default server may belong to another SDK.
    $requested = @{}
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $blocked = $null
        foreach ($proc in Get-Process -Name @('DDTool', 'scrcpy', 'adb') -ErrorAction SilentlyContinue) {
            try {
                # Keep a handle open while checking the image and stopping the process.
                $null = $proc.Handle
                $path = $proc.MainModule.FileName
                if ($targets -notcontains $path) { continue }
                $blocked = "Still running: $path (PID $($proc.Id))"
                if ($timer.ElapsedMilliseconds -ge 2000) {
                    $proc.Kill()
                } elseif (!$requested.ContainsKey($proc.Id)) {
                    $requested[$proc.Id] = $true
                    $null = $proc.CloseMainWindow()
                }
            } catch {
                # Processes may exit or be inaccessible. Check the actual files below.
                if ($path -and $targets -contains $path) {
                    $blocked = "Cannot stop $path - $($_.Exception.Message)"
                }
            } finally {
                $path = $null
                $proc.Dispose()
            }
        }

        foreach ($file in $files) {
            if (![IO.File]::Exists($file)) { continue }
            try {
                # Open without truncating, renaming or deleting the installed file.
                [IO.File]::Open($file, 'Open', 'ReadWrite', 'None').Dispose()
            } catch {
                $blocked = "Cannot replace $file - $($_.Exception.GetBaseException().Message)"
                break
            }
        }
        if (!$blocked) { exit 0 }
        Start-Sleep -Milliseconds 200
    } while ($timer.ElapsedMilliseconds -lt 10000)
    throw $blocked
} catch {
    Set-Content -LiteralPath $ErrorFile -Value $_.Exception.Message -Encoding UTF8
    exit 1
}

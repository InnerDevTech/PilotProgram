# Command line control for the local web server.
param([string]$Command = 'menu')

$FirstPort = 8080
$LastPort  = 8089
$Server    = Join-Path $PSScriptRoot 'server.ps1'
$StateFile = Join-Path ([IO.Path]::GetTempPath()) 'client-project-site.txt'
$Shell     = (Get-Process -Id $PID).Path

# Ask a port which process is serving our site. Returns nothing if it is not us.
function Get-ServerPid([int]$Port) {
    try {
        $request = [Net.WebRequest]::Create("http://localhost:$Port/__ping")
        $request.Timeout = 1000
        $request.Proxy = $null
        $response = $request.GetResponse()
        $reader = New-Object IO.StreamReader($response.GetResponseStream())
        $text = $reader.ReadToEnd()
        $response.Close()
        if ($text -match '^client-project (\d+)$') { return [int]$Matches[1] }
    } catch { }
}

function Test-PortBusy([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { return $client.ConnectAsync('127.0.0.1', $Port).Wait(300) }
    catch { return $false }
    finally { $client.Close() }
}

# The saved process ID counts only if that process also answers the ping.
function Get-Running {
    if (-not (Test-Path $StateFile)) { return }
    $parts = (Get-Content $StateFile -TotalCount 1) -split ' '
    if ($parts.Count -ne 2) { return }
    $savedPid = [int]$parts[0]; $port = [int]$parts[1]
    if ((Get-ServerPid $port) -eq $savedPid) {
        return [pscustomobject]@{ Id = $savedPid; Port = $port; Url = "http://localhost:$port/" }
    }
}

function Open-Site {
    $site = Get-Running
    if ($site) { Start-Process $site.Url } else { Write-Host 'The site is stopped. Run: site start' }
}

function Start-Site {
    $site = Get-Running
    if ($site) { Write-Host "Already running at $($site.Url)"; return }
    foreach ($port in $FirstPort..$LastPort) {
        if (Test-PortBusy $port) { continue }
        $options = @{
            FilePath     = $Shell
            ArgumentList = "-NoProfile -ExecutionPolicy Bypass -File `"$Server`" -Port $port"
            PassThru     = $true
        }
        if ($env:OS -eq 'Windows_NT') { $options.WindowStyle = 'Hidden' }
        $process = Start-Process @options
        foreach ($try in 1..40) {
            Start-Sleep -Milliseconds 250
            if ((Get-ServerPid $port) -eq $process.Id) {
                Set-Content $StateFile "$($process.Id) $port"
                Write-Host "Running at http://localhost:$port/"
                Write-Host "Wiki:      http://localhost:$port/wiki.html"
                return
            }
            if ($process.HasExited) { break }
        }
        if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force }
    }
    Write-Host "Could not start. Ports $FirstPort to $LastPort may all be in use."
    $script:Failed = $true
}

function Stop-Site {
    $site = Get-Running
    if (-not $site) { Write-Host 'Already stopped.'; return }
    Stop-Process -Id $site.Id -Force
    Remove-Item $StateFile
    Write-Host 'Stopped.'
}

function Show-Status {
    $site = Get-Running
    if ($site) { Write-Host "Running at $($site.Url) (process $($site.Id))" } else { Write-Host 'Stopped.' }
}

function Show-Help {
    Write-Host ''
    Write-Host '  site start     Turn the website on'
    Write-Host '  site stop      Turn the website off'
    Write-Host '  site status    Check if it is on'
    Write-Host '  site restart   Turn it off and on again'
    Write-Host '  site open      Open it in your browser'
    Write-Host ''
}

function Show-Menu {
    while ($true) {
        Write-Host ''
        Write-Host 'CLIENT PROJECT WEBSITE'
        Show-Status
        Write-Host '  1  Start and open'
        Write-Host '  2  Stop'
        Write-Host '  3  Close this menu'
        switch (Read-Host 'Type a number and press Enter') {
            '1' { Start-Site; if (-not $script:Failed) { Open-Site } }
            '2' { Stop-Site }
            '3' { return }
            default { Write-Host 'Please type 1, 2 or 3.' }
        }
    }
}

$script:Failed = $false
switch ($Command.ToLower()) {
    'menu'    { Show-Menu }
    'start'   { Start-Site }
    'stop'    { Stop-Site }
    'status'  { Show-Status }
    'restart' { Stop-Site; Start-Site }
    'open'    { Open-Site }
    'help'    { Show-Help }
    default   { Write-Host "Unknown command: $Command"; Show-Help; $script:Failed = $true }
}
if ($script:Failed) { exit 1 }
exit 0

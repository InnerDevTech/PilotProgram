# Small static file server. Only this computer can reach it.
param([int]$Port = 8080)

$Root = [IO.Path]::GetFullPath((Join-Path (Split-Path $PSScriptRoot) 'website'))
$Types = @{
    '.html' = 'text/html; charset=utf-8';  '.css' = 'text/css; charset=utf-8'
    '.js'   = 'text/javascript; charset=utf-8'; '.svg' = 'image/svg+xml'
    '.xml'  = 'application/xml; charset=utf-8'; '.txt' = 'text/plain; charset=utf-8'
    '.woff2' = 'font/woff2'; '.png' = 'image/png'
}

$listener = New-Object Net.HttpListener
$listener.Prefixes.Add("http://localhost:$Port/")
try { $listener.Start() } catch { exit 1 }

function Send($Context, [int]$Status, [string]$Type, [byte[]]$Bytes) {
    $response = $Context.Response
    $response.StatusCode = $Status
    $response.ContentType = $Type
    $response.Headers.Add('X-Content-Type-Options', 'nosniff')
    $response.Headers.Add('Cache-Control', 'no-cache')
    $response.ContentLength64 = $Bytes.Length
    if ($Context.Request.HttpMethod -ne 'HEAD') { $response.OutputStream.Write($Bytes, 0, $Bytes.Length) }
    $response.Close()
}
function Send-Text($Context, [int]$Status, [string]$Text) {
    Send $Context $Status 'text/plain; charset=utf-8' ([Text.Encoding]::UTF8.GetBytes($Text))
}

while ($listener.IsListening) {
    $context = $listener.GetContext()
    try {
        if ($context.Request.HttpMethod -notin 'GET', 'HEAD') { Send-Text $context 405 'Method not allowed'; continue }
        $path = [Uri]::UnescapeDataString($context.Request.Url.AbsolutePath)
        if ($path -eq '/__ping') { Send-Text $context 200 "client-project $PID"; continue }
        if ($path.EndsWith('/')) { $path += 'index.html' }

        # Resolve the path, then refuse anything outside the website folder.
        $file = [IO.Path]::GetFullPath((Join-Path $Root $path.TrimStart('/')))
        $inside = $file.StartsWith($Root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)
        if ($inside -and [IO.File]::Exists($file)) {
            $type = $Types[[IO.Path]::GetExtension($file).ToLower()]
            if (-not $type) { $type = 'application/octet-stream' }
            Send $context 200 $type ([IO.File]::ReadAllBytes($file))
        } else { Send-Text $context 404 'Page not found' }
    } catch {
        # A closed browser tab or a bad address must not stop the server.
        try { $context.Response.Abort() } catch { }
    }
}

param(
    [Parameter(Mandatory)][Uri]$BackendOrigin,
    [string]$OutputPath = (Join-Path $PSScriptRoot '../frontend/vercel.json')
)
$ErrorActionPreference = 'Stop'
if ($BackendOrigin.Scheme -ne 'https' -or !$BackendOrigin.IsAbsoluteUri -or
    $BackendOrigin.AbsolutePath -ne '/' -or $BackendOrigin.Query -or $BackendOrigin.Fragment -or
    $BackendOrigin.UserInfo -or $BackendOrigin.IsLoopback) {
    throw 'Supply only the approved backend HTTPS origin.'
}
$origin = $BackendOrigin.GetLeftPart([UriPartial]::Authority)
$config = @{
    framework = 'vite'
    buildCommand = 'npm run build'
    outputDirectory = 'dist'
    rewrites = @(
        @{source = '/api/:path*'; destination = "$origin/api/:path*"}
        @{source = '/health'; destination = "$origin/health"}
        @{source = '/ready'; destination = "$origin/ready"}
        @{source = '/(.*)'; destination = '/index.html'}
    )
    headers = @(
        @{source = '/(.*)'; headers = @(
            @{key = 'X-Content-Type-Options'; value = 'nosniff'}
            @{key = 'Referrer-Policy'; value = 'no-referrer'}
            @{key = 'X-Frame-Options'; value = 'DENY'}
        )}
    )
}
$target = [IO.Path]::GetFullPath($OutputPath)
if (Test-Path -LiteralPath $target) {
    throw 'frontend/vercel.json already exists. Review the existing configuration before replacing it.'
}
[IO.File]::WriteAllText($target, (($config | ConvertTo-Json -Depth 8) + [Environment]::NewLine))
Write-Output 'Prepared a local Vercel rewrite configuration.'

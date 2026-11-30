param([string]$BaseUrl = 'http://127.0.0.1:5173')
$ErrorActionPreference = 'Stop'
$origin = [Uri]$BaseUrl
if (-not $origin.IsAbsoluteUri -or ($origin.Scheme -ne 'https' -and -not ($origin.Scheme -eq 'http' -and $origin.IsLoopback)) -or $origin.UserInfo -or $origin.Query -or $origin.Fragment -or $origin.AbsolutePath -ne '/') { throw 'Use an HTTPS origin, or HTTP on loopback, without credentials or a path.' }
$base = $origin.AbsoluteUri.TrimEnd('/')
$results = @()
foreach ($route in @('/api/v1/health/ready','/api/v1/health/assessment')) {
    $response = Invoke-WebRequest -Uri ($base + $route) -TimeoutSec 20 -UseBasicParsing
    $body = $response.Content | ConvertFrom-Json
    if ($response.StatusCode -ne 200 -or $body.status -ne 'ready') { throw ('Readiness check failed: ' + $route) }
    if ($response.Headers['Cache-Control'] -notmatch 'no-store') { throw 'Readiness response is missing the no-store policy.' }
    $results += [pscustomobject]@{Route=$route;Status='ready'}
}
$rejected = $false
try { Invoke-WebRequest -Uri ($base + '/api/v1/predictions') -TimeoutSec 20 -UseBasicParsing | Out-Null }
catch { if ([int]$_.Exception.Response.StatusCode -eq 401) { $rejected=$true } else { throw } }
if (-not $rejected) { throw 'Assessment history must require authentication.' }
$results += [pscustomobject]@{Route='/api/v1/predictions';Status='anonymous access rejected (401)'}
$results | ConvertTo-Json
Write-Output 'Point-in-time checks passed. Configure an external monitor separately for ongoing alerts.'

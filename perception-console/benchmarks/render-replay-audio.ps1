param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [string]$EnglishVoice = 'Microsoft Zira Desktop - English (United States)'
)

$ErrorActionPreference = 'Stop'
$clips = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$output = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$voice = New-Object -ComObject SAPI.SpVoice
$token = $voice.GetVoices() | Where-Object { $_.GetDescription() -ceq $EnglishVoice } | Select-Object -First 1
if (!$token) { throw "Windows voice unavailable: $EnglishVoice" }
$voice.Voice = $token

foreach ($clip in $clips) {
    if ($clip.file -cnotmatch '^[a-f0-9]{64}\.wav$') { throw 'Invalid replay clip filename' }
    $target = Join-Path $output $clip.file
    if ($clip.lang -cne 'en') { throw 'Operator replay audio requires English' }
    $stream = New-Object -ComObject SAPI.SpFileStream
    $stream.Open($target, 3, $false)
    try {
        $voice.AudioOutputStream = $stream
        $words = [System.Security.SecurityElement]::Escape($clip.text).Replace('Nav2', 'Nav two').Replace('1.8', 'one point eight')
        $words = $words -replace '\. (?=\p{Lu})', '.<silence msec="200"/>'
        $null = $voice.Speak("<speak>$words</speak>", 8)
    } finally {
        $stream.Close()
    }
    if ((Get-Item -LiteralPath $target).Length -le 44) { throw "Empty replay clip: $($clip.file)" }
}

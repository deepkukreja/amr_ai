param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][string]$OutputDirectory,
    [Parameter(Mandatory)][string]$HindiModel,
    [string]$Python = 'python',
    [string]$EnglishVoice = 'Microsoft Zira Desktop - English (United States)'
)

$ErrorActionPreference = 'Stop'
$clips = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$output = (New-Item -ItemType Directory -Path $OutputDirectory -Force).FullName
$model = (Resolve-Path -LiteralPath $HindiModel).Path
$voice = New-Object -ComObject SAPI.SpVoice
$token = $voice.GetVoices() | Where-Object { $_.GetDescription() -ceq $EnglishVoice } | Select-Object -First 1
if (!$token) { throw "Windows voice unavailable: $EnglishVoice" }
$voice.Voice = $token

foreach ($clip in $clips) {
    if ($clip.file -cnotmatch '^[a-f0-9]{64}\.wav$') { throw 'Invalid replay clip filename' }
    $target = Join-Path $output $clip.file
    if ($clip.lang -eq 'en') {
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
    } elseif ($clip.lang -eq 'hi') {
        $words = $clip.text.Replace('Nav2', 'नैव टू').Replace('1.8', 'एक दशमलव आठ')
        & $Python -m piper_tts -m $model -f $target -- $words
        if ($LASTEXITCODE -ne 0) { throw "Piper failed to render $($clip.file)" }
    } else {
        throw "Unsupported replay audio language: $($clip.lang)"
    }
    if ((Get-Item -LiteralPath $target).Length -le 44) { throw "Empty replay clip: $($clip.file)" }
}

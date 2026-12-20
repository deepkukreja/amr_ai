$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$tts = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $tts.SetOutputToWaveFile($env:RBW_WAV)
    $tts.SelectVoice("Microsoft Zira Desktop")
    $tts.Speak($env:RBW_LINE)
} finally {
    $tts.Dispose()
}

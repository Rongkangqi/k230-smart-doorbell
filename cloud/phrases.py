"""Optional offline Chinese replies. Only constant IDs cross the HTTP boundary."""

import asyncio
import base64
import os
import shutil
import subprocess

MESSAGES = {
    "leave": "您好，快递请放在门口，谢谢。",
    "wait": "您好，请稍等一下，马上就来。",
    "contact": "您好，请通过电话联系，谢谢。",
}
PACKET = 2560


def synthesize(key):
    if key not in MESSAGES or os.name != "nt":
        raise ValueError("unsupported phrase")
    # No client text, files, profile or network speech provider.
    script = """
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
$audio=New-Object System.IO.MemoryStream
try {
  $voice.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet,[System.Speech.Synthesis.VoiceAge]::NotSet,0,[cultureinfo]'zh-CN')
  if ($voice.Voice.Culture.Name -ne 'zh-CN') {throw 'No Chinese voice'}
  $fmt=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
  $voice.Volume=55
  $voice.SetOutputToAudioStream($audio,$fmt)
  $voice.Speak('PHRASE')
  [Console]::Write([Convert]::ToBase64String($audio.ToArray()))
} finally {$voice.Dispose(); $audio.Dispose()}
""".replace("PHRASE", MESSAGES[key])
    cmd = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    shell = shutil.which("powershell.exe")
    if not shell:
        raise ValueError("missing synthesizer")
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-EncodedCommand", cmd],
        capture_output=True,
        timeout=12,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    data = base64.b64decode(result.stdout, validate=True)
    if not PACKET < len(data) < 320000 or len(data) % 2 or not any(data):
        raise ValueError("invalid PCM")
    return data + bytes(-len(data) % PACKET)


async def send(data, speak, allowed):
    loop = asyncio.get_running_loop()
    start = loop.time()
    for offset in range(0, len(data), PACKET):
        await asyncio.sleep(max(0, start + offset / 32000 - loop.time()))
        if not allowed():
            return False
        await speak("/speak", data[offset : offset + PACKET])
    return True

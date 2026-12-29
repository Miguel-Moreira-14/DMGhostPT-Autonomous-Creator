"""Launched only with an explicitly installed local model directory."""
import json
import sys
import wave
from pathlib import Path


def load_pcm16(path):
    import numpy as np
    with wave.open(str(path), 'rb') as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
            raise ValueError('A transcrição exige PCM16 mono a 16 kHz extraído pelo FFmpeg.')
        return np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2').astype(np.float32) / 32768


def main():
    from faster_whisper import WhisperModel
    model_dir, audio, output = map(Path, sys.argv[1:4])
    words = "--words" in sys.argv[4:]
    model = WhisperModel(str(model_dir), device='cpu', compute_type='int8', cpu_threads=6,
                         local_files_only=True)
    # FFmpeg already decoded the media; avoid a second decoder and PyAV version coupling.
    segments, info = model.transcribe(load_pcm16(audio), beam_size=5 if "--pt" in sys.argv[4:] else 3, vad_filter=True,
                                      language="pt" if "--pt" in sys.argv[4:] else None,
                                      condition_on_previous_text=False, word_timestamps=words)
    result = []
    for item in segments:
        result.append({'start':item.start,'end':item.end,'text':item.text.strip(),
                       'avg_logprob':item.avg_logprob,'no_speech_prob':item.no_speech_prob})
        if words:
            result[-1]['words'] = [{'start':w.start,'end':w.end,'text':w.word.strip()}
                                   for w in item.words or [] if w.word.strip()]
        output.with_suffix('.progress').write_text(str(min(1,item.end/max(info.duration,.01))))
    output.write_text(json.dumps({'language':info.language,'segments':result},ensure_ascii=False),encoding='utf-8')


if __name__ == '__main__':
    main()

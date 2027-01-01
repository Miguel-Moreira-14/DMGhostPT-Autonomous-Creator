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


def mic_windows(parts):
    """Trim long silences and retain a sample clock for each 20 ms frame."""
    import numpy as np
    audio=np.concatenate(parts)
    frames=audio[:len(audio)//320*320].reshape(-1,320)
    if not len(frames):
        return
    rms=np.sqrt(np.mean(frames**2,axis=1))
    keep=np.convolve((rms>.009).astype(int),np.ones(min(27,len(frames))),mode="same")>0
    indexes=np.flatnonzero(keep)
    for i in range(0,len(indexes),1500):
        ids=indexes[i:i+1500]
        yield frames[ids].flatten(),ids,rms[ids]


def mic_time(a,b,ids,level):
    import numpy as np
    lo=max(0,round(a*50))
    hi=min(len(ids),max(lo+1,round(b*50)))
    active=np.flatnonzero(level[lo:hi]>.003)+lo
    if not len(active):
        return None
    # Whisper can attach the previous silence to a word. Keep one voiced span.
    spans=np.split(active,np.flatnonzero(np.diff(ids[active])>12)+1)
    span=max(spans,key=lambda x:level[x].sum())
    return float(ids[span[0]]*.02),float((ids[span[-1]]+1)*.02)


def game_windows(parts):
    start=0
    for part in parts:
        for i in range(0,len(part),480000):
            yield part[i:i+480000],(start+i)/16000,None
        start+=len(part)


def voice_band(path):
    import numpy as np
    with wave.open(str(path)) as f:
        if f.getnchannels()!=2 or f.getframerate()!=16000 or f.getsampwidth()!=2:
            raise ValueError("Expected 16 kHz stereo PCM")
        samples=np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,f.getnchannels()).astype('float32')/32768
    if not len(samples):
        return np.empty(0,dtype="float32")
    levels=np.std(samples,axis=0)
    audio=samples[:,levels.argmax()] if min(levels)<.15*max(levels) else samples.mean(axis=1)
    n=512
    window=np.sqrt(np.hanning(n))
    pcm=np.pad(audio,n)
    out=np.zeros(len(pcm))
    for k in (0,n//2):
        blocks=pcm[k:k+(len(pcm)-k)//n*n].reshape(-1,n)
        spec=np.fft.rfft(blocks*window,axis=1)
        amp=np.abs(spec)
        # Attenuate broadband bursts and retain tonal speech harmonics.
        floor=np.mean(amp[:,6:125],axis=1,keepdims=True)
        mask=np.clip((amp-.85*floor)/(amp+1e-8),.12,1)
        mask[:,:5]=0
        mask[:,140:]=0
        filtered=np.fft.irfft(spec*mask,axis=1)*window
        out[k:k+filtered.size]+=filtered.ravel()
    result=out[n:-n].astype('float32')
    return np.tanh(result*(.08/max(.002,result.std()))).astype('float32')


def refine_calls(model, rows, path, start, duration, lead):
    """Replace uncertain calls only when the longer reading agrees in time and vocabulary."""
    import numpy as np
    import re
    from difflib import SequenceMatcher
    with wave.open(str(path)) as f:
        x=np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,2).astype('float32')/32768
    if not len(x):
        return rows
    samples=x[:,x.std(axis=0).argmax()]
    phrases,_=model.transcribe(samples,language="en",beam_size=4,temperature=0,
        word_timestamps=True,condition_on_previous_text=False,repetition_penalty=1.1,
        no_repeat_ngram_size=6,max_new_tokens=96,
        hotwords="squadmate, squadmates, tac map, loadout, squad, UAV, gas, target, kill, down, Gulag, enemy, mags, player")
    def norm(text):
        return re.sub(r"[^a-z0-9]","",text.casefold())
    for phrase in phrases:
        words=phrase.words or []
        if not 2<=len(words)<=12 or phrase.avg_logprob<-.85 or phrase.no_speech_prob>.45:
            continue
        if np.mean([w.probability for w in words])<.77:
            continue
        a,b=words[0].start-lead,words[-1].end-lead
        if a<0 or b>duration or any(w.end-w.start<.02 or w.end-w.start>1.3 for w in words):
            continue
        old=[row for row in rows if a+start-.12<=(row[1]+row[2])/2<=b+start+.12]
        if not old or len(old)>len(words)+1:
            continue
        before=norm(" ".join(row[3] for row in old))
        after=norm(phrase.text)
        if before==after or SequenceMatcher(None,before,after).ratio()<.62:
            continue
        others=[r for r in rows if r not in old]
        if any(r[1]<start+b and r[2]>start+a for r in others):
            continue
        rows=others+[[old[0][0],round(start+w.start-lead,3),round(start+w.end-lead,3),w.word.strip()]
                     for w in words]
    return sorted(rows,key=lambda x:x[1])


def montage(model, manifest, output):
    import numpy as np
    plan=json.loads(manifest.read_text("utf8"))
    results=[]
    for track in plan["tracks"]:
        parts=[load_pcm16(Path(f"{i}-{track}.wav")) for i in range(plan["count"])]
        mic=track==2
        windows=mic_windows(parts) if mic else game_windows(parts)
        for index,(chunk,clock,level) in enumerate(windows):
            first=len(results)
            origin=clock
            length=len(chunk)/16000
            if len(chunk)<3200 or np.max(np.abs(chunk))<.015:
                continue
            if not mic:
                chunk=np.pad(chunk,(3200,4800))
                clock-=.2
            segments,info=model.transcribe(chunk,language="pt" if mic and plan["pt"] else None,
                beam_size=5,max_new_tokens=160,
                hotwords=None if mic else "squadmate, squadmates, tac map, loadout, squad, UAV, gas, target, kill, down, Gulag, enemy, mags, player",
                temperature=0,word_timestamps=True,condition_on_previous_text=False,
                repetition_penalty=1.05 if mic else 1.1,no_repeat_ngram_size=6,vad_filter=False)
            segments=list(segments)
            terms=[w.word.strip().casefold() for s in segments for w in s.words or []]
            loop=any(len(set(terms[i:i+6]))<=2 for i in range(len(terms)-5))
            if not mic and all(len(x)<=480000 for x in parts) and (
                    loop or info.language=="pt" or not terms or
                    not any(s.avg_logprob>=-.9 for s in segments)):
                # When gunfire dominates, re-decode the stronger channel with a
                # spectral mask. Keep the two passes on the same sample clock.
                enhanced=voice_band(Path(f"{index}-band.wav"))
                retry,language=model.transcribe(enhanced,language=None,beam_size=3,
                    temperature=0,word_timestamps=True,condition_on_previous_text=False,
                    repetition_penalty=1.1,no_repeat_ngram_size=6,max_new_tokens=96)
                retry=[s for s in retry if s.words and s.avg_logprob>=-1 and
                       s.no_speech_prob<=.5 and np.mean([w.probability for w in s.words])>=.55]
                if (retry and (not plan["pt"] or language.language in ("pt","en"))
                        and sum(len(s.words) for s in retry)>=max(2,len(terms)*.65)):
                    segments,info=retry,language
                    clock+=.2
                    loop=False
            if not mic and loop:
                # Retry in the detected language. Keep the primary if the retry loses speech.
                retry,_=model.transcribe(chunk[3200:-4800],language=info.language,
                    beam_size=4,max_new_tokens=96,temperature=0,word_timestamps=True,
                    condition_on_previous_text=False,repetition_penalty=1.1,
                    no_repeat_ngram_size=6,vad_filter=False)
                retry=[s for s in retry if s.words and s.avg_logprob>=-1.05 and
                       s.no_speech_prob<=.55 and np.mean([w.probability for w in s.words])>=.51]
                if sum(len(s.words) for s in retry)>=len(terms)*.55:
                    segments=retry
                    clock+=.2
            history=[]
            looping=False
            for s in segments:
                if looping:
                    break
                if not mic and plan["pt"] and info.language not in ("pt","en"):
                    continue
                if any(term in s.text.casefold() for term in ("subtitles by","legendas por","amara.org","subscreva o canal","thanks for watching")):
                    continue
                words=[w for w in s.words or [] if w.word.strip() and .01<w.end-w.start<2.5]
                if not mic and len(words)==1 and len(words[0].word.strip())<=2:
                    continue
                if not words or s.avg_logprob< -1.05 or s.no_speech_prob>.55:
                    continue
                conf=float(np.mean([w.probability for w in s.words]))
                if conf<(.35 if mic else .51) or len(words)>max(6,8*(s.end-s.start)):
                    continue
                if len(words)>=12 and len({w.word.casefold() for w in words})<.30*len(words):
                    continue
                for word in words:
                    if not mic:
                        history.append(word.word.strip().lower().strip(".,!?"))
                        if len(history)>=6 and len(set(history[-6:]))<=2:
                            # Repeated low-diversity tail following a noisy callout.
                            looping=True
                            del results[-3:]
                            break
                    span=mic_time(word.start,word.end,clock,level) if mic else (
                        max(word.start,word.end-.85)+clock,word.end+clock)
                    if span:
                        results.append([track,round(span[0],3),round(span[1],3),word.word.strip()])
            if not mic:
                rows=[r for r in results[first:] if origin<=(r[1]+r[2])/2<origin+length]
                if (rows and info.language=="en" and len(rows)>=3
                        and all(len(x)<=480000 for x in parts) and length<=26):
                    rows=refine_calls(model,rows,Path(f"{index}-context.wav"),
                                      origin,length,plan["lead"][index])
                results[first:]=rows
    output.write_text(json.dumps(results,ensure_ascii=False),encoding="utf8")


def main():
    from faster_whisper import WhisperModel
    model_dir, audio, output = map(Path, sys.argv[1:4])
    words = "--words" in sys.argv[4:]
    model = WhisperModel(str(model_dir), device='cpu', compute_type='int8', cpu_threads=6,
                         local_files_only=True)
    if "--montage" in sys.argv[4:]:
        return montage(model,audio,output)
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

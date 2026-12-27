"""Best-effort Windows process memory sampling, without additional packages."""
import json
import os
import subprocess
import threading
import time


class ResourceMonitor:
    def __init__(self):
        self.stop_event=threading.Event();self.samples=[];self.errors=[]
        self.thread=threading.Thread(target=self.sample,daemon=True)

    def start(self): self.thread.start()

    def sample(self):
        while not self.stop_event.is_set():
            try:
                # All Ollama processes are measured separately; include this caveat in report.
                command=f'''$all=@(Get-CimInstance Win32_Process); $ids=@({os.getpid()});
                do {{ $new=@($all | Where-Object {{$_.ParentProcessId -in $ids -and $_.ProcessId -notin $ids}} | ForEach-Object {{$_.ProcessId}}); $ids+=$new }} while($new.Count);
                $app=@(Get-Process -Id $ids -ErrorAction SilentlyContinue); $modelIds=@(Get-Process -Name '*ollama*' -ErrorAction SilentlyContinue | ForEach-Object {{$_.Id}});
                do {{ $new=@($all | Where-Object {{$_.ParentProcessId -in $modelIds -and $_.ProcessId -notin $modelIds}} | ForEach-Object {{$_.ProcessId}}); $modelIds+=$new }} while($new.Count);
                $ollama=@(Get-Process -Id $modelIds -ErrorAction SilentlyContinue); $scopeIds=@($ids+$modelIds);
                $gpu=Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue;
                $vram=$null; if($gpu) {{$vram=($gpu.CounterSamples | Where-Object {{$_.InstanceName -match '^pid_(\\d+)_' -and [int]$Matches[1] -in $scopeIds}} | Measure-Object CookedValue -Sum).Sum}}
                @{{app_working_set=($app | Measure-Object WorkingSet64 -Sum).Sum;ollama_working_set=($ollama | Measure-Object WorkingSet64 -Sum).Sum;dedicated_gpu_bytes=$vram}} | ConvertTo-Json -Compress'''
                r=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True,timeout=12,
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if r.returncode: raise RuntimeError(r.stderr[-300:])
                self.samples.append(dict(json.loads(r.stdout),monotonic=time.monotonic()))
            except Exception as exc: self.errors.append(str(exc))
            self.stop_event.wait(5)

    def finish(self):
        self.stop_event.set();self.thread.join(timeout=13)
        return {'samples':self.samples,'errors':self.errors,
                'sampled_peak_ram_bytes':max((sum(s.get(k) or 0 for k in ['app_working_set','ollama_working_set']) for s in self.samples),default=None),
                'ram_scope':'Working sets: backend/descendants plus all Ollama processes; shared pages may be counted twice, 5-second sampling.',
                'peak_vram_bytes':max((s['dedicated_gpu_bytes'] for s in self.samples if s.get('dedicated_gpu_bytes') is not None),default=None),
                'vram_limitation':'Windows GPU Process Memory dedicated usage for backend/descendants and Ollama/descendants, sampled every approximately 5 seconds; shared GPU memory excluded.'}

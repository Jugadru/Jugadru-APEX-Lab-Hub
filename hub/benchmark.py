"""Bounded, isolated Godot render benchmark and evidence-based frame statistics."""
import argparse
import csv
import re
import json
import math
import os
from pathlib import Path
import platform
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import time
import uuid

from . import graphics as g, geometry, orchestrator as o
from .registry import Registry, encode, ident, now

FIXTURE=Path(__file__).resolve().parent/"benchmark_scene.gd"
MODES={"headless","software","render"}
PROFILES={"eco","balanced"}
SAMPLES={120,600,1800}
DEADLINE=120
LIMIT=2*1024*1024
PROJECT='''[application]
config/name="APEX Isolated Benchmark"
[display]
window/size/viewport_width=1920
window/size/viewport_height=1080
window/size/window_width_override=1920
window/size/window_height_override=1080
window/vsync/vsync_mode=0
[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
'''
def stats(values):
    o.require(isinstance(values,list) and len(values) in SAMPLES and
              all(type(x) in (int,float) and math.isfinite(x) and 0<x<=120_000_000 and int(x)==x for x in values),"Invalid frame samples")
    s=sorted(values)
    q=lambda p:s[math.ceil(p*len(s))-1]/1000
    return {"samples":len(s),"mean_ms":sum(s)/len(s)/1000,"median_ms":statistics.median(s)/1000,
            "p95_ms":q(.95),"p99_ms":q(.99),"max_ms":s[-1]/1000,
            "observed_loop_fps":len(s)*1_000_000/sum(s),
            "over_16_67ms":sum(x>1_000_000/60 for x in s),"over_33_33ms":sum(x>1_000_000/30 for x in s)}

def label(v):
    o.require(isinstance(v,str) and len(v)<=160 and all(c.isprintable() for c in v),"Invalid device label")
    return v

def accept(data,mode,profile,count,asset):
    o.require(isinstance(data,dict) and data.get("schema")==1 and data.get("mode")==mode and
              data.get("profile")==profile and data.get("cars")==24 and data.get("warmup")==60 and
              data.get("asset") is asset and isinstance(data.get("samples"),list) and len(data["samples"])==count,
              "Benchmark identity mismatch")
    for k in ("adapter","vendor","renderer","display"):label(data[k])
    o.require(data["renderer"]=="gl_compatibility" or (mode=="headless" and data["renderer"] in ("","dummy")),"Unexpected renderer")
    o.require(isinstance(data["viewport"],list) and len(data["viewport"])==2 and
              all(type(x) is int and 0<=x<=16384 for x in data["viewport"]) and
              g.number(data["draw_calls_peak"],0,1000000),"Invalid viewport evidence")
    if mode=="headless":
        o.require(data["display"].lower()=="headless","Expected headless display")
    else:
        o.require(data["display"].lower()!="headless" and data["viewport"]==[1920,1080] and
                  bool(data["adapter"]) and data["draw_calls_peak"]>0,"Rendered 1080p evidence missing")
    result=stats(data["samples"])
    # No FPS claim from headless loop; measured rendered loop is not GPU execution time.
    if mode=="headless":
        result["observed_loop_fps"]=None
        result["frame_budget"]="NOT_RUN"
    else:
        result["frame_budget"]="60_FPS_TARGET" if result["p95_ms"]<=1000/60 else "30_FPS_TARGET" if result["p95_ms"]<=1000/30 else "BELOW_TARGET"
    return result

PCI=re.compile(r"[0-9a-fA-F]{4,8}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]\Z")

def parse_nvidia(raw):
    rows=[]
    for fields in csv.reader(raw.splitlines()):
        if len(rows)>=16:break
        if len(fields)!=10:continue
        name,driver,pci,total,used,util,temp,power,clock,memclock=[x.strip() for x in fields]
        try:
            name=label(name);driver=label(driver)
            if not name or not driver:continue
        except ValueError:continue
        def num(v,maximum,integer=True):
            try:
                x=int(v) if integer else float(v)
                return x if math.isfinite(x) and 0<=x<=maximum else None
            except ValueError:return None
        total=num(total,1048576);used=num(used,1048576)
        if total is not None and used is not None and used>total:used=None
        rows.append({"name":name,"driver":driver,"pci_bus_id":pci.lower() if PCI.fullmatch(pci) else None,
                     "vram_total_mib":total,"vram_used_mib":used,"utilization_pct":num(util,100),
                     "temperature_c":num(temp,150),"power_w":num(power,2000,False),
                     "graphics_clock_mhz":num(clock,20000),"memory_clock_mhz":num(memclock,20000)})
    return rows

def nvidia():
    path=shutil.which("nvidia-smi",path=os.defpath)
    if not path:return []
    fields="name,driver_version,pci.bus_id,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw,clocks.current.graphics,clocks.current.memory"
    try:
        p=subprocess.run([path,"--query-gpu="+fields,"--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=2,
                         env={"PATH":os.defpath,"LANG":"C.UTF-8"},check=True)
        o.require(len(p.stdout)<=8192,"GPU telemetry too large")
        return parse_nvidia(p.stdout)
    except (ValueError,OSError,subprocess.SubprocessError):return []

def display_arguments(mode):
    o.require(mode in MODES,"Unsupported display mode")
    if mode=="headless":return ["--headless"]
    # Physical X11 window managers can clamp a decorated 1080p window to
    # the desktop work area. Request fullscreen, then validate actual viewport.
    return ["--resolution","1920x1080","--fullscreen" if mode=="render" else "--windowed"]

def native_command(args,address_space_mib=None):
    if address_space_mib is None:return list(args)
    o.require(type(address_space_mib) is int and 512<=address_space_mib<=65536,"Invalid native address space limit")
    tool=Path("/usr/bin/prlimit")
    o.require(tool.is_file() and os.access(tool,os.X_OK),"prlimit unavailable")
    n=address_space_mib*1024**2
    return [str(tool),"--as="+str(n)+":"+str(n),"--core=0:0","--",*args]

def runtime_child(parent,binary):
    # GNU time directly spawns the trusted runtime; never match by truncated name.
    try:
        children=Path("/proc")/str(parent)/"task"/str(parent)/"children"
        ids=children.read_text().split()
        if len(ids)!=1 or not ids[0].isdigit():return None
        pid=int(ids[0]);proc=Path("/proc")/str(pid)
        if (proc/"exe").resolve(strict=True)!=Path(binary).resolve(strict=True):return None
        fields=(proc/"stat").read_text().rsplit(")",1)[1].split()
        if len(fields)<20 or int(fields[1])!=parent or fields[0]=="Z":return None
        return {"pid":pid,"start_ticks":int(fields[19])}
    except (OSError,ValueError,IndexError):return None

def single_gpu_index(tool):
    # Deliberately conservative: only an unambiguous single NVIDIA board.
    p=subprocess.run([tool,"--query-gpu=index,pci.bus_id","--format=csv,noheader,nounits"],
        stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=2,
        env={"PATH":os.defpath,"LANG":"C"},check=True)
    if len(p.stdout)>4096:return None
    rows=list(csv.reader(p.stdout.splitlines()))
    if len(rows)!=1 or len(rows[0])!=2:return None
    index,pci=[x.strip() for x in rows[0]]
    if not index.isdigit() or not 0<=int(index)<16 or not PCI.fullmatch(pci):return None
    return {"index":int(index),"pci_bus_id":pci.lower()}

def parse_pmon(raw,index,pid):
    """Return only exact PID/device rows from the second timed monitoring cycle."""
    if not isinstance(raw,str) or len(raw)>65536:return []
    header=None;cycles={};sequence=[]
    for line in raw.splitlines():
        line=line.lstrip()
        if not line:continue
        if line.startswith("#"):
            # NVIDIA drivers may attach the timestamp label directly to '#'.
            names=line[1:].split()
            names=[x.lower() for x in names]
            if len(names)>=7 and names[:4]==["time","gpu","pid","type"] and names[-1]=="command" and len(set(names))==len(names) and {"sm","mem","fb"}<=set(names):
                header=names
            continue
        fields=line.split()
        if header is None or len(fields)<len(header):continue
        row=dict(zip(header,fields))
        stamp=row["time"]
        if not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}",stamp):continue
        h,m,s=map(int,stamp.split(":"))
        if h>23 or m>59 or s>59:continue
        sec=h*3600+m*60+s
        if not sequence or sequence[-1]!=sec:sequence.append(sec)
        cycles.setdefault(sec,[])
        if row["gpu"]!=str(index) or row["pid"]!=str(pid):continue
        def value(key,limit):
            v=row[key]
            if v=="-":return None
            if not v.isdigit() or not 0<=int(v)<=limit:raise ValueError("Invalid pmon metric")
            return int(v)
        if row["type"] not in ("G","C+G","C/G"):continue
        try:
            sample={"time":stamp,"type":row["type"],"sm_pct":value("sm",100),
                    "memory_activity_pct":value("mem",100),"framebuffer_mb":value("fb",1048576)}
        except ValueError:continue
        cycles[sec].append(sample)
    if len(sequence)!=2 or not 1<=(sequence[1]-sequence[0])%86400<=3:return []
    # Initial cycle can describe work before the monitor started.
    result=cycles[sequence[1]]
    return result if len(result)==1 else []

def pmon_observe(parent,binary):
    tool=shutil.which("nvidia-smi",path=os.defpath)
    if not tool:return None
    try:
        before=runtime_child(parent,binary)
        if before is None:return None
        device=single_gpu_index(tool)
        if device is None or runtime_child(parent,binary)!=before:return None
        started=time.monotonic()
        result=subprocess.run([tool,"pmon","-i",str(device["index"]),"-s","um","-d","1","-c","2","-o","T"],
            stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=4,
            env={"PATH":os.defpath,"LANG":"C","TZ":"UTC"},check=True)
        elapsed=time.monotonic()-started
        if not 0<elapsed<=4 or runtime_child(parent,binary)!=before:return None
        if single_gpu_index(tool)!=device or runtime_child(parent,binary)!=before:return None
        rows=parse_pmon(result.stdout,device["index"],before["pid"])
        if not rows:return None
        # Preserve only this benchmark's measurements; no unrelated process names/PIDs.
        return {"identity":before,"device":device,"interval_seconds":elapsed,"samples":rows,
                "binding":"GNU time direct child executable and start ticks before/after; unique NVIDIA index/PCI before/after"}
    except (OSError,ValueError,subprocess.SubprocessError):return None

def process_gpu_summary(mode,telemetry,gpu):
    if mode!="render":return {"status":"NOT_RUN"}
    captures=[x["pmon"] for x in telemetry if x.get("pmon") is not None]
    expected_pci=gpu.get("candidate_pci_bus_id")
    identities={(x["identity"]["pid"],x["identity"]["start_ticks"]) for x in captures}
    devices={(x["device"]["index"],x["device"]["pci_bus_id"]) for x in captures}
    valid=(gpu.get("identity_method")=="UNIQUE_PCI_CANDIDATE" and gpu.get("classification")=="NVIDIA_OBSERVED"
        and bool(expected_pci) and len(identities)==1 and len(devices)==1 and next(iter(devices))[1]==expected_pci)
    rows=[];seen=set()
    if valid:
        for capture in captures:
            o.require(0<capture["interval_seconds"]<=4 and len(capture["samples"])==1
                      and capture["binding"]=="GNU time direct child executable and start ticks before/after; unique NVIDIA index/PCI before/after",
                      "Invalid process sample binding")
            x=capture["samples"][0]
            o.require(x["type"] in ("G","C+G","C/G") and re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}",x["time"]) is not None
                      and all(x[k] is None or type(x[k]) is int and 0<=x[k]<=n
                              for k,n in (("sm_pct",100),("memory_activity_pct",100),("framebuffer_mb",1048576))),
                      "Invalid process sample")
            if x["time"] not in seen:seen.add(x["time"]);rows.append(x)
    def peak(key):return max((x[key] for x in rows if x[key] is not None),default=None)
    positive=sum(x["sm_pct"] is not None and x["sm_pct"]>0 for x in rows)
    return {"status":"PASS" if positive else "INCONCLUSIVE","samples":len(rows),"positive_sm_samples":positive,
            "runtime_pid":next(iter(identities))[0] if valid else None,"pci_bus_id":expected_pci if valid else None,
            "peak_sm_pct":peak("sm_pct"),"peak_memory_activity_pct":peak("memory_activity_pct"),
            "peak_framebuffer_mb":peak("framebuffer_mb"),
            "scope":"NVIDIA pmon process activity in sampled intervals; not exclusive GPU time, sustained throughput or aggregate VRAM isolation"}

def run_process(args,project,work,name,mode,collect=False,address_space_mib=None):
    home=work/"home";home.mkdir(mode=0o700,exist_ok=True)
    env={"PATH":os.defpath,"LANG":"C.UTF-8","HOME":str(home),"XDG_CONFIG_HOME":str(home/"config"),
         "XDG_CACHE_HOME":str(home/"cache"),"XDG_DATA_HOME":str(home/"data")}
    if mode!="headless":
        for k in ("DISPLAY","XAUTHORITY","XDG_RUNTIME_DIR","WAYLAND_DISPLAY"):
            if k in os.environ:env[k]=os.environ[k]
        if mode=="software":env["LIBGL_ALWAYS_SOFTWARE"]="1"
    log=work/(name+".log")
    metric=work/(name+".metrics")
    timer=Path("/usr/bin/time")
    o.require(timer.is_file() and os.access(timer,os.X_OK),"GNU time required")
    telemetry=[]
    with log.open("xb") as f:
        p=subprocess.Popen(native_command([str(timer),"-f","%e %U %S %M","-o",str(metric),*args],address_space_mib),cwd=project,
                           env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
        begin=time.monotonic();next_sample=begin
        try:
            while p.poll() is None:
                now_s=time.monotonic()
                o.require(now_s-begin<DEADLINE and log.stat().st_size<=LIMIT,"Process deadline or log limit")
                if collect and mode=="render" and now_s>=next_sample:
                    devices=nvidia()
                    process_observation=pmon_observe(p.pid,args[0])
                    if devices or process_observation is not None:
                        telemetry.append({"elapsed_s":round(now_s-begin,3),"devices":devices,
                                          "pmon":process_observation})
                    next_sample=time.monotonic()+1
                time.sleep(.05)
        finally:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait(timeout=10)
    o.require(p.returncode==0 and log.stat().st_size<=LIMIT,"Godot process failed")
    text=log.read_text(encoding="utf-8",errors="replace")
    o.require(not any(x in text for x in ("SCRIPT ERROR","Parse Error:","ERROR:")),"Godot reported errors")
    values=metric.read_text().split()
    o.require(len(values)==4,"Invalid GNU time metrics")
    wall,user,system=map(float,values[:3]);rss=int(values[3])
    o.require(all(math.isfinite(x) and x>=0 for x in (wall,user,system)) and rss>=0,"Invalid process metrics")
    return text,{"wall_seconds":wall,"user_cpu_seconds":user,"system_cpu_seconds":system,"peak_rss_kib":rss,
                 "scope":"GNU time process-tree accounting, whole invocation, not instantaneous frame CPU",
                 **({"address_space_limit_mib":address_space_mib,"limit_scope":"per-process virtual address space inherited by descendants; not RSS or VRAM"} if address_space_mib is not None else {})},telemetry

def gpu_summary(mode,data,telemetry):
    adapter=data["adapter"].lower()
    software=any(s in adapter for s in ("llvmpipe","softpipe","software","swiftshader","lavapipe"))
    normalized=adapter.split("/",1)[0].strip()
    candidates=[[d for d in t["devices"] if d["name"].lower().strip()==normalized] for t in telemetry] if normalized else []
    matched=[d for sample in candidates for d in sample]
    pci={d.get("pci_bus_id") for d in matched}
    ambiguous=any(len(sample)>1 for sample in candidates) or len(pci-{None})>1
    unique=bool(matched) and not ambiguous and len(pci)==1 and None not in pci
    identity="UNIQUE_PCI_CANDIDATE" if unique else "AMBIGUOUS" if ambiguous else "NAME_ONLY" if matched else "NONE"
    if mode=="headless":kind="NOT_RUN"
    elif software:kind="SOFTWARE"
    elif mode=="software" or ambiguous:kind="INCONCLUSIVE"
    elif matched and "nvidia" in data["vendor"].lower():kind="NVIDIA_OBSERVED"
    else:kind="INCONCLUSIVE"
    def peak(key):
        return max((x[key] for x in matched if x.get(key) is not None),default=None)
    return {"classification":kind,"samples":len(telemetry),"matched_device_samples":len(matched),
            "identity_method":identity,"candidate_pci_bus_id":next(iter(pci)) if unique else None,
            "peak_device_vram_mib":peak("vram_used_mib"),"peak_device_utilization_pct":peak("utilization_pct"),
            "peak_device_temperature_c":peak("temperature_c"),"peak_device_power_w":peak("power_w"),
            "peak_device_graphics_clock_mhz":peak("graphics_clock_mhz"),"peak_device_memory_clock_mhz":peak("memory_clock_mhz"),
            "scope":"Adapter name and candidate PCI identity; whole-device activity, not process attribution"}

def compare(a,b):
    keys=("fixture_sha256","godot_sha256","asset_sha256","mode","profile","samples","hardware")
    o.require(a["state"]==b["state"]=="PASS" and all(a[k]==b[k] for k in keys),"Non-comparable benchmark configurations")
    o.require(a.get("cpu",{}).get("address_space_limit_mib")==b.get("cpu",{}).get("address_space_limit_mib"),
              "Non-comparable address space limit")
    o.require(("process_gpu" in a)==("process_gpu" in b),"Non-comparable telemetry policy")
    o.require(a["mode"]!="headless","Headless loop not a rendered FPS regression")
    old=a["metrics"]["p95_ms"];new=b["metrics"]["p95_ms"]
    o.require(old>0 and new>0,"Invalid frame metric")
    return {"status":"OBSERVED","p95_change_percent":(new/old-1)*100,
            "baseline_p95_ms":old,"candidate_p95_ms":new,
            "scope":"Single same-configuration observed pair; no statistical regression verdict"}

class Bench:
    def __init__(self,root):
        self.store=Registry(root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS benchmarks (id TEXT PRIMARY KEY,state TEXT NOT NULL,snapshot TEXT NOT NULL)")
    def save(self,row,new=False):
        with self.store.connect() as db:
            if new:db.execute("INSERT INTO benchmarks VALUES (?,?,?)",(row["id"],row["state"],encode(row)))
            else:db.execute("UPDATE benchmarks SET state=?,snapshot=? WHERE id=?",(row["state"],encode(row),row["id"]))
    def get(self,sid):
        with self.store.connect() as db:
            r=db.execute("SELECT state,snapshot FROM benchmarks WHERE id=?",(ident(sid),)).fetchone()
            o.require(r is not None,"Unknown benchmark")
            v=json.loads(r["snapshot"])
            o.require(v["id"]==sid and v["state"]==r["state"],"Benchmark identity mismatch")
            return v
    def recover(self,sid):
        with self.store.lock(sid):
            row=self.get(sid);o.require(row["state"]=="RUNNING","Only interrupted running benchmark may be recovered")
            row.update(state="INTERRUPTED",reason="No replay; inspect local workspace")
            self.save(row);return row
    def run(self,godot,expected,mode,profile,count,asset=None,factory=None,asset_budget=8000,address_space_mib=None):
        o.require(sys.platform=="linux" and mode in MODES and profile in PROFILES and count in SAMPLES,"Unsupported benchmark configuration")
        o.require((asset is None)==(factory is None),"Asset requires exact Factory checkout")
        o.require(type(asset_budget) is int and 1<=asset_budget<=geometry.MAX_BUDGET and
                  (asset is not None or asset_budget==8000),"Invalid explicit asset budget")
        native_command([],address_space_mib)
        source=FIXTURE.parent.parent
        o.require(not self.store.root.is_relative_to(source) and not source.is_relative_to(self.store.root),"Separate registry required")
        binary=g.executable(godot,expected,(self.store.root,source))
        sid=uuid.uuid4().hex
        row={"schema":1,"id":sid,"state":"RUNNING","created":now(),"godot_sha256":expected,
             "fixture_sha256":o.digest(FIXTURE),"asset_sha256":None,"mode":mode,"profile":profile,"samples":count,
             "gameplay_validation":"NOT_RUN","promotion":"BLOCKED","evidence":[]}
        # Serialize cooperating benchmark processes within this registry to reduce interference.
        with self.store.lock("e"*32),self.store.lock(sid):
            self.save(row,True)
            work=self.store.root/("benchmark-"+sid)
            try:
                work.mkdir(mode=0o700);project=work/"project";project.mkdir()
                (project/"project.godot").write_text(PROJECT)
                shutil.copyfile(FIXTURE,project/"benchmark.gd")
                if asset is not None:
                    checked=geometry.Geometry(self.store.root).run(factory,g.FACTORY_SHA,asset,budget=asset_budget)
                    o.require(checked["state"]=="PASS","Asset geometry rejected")
                    frozen=self.store.root/("geometry-"+checked["id"])/"input-0.glb"
                    shutil.copyfile(frozen,project/"asset.glb")
                    row["asset_sha256"]=o.digest(project/"asset.glb")
                    o.require(row["asset_sha256"]==checked["result"]["sha256"],"Asset copy changed")
                    row["geometry_id"]=checked["id"];row["asset_budget"]=asset_budget
                version,_,_=run_process([str(binary),"--version"],project,work,"version","headless",address_space_mib=address_space_mib)
                row["godot_version"]=label(version.strip())
                o.require(row["godot_version"].startswith("4.7.2."),"Reviewed Godot 4.7.2 required")
                if asset is not None:
                    run_process([str(binary),"--headless","--path",str(project),"--editor","--import"],project,work,"import","headless",address_space_mib=address_space_mib)
                cmd=[str(binary),"--path",str(project),"--rendering-method","gl_compatibility","--audio-driver","Dummy","--disable-vsync"]
                cmd.extend(display_arguments(mode))
                cmd.extend(["--script","res://benchmark.gd","--",mode,profile,str(count)])
                output,cpu,telemetry=run_process(cmd,project,work,"benchmark",mode,True,address_space_mib)
                markers=[x[len("APEX_BENCHMARK "):] for x in output.splitlines() if x.startswith("APEX_BENCHMARK ")]
                o.require(len(markers)==1,"Missing/duplicate benchmark marker")
                data=json.loads(markers[0],object_pairs_hook=o.unique_object)
                metrics=accept(data,mode,profile,count,asset is not None)
                gpu=gpu_summary(mode,data,telemetry)
                process_gpu=process_gpu_summary(mode,telemetry,gpu)
                if mode=="software":o.require(gpu["classification"]=="SOFTWARE","Software renderer not confirmed")
                o.require(o.digest(binary)==expected and o.digest(FIXTURE)==row["fixture_sha256"] and
                          o.digest(project/"benchmark.gd")==row["fixture_sha256"],"Runtime or fixture changed")
                if asset is not None:o.require(o.digest(project/"asset.glb")==row["asset_sha256"],"Asset changed")
                # No hostname, device serial, usernames or environment dump.
                hardware={"cpu":platform.processor()[:160],"architecture":platform.machine(),
                          "logical_cpus":os.cpu_count(),"adapter":data["adapter"],"vendor":data["vendor"],
                          "renderer":data["renderer"],"display":data["display"],"viewport":data["viewport"],
                          "gpu_drivers":sorted({x["driver"] for t in telemetry for x in t["devices"]})}
                g.dump(work/"samples.json",data);g.dump(work/"telemetry.json",telemetry)
                names=["version.log","version.metrics","benchmark.log","benchmark.metrics","samples.json","telemetry.json",
                       "project/project.godot","project/benchmark.gd"]
                if asset is not None:names.extend(["import.log","import.metrics","project/asset.glb"])
                row.update(state="PASS",metrics=metrics,cpu=cpu,gpu=gpu,hardware=hardware,draw_calls_peak=data["draw_calls_peak"],
                           **({"process_gpu":process_gpu} if mode=="render" else {}),
                           evidence=[g.file_evidence(work,n,g.MAX_ASSET) for n in names],
                           scope="24 isolated graphical instances; not full game or race")
            except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError) as exc:
                row.update(state="BLOCKED",reason=type(exc).__name__+": "+str(exc)[:100])
            self.save(row);return row
    def verify(self,sid):
        row=self.get(sid);o.require(row["state"]=="PASS","Completed benchmark required")
        work=self.store.root/("benchmark-"+sid)
        for e in row["evidence"]:o.require(g.file_evidence(work,e["path"],g.MAX_ASSET)==e,"Benchmark evidence changed")
        data=g.read(work/"samples.json",LIMIT)
        o.require(accept(data,row["mode"],row["profile"],row["samples"],row["asset_sha256"] is not None)==row["metrics"],"Metrics changed")
        if "identity_method" in row["gpu"]:
            telemetry=g.read(work/"telemetry.json",LIMIT)
            o.require(gpu_summary(row["mode"],data,telemetry)==row["gpu"],"GPU observation changed")
            if "process_gpu" in row:
                o.require(process_gpu_summary(row["mode"],telemetry,row["gpu"])==row["process_gpu"],"Process GPU observation changed")
            o.require(all(row["hardware"][k]==data[k] for k in ("adapter","vendor","renderer","display","viewport"))
                      and row["draw_calls_peak"]==data["draw_calls_peak"],"Benchmark renderer identity changed")
            o.require(o.digest(work/"project/benchmark.gd")==row["fixture_sha256"],"Fixture binding changed")
            if row["asset_sha256"] is not None:
                o.require(o.digest(work/"project/asset.glb")==row["asset_sha256"],"Asset binding changed")
                geometry_row=geometry.Geometry(self.store.root).get(row["geometry_id"])
                o.require(geometry_row["state"]=="PASS" and geometry_row["result"]["sha256"]==row["asset_sha256"]
                          and geometry_row["budget"]==row.get("asset_budget",8000),"Geometry binding changed")
        return row

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",required=True,type=Path)
    s=p.add_subparsers(dest="mode",required=True)
    q=s.add_parser("run");q.add_argument("--godot",required=True,type=Path);q.add_argument("--godot-sha",required=True)
    q.add_argument("--mode",dest="render_mode",choices=sorted(MODES),required=True);q.add_argument("--profile",choices=sorted(PROFILES),default="eco")
    q.add_argument("--samples",type=int,choices=sorted(SAMPLES),default=600);q.add_argument("--asset",type=Path);q.add_argument("--factory",type=Path)
    q.add_argument("--trusted-runtime",required=True,action="store_true")
    for n in ("show","recover","verify"):s.add_parser(n).add_argument("id")
    q=s.add_parser("compare");q.add_argument("baseline");q.add_argument("candidate")
    a=p.parse_args()
    try:
        b=Bench(a.registry)
        if a.mode=="run":out=b.run(a.godot,a.godot_sha,a.render_mode,a.profile,a.samples,a.asset,a.factory)
        elif a.mode=="compare":out=compare(b.verify(a.baseline),b.verify(a.candidate))
        else:out=getattr(b,"get" if a.mode=="show" else a.mode)(a.id)
        print(json.dumps(out,indent=2,ensure_ascii=True))
        return 1 if a.mode=="run" and out["state"]!="PASS" else 0
    except (ValueError,OSError,TypeError,KeyError,sqlite3.Error,subprocess.SubprocessError):
        print("APEX_BENCHMARK_BLOCKED: invalid input, state or evidence",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())

"""3.2.0–3.2.5 bounded hardware measurements, not automatic promotion or hardware certification."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import shutil
import tempfile
import statistics
import struct
import subprocess
import sys
import time
import uuid
import zlib
from . import benchmark as godot, graphics as gr, resource_control as rc, local_ai, ai_validation as av
from . import ai_gateway, gateway as g, orchestrator as o
from .registry import Registry, encode, ident, now

STAGES={"baseline":"3.2.0","cpu":"3.2.1","gpu":"3.2.2","blender":"3.2.3","godot":"3.2.4","ai":"3.2.5"}
FIXTURE=Path(__file__).resolve().with_name("blender_benchmark_fixture.py")
LOCK="3c62599d352c44189885463d447737f0"
ITERATIONS=100000
ROUNDS=3
JOBS=4
# A standard known-answer vector for PBKDF2-HMAC-SHA256 (one iteration).
KAT="120fb6cffcf8b32c43e7225256c4f837a86548c92ccc35480805987cb70be17b"

def cpu_quota(root=Path("/sys/fs/cgroup"),membership=Path("/proc/self/cgroup")):
    """Effective visible cgroup v2 CPU quota, separate from affinity."""
    try:
        line=next(x for x in membership.read_text().splitlines() if x.startswith("0::"))
        group=root/line[3:].lstrip("/")
        if not group.is_dir() or not group.resolve().is_relative_to(root.resolve()):return {"status":"INCONCLUSIVE","cores":None}
        bounds=[];observed=False
        for p in (group,*group.parents):
            if not p.is_relative_to(root):break
            f=p/"cpu.max"
            if not f.is_file():continue
            quota,period=f.read_text().split()
            period=int(period);o.require(period>0,"Invalid CPU period")
            observed=True
            if quota!="max":
                n=int(quota);o.require(n>0,"Invalid CPU quota");bounds.append(n/period)
        return {"status":"LIMITED" if bounds else "UNLIMITED_VISIBLE" if observed else "INCONCLUSIVE",
                "cores":min(bounds) if bounds else None}
    except (OSError,ValueError,StopIteration):return {"status":"INCONCLUSIVE","cores":None}

def cpu_topology():
    try:affinity=sorted(os.sched_getaffinity(0))
    except (OSError,AttributeError):affinity=[]
    cores=set();packages=set();freq=[];cache={};topology_count=0
    for i in affinity[:4096]:
        p=Path("/sys/devices/system/cpu")/("cpu"+str(i))
        try:
            package=int((p/"topology/physical_package_id").read_text())
            core=int((p/"topology/core_id").read_text())
            if package>=0 and core>=0:cores.add((package,core));packages.add(package);topology_count+=1
        except (OSError,ValueError):pass
        try:
            n=int((p/"cpufreq/scaling_cur_freq").read_text())
            if n>0:freq.append(n)
        except (OSError,ValueError):pass
        if i==affinity[0]:
            for entry in sorted((p/"cache").glob("index*")):
                try:
                    level=int((entry/"level").read_text());kind=(entry/"type").read_text().strip()
                    size=(entry/"size").read_text().strip()
                    if level in (1,2,3,4) and kind in ("Data","Instruction","Unified") and len(size)<=16:
                        cache[str(level)+"_"+kind]=size
                except (OSError,ValueError):pass
    flags=set()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.split(":",1)[0].strip() in ("flags","Features") and ":" in line:
                flags=set(line.split(":",1)[1].split());break
    except OSError:pass
    quota=cpu_quota()
    return {"affinity_threads":len(affinity) or None,"observed_physical_cores":len(cores) or None,
            "observed_packages":len(packages) or None,"topology_complete":bool(affinity) and topology_count==len(affinity),
            "visible_cpu_quota":quota,"effective_cpu_upper_bound":min(len(affinity),quota["cores"])
            if affinity and quota["cores"] is not None else len(affinity) if affinity else None,
            "frequency_khz_min":min(freq,default=None),"frequency_khz_max":max(freq,default=None),
            "cache_first_cpu":cache,"instruction_flags_observed":sorted(flags & {"sse","sse2","sse4_1","sse4_2","avx","avx2","avx512f","fma","asimd","neon"})}

def drm_devices():
    rows=[]
    for p in sorted(Path("/sys/class/drm").glob("card*"))[:64]:
        if not p.name[4:].isdigit():continue
        try:
            vendor=(p/"device/vendor").read_text().strip();device=(p/"device/device").read_text().strip()
            if len(vendor)!=6 or len(device)!=6:continue
            rows.append({"vendor_id":vendor,"device_id":device,"pci_address":p.joinpath("device").resolve().name if godot.PCI.fullmatch(p.joinpath("device").resolve().name) else None,
                         "vendor": {"0x10de":"NVIDIA","0x1002":"AMD","0x8086":"Intel"}.get(vendor,"OTHER")})
        except OSError:pass
    return rows

def cpu_thermal():
    rows=[]
    # Restrict to recognizable CPU sensor providers; no hostname or arbitrary labels.
    for device in sorted(Path("/sys/class/hwmon").glob("hwmon*"))[:64]:
        try:name=(device/"name").read_text().strip()
        except OSError:continue
        if name not in ("coretemp","k10temp","zenpower","cpu_thermal","x86_pkg_temp"):continue
        for sensor in sorted(device.glob("temp*_input"))[:64]:
            try:
                value=int(sensor.read_text())
                if -50000<=value<=150000:rows.append({"provider":name,"celsius":value/1000})
            except (OSError,ValueError):pass
    return {"status":"OBSERVED" if rows else "NOT_RUN","sensors":rows[:64],
            "scope":"recognized CPU temperature sensors; no throttle attribution"}

def storage_probe(root,blocks=8):
    """Opt-in bounded registry-volume I/O; no raw-device access or cache eviction."""
    o.require(type(blocks) is int and 1<=blocks<=8,"Invalid storage workload")
    total=blocks*1024**2
    o.require(shutil.disk_usage(root).free>=64*1024**2,"Storage headroom unavailable")
    block=bytes(range(256))*4096;expected=hashlib.sha256()
    start=time.perf_counter()
    with tempfile.TemporaryFile(dir=root,mode="w+b") as stream:
        for _ in range(blocks):
            stream.write(block);expected.update(block)
        stream.flush();os.fsync(stream.fileno())
        write_seconds=time.perf_counter()-start
        stream.seek(0);digest=hashlib.sha256();read_bytes=0;start=time.perf_counter()
        while True:
            raw=stream.read(1024**2)
            if not raw:break
            read_bytes+=len(raw);digest.update(raw)
        read_seconds=time.perf_counter()-start
    if read_bytes!=total or digest.digest()!=expected.digest():raise EvidenceFailure("Storage roundtrip mismatch")
    o.require(write_seconds>0 and read_seconds>0,"Invalid storage timing")
    return {"status":"PASS","bytes":total,"write_fsync_seconds":write_seconds,"read_seconds":read_seconds,
            "write_fsync_mib_per_second":blocks/write_seconds,"read_mib_per_second":blocks/read_seconds,
            "sha256":digest.hexdigest(),"scope":"small temporary registry-volume file; read can be OS cached; not raw-disk speed"}

def baseline():
    snap=rc.probe()
    devices=godot.nvidia()
    cpu_model=None
    try:
        with Path("/proc/cpuinfo").open(encoding="utf-8",errors="replace") as f:
            for line in f:
                if line.startswith("model name") and ":" in line:
                    cpu_model=godot.label(line.split(":",1)[1].strip()[:160]);break
    except (OSError,ValueError):pass
    identity={"architecture":platform.machine(),"kernel":platform.release(),"python":platform.python_version(),
              "cpu_model":cpu_model,"logical_cpus":os.cpu_count(),"affinity_threads":snap["cpu"].get("affinity_threads"),
              "ram_total_bytes":snap["ram"].get("total_bytes"),
              "nvidia":[{"name":d["name"],"driver":d["driver"],"vram_total_mib":d["vram_total_mib"]} for d in devices]}
    return {"status":"PASS" if snap["cpu"]["status"]==snap["ram"]["status"]=="OBSERVED" else "INCONCLUSIVE",
            "identity":identity,"identity_sha256":g.sha_json(identity),"snapshot":snap,
            "nvidia_telemetry":devices,"cpu_topology":cpu_topology(),"drm_devices":drm_devices(),"cpu_thermal":cpu_thermal(),
            "scope":"observed host or container; no hardware ownership assertion"}

def cpu_job(index):
    return hashlib.pbkdf2_hmac("sha256",b"APEX CPU v1",("apex-salt-%d"%index).encode(),ITERATIONS).hex()

CPU_WALL_LIMIT=120
CPU_EXTENDED_WALL_LIMIT=240

def cpu_workload(name,index):
    """Small deterministic synthetic kernels; not domain physics or game FPS."""
    if name=="pbkdf2":return cpu_job(index)
    if name=="geometry":
        # Fixed affine transforms over a deterministic vertex set; no external assets.
        digest=hashlib.sha256()
        for i in range(12000):
            x=(i%113-index)*0.125;y=(i%97)*0.25;z=(i%53)*0.5
            digest.update(struct.pack("<ddd",.75*x-.25*y+z,x+.5*y-.5*z,.25*x+y+.75*z))
        return digest.hexdigest()
    if name=="compression":
        raw=(struct.pack("<I",index)+bytes(range(256)))*4096
        compressed=zlib.compress(raw,6)
        if zlib.decompress(compressed)!=raw:raise EvidenceFailure("Compression roundtrip failed")
        return hashlib.sha256(raw).hexdigest()
    if name=="memory_copy":
        source=bytes(range(256))*4096
        target=bytearray(len(source))
        for _ in range(8):target[:]=source
        if target!=source:raise EvidenceFailure("Memory copy mismatch")
        return hashlib.sha256(target+struct.pack("<I",index)).hexdigest()
    raise ValueError("Unknown CPU workload")

def _cpu_measure(name,workers,jobs,rounds):
    expected=[cpu_workload(name,i) for i in range(jobs)]
    reference=g.sha_json(expected)
    samples=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Warm up actual worker pool, not part of timed samples.
        if list(pool.map(lambda i:cpu_workload(name,i),range(jobs)))!=expected:
            raise EvidenceFailure("CPU warmup output mismatch")
        for _ in range(rounds):
            begin=time.perf_counter();cpu_begin=time.process_time()
            result=list(pool.map(lambda i:cpu_workload(name,i),range(jobs)))
            elapsed=time.perf_counter()-begin;cpu_elapsed=time.process_time()-cpu_begin
            if not (math.isfinite(elapsed) and 0<elapsed<=120 and math.isfinite(cpu_elapsed) and cpu_elapsed>=0):
                raise EvidenceFailure("Invalid CPU measurement")
            if result!=expected:raise EvidenceFailure("Deterministic result changed")
            samples.append({"wall_seconds":elapsed,"process_cpu_seconds":cpu_elapsed,"jobs_per_second":jobs/elapsed})
    med=statistics.median(x["wall_seconds"] for x in samples)
    return reference,{"workers":workers,"samples":samples,"median_seconds":med,
            "median_jobs_per_second":jobs/med,"mad_seconds":statistics.median(abs(x["wall_seconds"]-med) for x in samples)}

def _cpu_run(available,extended):
    o.require(type(available) is int and available>=1 and type(extended) is bool,"CPU availability unknown")
    if hashlib.pbkdf2_hmac("sha256",b"password",b"salt",1).hex()!=KAT:
        raise EvidenceFailure("Known-answer test failed")
    workers=[n for n in ((1,2,4,8) if extended else (1,2)) if n<=available]
    jobs=16 if extended else JOBS
    rounds=5 if extended else ROUNDS
    names=("pbkdf2","geometry","compression","memory_copy") if extended else ("pbkdf2",)
    workloads={}
    for name in names:
        rows=[];reference=None
        for n in workers:
            digest,row=_cpu_measure(name,n,jobs,rounds)
            if reference is not None and digest!=reference:raise EvidenceFailure("CPU result changed")
            reference=digest;rows.append(row)
        for row in rows:
            row["speedup"]=rows[0]["median_seconds"]/row["median_seconds"]
            row["parallel_efficiency"]=row["speedup"]/row["workers"]
        workloads[name]={"result_sha256":reference,"measurements":rows}
    legacy=workloads["pbkdf2"]
    return {"status":"PASS","workload":"PBKDF2-HMAC-SHA256","iterations_per_job":ITERATIONS,"jobs_per_sample":jobs,
            "rounds":rounds,"result_sha256":legacy["result_sha256"],"measurements":legacy["measurements"],
            "two_worker_speedup":legacy["measurements"][1]["speedup"] if len(workers)>=2 else None,
            "extended_workloads":workloads if extended else None,"warmup":True,
            "scope":"synthetic CPU workloads, not domain simulation, memory bandwidth or universal CPU score"}

def cpu_run(available,extended=False):
    """Isolate the fixed worker in a killable subprocess with a real wall deadline."""
    o.require(type(available) is int and available>=1 and type(extended) is bool,"CPU availability unknown")
    deadline=CPU_EXTENDED_WALL_LIMIT if extended else CPU_WALL_LIMIT
    # Fixed code only; input is validated numeric/boolean data, no user command.
    script=("import json,resource,sys; "
            "resource.setrlimit(resource.RLIMIT_CORE,(0,0)); "
            "resource.setrlimit(resource.RLIMIT_AS,(536870912,536870912)); "
            "from hub.hardware_benchmark import _cpu_run; "
            "print(json.dumps(_cpu_run(int(sys.argv[1]),sys.argv[2]=='1'),allow_nan=False))")
    try:
        p=subprocess.run([sys.executable,"-B","-c",script,str(min(available,8)),"1" if extended else "0"],
            cwd=FIXTURE.parent.parent,env={"PATH":os.defpath,"LANG":"C.UTF-8","MALLOC_ARENA_MAX":"2"},
            stdin=subprocess.DEVNULL,capture_output=True,timeout=deadline,check=False)
    except subprocess.TimeoutExpired as exc:
        raise EvidenceFailure("CPU wall deadline exceeded") from exc
    if p.returncode!=0:raise EvidenceFailure("CPU worker failed")
    o.require(0<len(p.stdout)<=262144,"Invalid CPU worker output")
    data=json.loads(p.stdout,object_pairs_hook=o.unique_object)
    o.require(data["status"]=="PASS" and data["measurements"],"Invalid CPU worker receipt")
    data["limits"]={"wall_seconds":deadline,"address_space_bytes":536870912,
                    "scope":"CPU subprocess only; no machine-wide or GPU isolation"}
    return data

class EvidenceFailure(ValueError):
    """An executed acceptance check failed."""

class RecordedFailure(ValueError):
    def __init__(self, receipt):
        super().__init__("Hardware attempt recorded: "+receipt["id"])
        self.receipt=receipt

def validate_png(png):
    """Strict bounded validation of the fixture's non-interlaced RGB8 PNG."""
    try:
        o.require(png.is_file() and png.resolve()==png and 33<png.stat().st_size<=gr.MAX_ASSET,"Missing PNG")
        raw=png.read_bytes()
        o.require(len(raw)<=gr.MAX_ASSET and raw[:8]==b"\x89PNG\r\n\x1a\n","Invalid PNG signature")
        at=8; header=False; ended=False; idat=[]; closed_idat=False
        while at<len(raw):
            o.require(at+12<=len(raw),"Truncated PNG chunk")
            size=struct.unpack_from(">I",raw,at)[0]; kind=raw[at+4:at+8]; end=at+12+size
            o.require(end<=len(raw) and all(65<=x<=90 or 97<=x<=122 for x in kind),"Invalid PNG chunk")
            payload=raw[at+8:end-4]
            o.require(zlib.crc32(kind+payload)==struct.unpack_from(">I",raw,end-4)[0],"Invalid PNG CRC")
            if not header:
                o.require(kind==b"IHDR" and size==13 and struct.unpack(">IIBBBBB",payload)==(128,128,8,2,0,0,0),"Unexpected PNG format")
                header=True
            elif kind==b"IDAT":
                o.require(not closed_idat,"Nonconsecutive PNG IDAT");idat.append(payload)
            elif kind==b"IEND":
                o.require(size==0 and idat and end==len(raw),"Invalid PNG end");ended=True;break
            else:
                o.require(kind!=b"IHDR" and (kind[0]&32 or kind==b"PLTE"),"Unknown critical PNG chunk")
                if idat:closed_idat=True
            at=end
        o.require(ended,"Missing PNG end")
        stride=128*3+1; expected=128*stride
        decoder=zlib.decompressobj()
        pixels=decoder.decompress(b"".join(idat),expected+1)
        o.require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail and len(pixels)==expected,"Invalid PNG pixel stream")
        o.require(all(pixels[i]<=4 for i in range(0,expected,stride)),"Invalid PNG scanline filter")
    except (OSError,ValueError,zlib.error,struct.error) as exc:
        raise EvidenceFailure("PNG validation failed") from exc

def blender_accept(data,png):
    o.require(isinstance(data,dict) and set(data)=={"schema","version","engine","device","mesh_objects","triangles",
        "resolution","samples","threads","setup_seconds","render_seconds"} and type(data["schema"]) is int and data["schema"]==1,
        "Invalid Blender marker")
    o.require(isinstance(data["version"],list) and len(data["version"])==3 and data["version"][:2]==[5,3]
        and all(type(x) is int and x>=0 for x in data["version"]) and data["engine"]=="CYCLES" and data["device"]=="CPU"
        and data["mesh_objects"]==17 and type(data["triangles"]) is int and data["triangles"]==15362
        and data["resolution"]==[128,128] and data["samples"]==8 and data["threads"]==2,"Unexpected Blender configuration")
    o.require(all(type(data[k]) in (int,float) and math.isfinite(data[k]) and 0<data[k]<=120
                  for k in ("setup_seconds","render_seconds")),"Invalid Blender timings")
    validate_png(png)
    return data

def blender_run(root,work,binary,expected,address_space_mib=None):
    runtime=gr.executable(binary,expected,(root,FIXTURE.parent.parent))
    script_hash=o.digest(FIXTURE)
    version,_,_=godot.run_process([str(runtime),"--version"],work,work,"version","headless",address_space_mib=address_space_mib)
    first=version.splitlines()[0]
    o.require(first.startswith("Blender 5.3."),"Reviewed Blender 5.3 required")
    output,process,_=godot.run_process([str(runtime),"--background","--factory-startup","--disable-autoexec",
        "--python-exit-code","2","--python",str(FIXTURE),"--",str(work/"render.png")],work,work,"blender","headless",address_space_mib=address_space_mib)
    markers=[x[len("APEX_BLENDER_BENCHMARK "):] for x in output.splitlines() if x.startswith("APEX_BLENDER_BENCHMARK ")]
    o.require(len(markers)==1,"Missing or duplicate Blender marker")
    try:
        data=blender_accept(json.loads(markers[0],object_pairs_hook=o.unique_object),work/"render.png")
    except (ValueError,TypeError,KeyError) as exc:
        raise EvidenceFailure("Blender acceptance failed") from exc
    o.require(o.digest(runtime)==expected and o.digest(FIXTURE)==script_hash,"Runtime or fixture changed")
    return {"status":"PASS","runtime_sha256":expected,"fixture_sha256":script_hash,"runtime_version":godot.label(first),
            "metrics":data,"process":process,"evidence":[gr.file_evidence(work,n,gr.MAX_ASSET) for n in
                 ("version.log","version.metrics","blender.log","blender.metrics","render.png")],
            "scope":"fixed CPU Cycles render; not GPU, complex asset or game performance"}

def godot_result(row,physical=False):
    o.require(row["state"]=="PASS","Verified Godot benchmark required")
    if physical:
        o.require(row["mode"]=="render","Physical path requires render mode")
        gpu=row["gpu"];adapter=row["hardware"]["adapter"]
        observed=(gpu["classification"]=="NVIDIA_OBSERVED" and gpu["matched_device_samples"]>0
                  and gpu.get("identity_method")=="UNIQUE_PCI_CANDIDATE"
                  and gpu["peak_device_utilization_pct"] is not None and gpu["peak_device_utilization_pct"]>0)
        # Legacy reports retain their original projection. Whole-device activity alone is insufficient.
        attribution=row.get("process_gpu")
        attributed=(observed and attribution is not None and attribution["status"]=="PASS"
                    and attribution["positive_sm_samples"]>0
                    and attribution["pci_bus_id"]==gpu.get("candidate_pci_bus_id"))
        return {"status":"PASS" if attributed else "INCONCLUSIVE","observation_status":"PASS" if observed else "INCONCLUSIVE",
                "process_gpu_attribution":("PASS" if attributed else "INCONCLUSIVE") if attribution is not None else "NOT_RUN",
                **({"process_gpu":attribution} if attribution is not None else {}),
                "benchmark_id":row["id"],"benchmark_sha256":g.sha_json(row),
                "gpu":gpu,"adapter":adapter,"reference_gtx1650":observed and "gtx 1650" in adapter.lower(),
                "metrics":row["metrics"],"process":row["cpu"],
                "runtime_sha256":row.get("godot_sha256"),"fixture_sha256":row.get("fixture_sha256"),
                "asset_sha256":row.get("asset_sha256"),"geometry_id":row.get("geometry_id"),
                "scope":("rendered workload, whole-device and PID-bound pmon observation; not exclusive GPU time or independent hardware attestation"
                         if attribution is not None else "rendered workload and matched whole-device NVIDIA telemetry; not proof of user's physical machine or per-process GPU time")}
    return {"status":"PASS","benchmark_id":row["id"],"benchmark_sha256":g.sha_json(row),"mode":row["mode"],
            "metrics":row["metrics"],"process":row["cpu"],"gpu":row["gpu"],"hardware":row["hardware"],
            "runtime_sha256":row["godot_sha256"],"fixture_sha256":row["fixture_sha256"],
            "scope":"isolated Godot scene, not full APEX race",
            **({"asset_sha256":row["asset_sha256"],"geometry_id":row.get("geometry_id")} if row.get("asset_sha256") else {})}

def ai_result(root,sid):
    # Reuse existing approved case and integrity validator; never invoke a model by reading a result.
    report=av.review(root,"advisory",sid)
    o.require(report["provider"]=="local_ai" and report["integrity"]=="PASS","Recorded local AI required")
    q=ai_gateway.Advisory(root).get(sid);binding=q["plan"]["local_runtime"];metrics=q["local_run"]
    o.require(g.sha_json(q)==report["source_snapshot_sha256"],"AI source changed during read")
    admission=q["resource_admission"]
    o.require(admission["receipt_sha256"]==g.sha_json({k:x for k,x in admission.items() if k!="receipt_sha256"}) and
              admission==rc.admit(binding,admission["snapshot"],admission["usage_before_claim"]) and admission["status"]=="PASS",
              "Invalid resource receipt")
    o.require(metrics["hub_paid_model_calls"]==0 and type(metrics["elapsed_seconds"]) in (int,float)
              and math.isfinite(metrics["elapsed_seconds"]) and metrics["elapsed_seconds"]>=0
              and type(metrics["output_bytes"]) is int and 0<metrics["output_bytes"]<=local_ai.MAX_LOG,"Invalid inference metrics")
    return {"status":"PASS","case_id":sid,"case_sha256":g.sha_json(q),"context_sha256":g.sha_json(q["plan"]["context"]),
            "binding":binding,"resource_receipt_sha256":admission["receipt_sha256"],"elapsed_seconds":metrics["elapsed_seconds"],
            "output_bytes":metrics["output_bytes"],"output_sha256":metrics["output_sha256"],
            "runtime_timing":metrics.get("runtime_timing"),"model_identity_verified":False,"gpu_usage_verified":False,
            **{k:metrics[k] for k in ("prompt_timing","offload_observation","process_observation","structured_policy") if k in metrics},
            "hub_paid_model_calls":0,"scope":"trusted runtime response completion; not independent proof of real model inference or generated tokens"}

def source_identity():
    root=FIXTURE.parent.parent
    revision=None;clean=None
    try:
        def git(*args):
            return subprocess.check_output(["/usr/bin/git","-C",str(root),*args],
                stderr=subprocess.DEVNULL,timeout=5,env={"PATH":os.defpath,"LANG":"C"}).decode("utf-8",errors="replace").strip()
        candidate=git("rev-parse","HEAD")
        if len(candidate)==40 and all(x in "0123456789abcdef" for x in candidate):
            revision=candidate
            clean=not bool(git("status","--porcelain","--untracked-files=normal"))
    except (OSError,ValueError,subprocess.SubprocessError):pass
    return {"git_revision":revision,"checkout_clean":clean,
            "suite_sha256":o.digest(Path(__file__).resolve()),"fixture_sha256":o.digest(FIXTURE),
            "components_sha256":{name:o.digest(FIXTURE.parent/name) for name in
                ("benchmark.py","benchmark_scene.gd","local_ai.py","resource_control.py","geometry.py","graphics.py")}}

class Suite:
    def __init__(self,root):
        self.store=Registry(root)
        with self.store.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS hardware_reports (id TEXT PRIMARY KEY,snapshot TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS hardware_attempts (id TEXT PRIMARY KEY,stage TEXT NOT NULL,created TEXT NOT NULL,state TEXT NOT NULL,source TEXT NOT NULL)")
    def record(self,stage,result,sid=None,source=None):
        o.require(stage in STAGES and result["status"] in ("PASS","FAIL","INCONCLUSIVE","BLOCKED","NOT_RUN"),"Invalid stage result")
        row={"schema":2,"id":sid or uuid.uuid4().hex,"version":STAGES[stage],"stage":stage,"at":now(),
             "source":source if source is not None else source_identity(),
             "result":result,"promotion_authorized":False,"physical_user_hardware_certified":False}
        row["report_sha256"]=g.sha_json(row)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO hardware_reports VALUES (?,?)",(ident(row["id"]),encode(row)))
            db.execute("UPDATE hardware_attempts SET state=? WHERE id=? AND state='RUNNING'",(result["status"],row["id"]))
        return row
    def run(self,stage,**kw):
        o.require(stage in STAGES,"Unknown stage")
        sid=uuid.uuid4().hex
        with self.store.lock(sid):
            source=source_identity()
            with self.store.connect() as db:
                db.execute("INSERT INTO hardware_attempts VALUES (?,?,?,?,?)",(sid,stage,now(),"RUNNING",encode(source)))
            try:
                result=self._run(stage,sid,**kw)
                current=source_identity()
                if any(source[k]!=current[k] for k in ("git_revision","suite_sha256","fixture_sha256","components_sha256")):
                    raise EvidenceFailure("Benchmark source changed during attempt")
            except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,subprocess.SubprocessError) as exc:
                result={"status":"FAIL" if isinstance(exc,EvidenceFailure) else "BLOCKED",
                        "reason_code":type(exc).__name__,"scope":"failed or blocked attempt; no successful measurement"}
                raise RecordedFailure(self.record(stage,result,sid,source)) from exc
            return self.record(stage,result,sid,source)

    def attempts(self):
        with self.store.connect() as db:
            return [dict(r) for r in db.execute("SELECT id,stage,created,state FROM hardware_attempts ORDER BY created DESC,id LIMIT 50")]

    def recover(self,sid):
        # No automatic replay; a dead parent does not prove all descendants are gone.
        with self.store.lock(ident(sid)):
            with self.store.connect() as db:
                attempt=db.execute("SELECT stage,state,source FROM hardware_attempts WHERE id=?",(sid,)).fetchone()
            o.require(attempt is not None and attempt["state"]=="RUNNING","Only interrupted RUNNING attempt may be recovered")
            return self.record(attempt["stage"],{"status":"BLOCKED","reason_code":"INTERRUPTED",
                "scope":"Inspect remaining processes and artifacts; no replay"},sid,json.loads(attempt["source"]))

    def _run(self,stage,sid,**kw):
        # Same registry resource lock as local AI; Godot also retains its own benchmark lock.
        with self.store.lock(LOCK):
            if stage=="ai":
                # Underlying local-run owns resource lock and exact approval/one-shot accounting.
                case=kw["case_id"]
                if kw.get("runtime") is not None:
                    q=ai_gateway.Advisory(self.store.root).run_local(case,kw["plan_sha256"],kw["runtime"],kw["model"])
                    o.require(q["state"]=="RECORDED","Local inference did not finish")
                result=ai_result(self.store.root,case)
            else:
                with self.store.lock(rc.LOCK_ID):
                    if stage=="baseline":
                        result=baseline()
                        if kw.get("storage",False):result["storage"]=storage_probe(self.store.root)
                    elif stage=="cpu":
                        base=baseline();result=cpu_run(base["identity"]["affinity_threads"],kw.get("extended",False))
                        result["baseline"]=base
                    elif stage=="blender":
                        base=baseline();o.require(base["snapshot"]["ram"].get("effective_available_bytes",0)>=2*1024**3
                            and (base["identity"]["affinity_threads"] or 0)>=2,"Blender headroom unavailable")
                        work=self.store.root/("hardware-"+sid);work.mkdir(mode=0o700)
                        result=blender_run(self.store.root,work,kw["runtime"],kw["runtime_sha256"],kw.get("address_space_mib"))
                        result["baseline"]=base
                    else:
                        base=baseline();o.require(base["snapshot"]["ram"].get("effective_available_bytes",0)>=1024**3,
                            "Godot headroom unavailable")
                        b=godot.Bench(self.store.root)
                        if kw.get("benchmark_id"):
                            o.require(not kw.get("asset") and not kw.get("factory") and kw.get("address_space_mib") is None,
                                      "Cannot replace imported benchmark configuration")
                            q=b.verify(kw["benchmark_id"])
                        else:
                            mode="render" if stage=="gpu" else kw["mode"]
                            asset=kw.get("asset");factory=kw.get("factory")
                            o.require((asset is None)==(factory is None),"Asset requires reviewed Factory")
                            o.require(asset is None or kw.get("trusted_factory") is True,"Explicit trusted Factory required")
                            q=b.run(kw["runtime"],kw["runtime_sha256"],mode,kw["profile"],kw["samples"],
                                    asset=asset,factory=factory,asset_budget=kw.get("asset_budget",8000),
                                    address_space_mib=kw.get("address_space_mib"))
                            o.require(q["state"]=="PASS","Godot benchmark did not finish")
                            q=b.verify(q["id"])
                        result=godot_result(q,stage=="gpu")
                        # For imported evidence, present baseline is not the original benchmark host.
                        result["baseline_at_review"]=base
            return result
    def verify(self,sid):
        with self.store.connect() as db:
            x=db.execute("SELECT snapshot FROM hardware_reports WHERE id=?",(ident(sid),)).fetchone()
        o.require(x is not None,"Unknown hardware report")
        row=json.loads(x["snapshot"]);result=row["result"]
        o.require(row["id"]==sid and row["version"]==STAGES[row["stage"]] and
                  row["report_sha256"]==g.sha_json({k:x for k,x in row.items() if k!="report_sha256"}),"Hardware report digest mismatch")
        if result["status"] in ("FAIL","BLOCKED","NOT_RUN") and "reason_code" in result:
            return row
        if row["stage"]=="blender":
            work=self.store.root/("hardware-"+sid)
            for e in result["evidence"]:o.require(gr.file_evidence(work,e["path"],gr.MAX_ASSET)==e,"Blender evidence changed")
            if row["schema"]>=2:blender_accept(result["metrics"],work/"render.png")
        elif row["stage"] in ("godot","gpu"):
            b=godot.Bench(self.store.root).verify(result["benchmark_id"])
            o.require(g.sha_json(b)==result["benchmark_sha256"],"Godot evidence changed")
        elif row["stage"]=="ai":
            o.require(ai_result(self.store.root,result["case_id"])==result,"AI evidence changed")
        return row

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--registry",type=Path,required=True)
    s=p.add_subparsers(dest="stage",required=True)
    s.add_parser("baseline").add_argument("--storage",action="store_true")
    s.add_parser("cpu").add_argument("--extended",action="store_true")
    for name in ("gpu","godot","blender"):
        q=s.add_parser(name);q.add_argument("--runtime",type=Path);q.add_argument("--runtime-sha256")
        q.add_argument("--trusted-runtime",action="store_true")
        q.add_argument("--address-space-mib",type=int)
        if name!="blender":
            q.add_argument("--benchmark-id");q.add_argument("--profile",choices=sorted(godot.PROFILES),default="eco")
            q.add_argument("--asset",type=Path);q.add_argument("--factory",type=Path)
            q.add_argument("--asset-budget",type=int,default=8000)
            q.add_argument("--trusted-factory",action="store_true")
            q.add_argument("--samples",type=int,choices=sorted(godot.SAMPLES),default=120)
            q.add_argument("--mode",choices=["render"] if name=="gpu" else sorted(godot.MODES),
                           default="render" if name=="gpu" else "headless")
    q=s.add_parser("ai");q.add_argument("--case-id",required=True);q.add_argument("--runtime",type=Path)
    q.add_argument("--model",type=Path);q.add_argument("--plan-sha256");q.add_argument("--trusted-runtime",action="store_true")
    s.add_parser("verify").add_argument("id")
    s.add_parser("recover").add_argument("id")
    s.add_parser("attempts")
    a=p.parse_args()
    try:
        h=Suite(a.registry);kw=vars(a).copy()
        if a.stage=="attempts":
            print(json.dumps(h.attempts(),indent=2));return 0
        if a.stage=="verify":out=h.verify(a.id)
        elif a.stage=="recover":out=h.recover(a.id)
        else:
            kw.pop("registry");kw.pop("stage")
            if a.stage in ("gpu","godot","blender"):
                existing=kw.get("benchmark_id")
                o.require((existing and not a.runtime and not a.runtime_sha256) or
                    (not existing and a.runtime and a.runtime_sha256 and a.trusted_runtime),"Bind reviewed runtime or existing benchmark")
            if a.stage=="ai":
                parts=(a.runtime,a.model,a.plan_sha256)
                o.require(not any(parts) or (all(parts) and a.trusted_runtime),"Complete trusted local AI binding required")
            out=h.run(a.stage,**kw)
        print(json.dumps(out,indent=2,ensure_ascii=True));return 0 if out["result"]["status"]=="PASS" else 1
    except RecordedFailure as exc:
        print(json.dumps(exc.receipt,indent=2,ensure_ascii=True))
        print("APEX_HARDWARE_BENCHMARK_"+exc.receipt["result"]["status"],file=sys.stderr);return 2
    except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,sqlite3.Error,subprocess.SubprocessError):
        print("APEX_HARDWARE_BENCHMARK_BLOCKED",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())

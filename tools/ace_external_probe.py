"""ACE.06.2 external probes; no model request, no production authorization."""
import argparse
import asyncio
import errno
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"apex_public_capabilities", "apex_foundation_compatibility"}
ARGS = ["-S", "-B", "-m", "hub.features.mcp_public_policy", "--public-metadata-only"]

def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)

def clean_env(home):
    return {"PATH": os.defpath, "HOME": str(home), "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1", "CODEX_HOME": str(home/"codex")}

async def sdk():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.shared.exceptions import McpError
    require(importlib.metadata.version("mcp") == "1.29.1", "SDK revision mismatch")
    with tempfile.TemporaryDirectory(prefix="ace-sdk-") as d:
        params = StdioServerParameters(command=sys.executable,args=ARGS,
                                       cwd=ROOT,env=clean_env(Path(d)))
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                init = await session.initialize()
                require(init.protocolVersion=="2025-06-18","protocol mismatch")
                catalog = await session.list_tools()
                require({x.name for x in catalog.tools}==TOOLS,"unexpected tool catalog")
                out = await session.call_tool("apex_public_capabilities",{})
                require(not out.isError and out.structuredContent["execution_authorized"] is False
                        and out.structuredContent["context_release_available_here"] is False,"authority mismatch")
                good = await session.call_tool("apex_foundation_compatibility",
                    {"version":"0.2.1","capability":"foundation.validate"})
                require(not good.isError and good.structuredContent["version_supported"] is True
                        and good.structuredContent["registry_verified"] is False,"policy mismatch")
                for name,args in (("apex_context",{}),("apex_public_capabilities",{"path":"/tmp"}),
                                  ("apex_foundation_compatibility",{"version":"0.2.1","capability":"../x"})):
                    try:
                        out=await session.call_tool(name,args)
                    except McpError as exc:
                        require(exc.error.code == -32602,"unexpected RPC error")
                    else:
                        require(out.isError is True,"invalid request accepted")
    print("ACE_OFFICIAL_SDK_PASS",json.dumps({"sdk":"1.29.1","protocol":"2025-06-18",
          "tools":sorted(TOOLS),"positive_calls":2,"negative_calls":3,"model_called":False}))

async def codex(binary):
    with tempfile.TemporaryDirectory(prefix="ace-codex-") as d:
        home=Path(d);env=clean_env(home)
        cfg=home/"codex";cfg.mkdir()
        (cfg/"config.toml").write_text("[mcp_servers.apex]\ncommand = "+json.dumps(sys.executable)
            +"\nargs = "+json.dumps(ARGS)+"\ncwd = "+json.dumps(str(ROOT))+"\nstartup_timeout_sec = 10\n")
        p=await asyncio.create_subprocess_exec(str(binary),"app-server",cwd=ROOT,env=env,
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
            limit=1024*1024)
        async def send(obj):
            p.stdin.write((json.dumps(obj)+"\n").encode());await p.stdin.drain()
        async def request(i,method,params):
            await send({"id":i,"method":method,"params":params})
            async with asyncio.timeout(25):
                for _ in range(256):
                    raw=await p.stdout.readline()
                    require(raw,"Codex closed transport")
                    msg=json.loads(raw)
                    if msg.get("id")==i and ("result" in msg or "error" in msg):
                        require("error" not in msg,"Codex RPC rejected "+method)
                        return msg["result"]
                raise RuntimeError("too many messages")
        try:
            await request(1,"initialize",{"clientInfo":{"name":"apex-validation","version":"0.1.0"}})
            await send({"method":"initialized"})
            res=await request(2,"mcpServerStatus/list",{"serverName":"apex","detail":"toolsAndAuthOnly"})
            rows=[x for x in res["data"] if x["name"]=="apex"]
            require(len(rows)==1,"Codex MCP server missing")
            tools={v.get("name",k) for k,v in rows[0]["tools"].items()}
            require(tools==TOOLS,"Codex MCP discovery mismatch")
            print("ACE_CODEX_HOST_DISCOVERY_PASS",json.dumps({"tools":sorted(tools),
                    "model_called":False,"tool_execution_by_codex":False}))
        finally:
            if p.returncode is None:
                p.terminate()
                try: await asyncio.wait_for(p.wait(),3)
                except asyncio.TimeoutError:
                    p.kill();await p.wait()

def counters(path):
    return {k:int(v) for k,v in (line.split() for line in path.read_text().splitlines())}

def aggregate():
    # Only a dedicated transient hosted-runner unit may run the bounded pressure fixtures.
    cgline=next(x for x in Path("/proc/self/cgroup").read_text().splitlines() if x.startswith("0::"))
    rel=cgline[3:]
    require(rel.endswith("/apex-ace062-aggregate.service"),"dedicated cgroup required")
    cg=Path("/sys/fs/cgroup")/rel.lstrip("/")
    require((cg/"memory.max").read_text().strip()==str(160*1024**2),"memory limit missing")
    require((cg/"memory.swap.max").read_text().strip()=="0","swap limit missing")
    require((cg/"pids.max").read_text().strip()=="16","PID limit missing")
    quota,period=map(int,(cg/"cpu.max").read_text().split())
    require(quota==period,"CPU quota missing")
    require((cg/"memory.oom.group").read_text().strip()=="0","unsupported OOM policy")
    require(int((cg/"memory.current").read_text())<64*1024**2,"initial memory too high")
    require(set(os.listdir("/sys/class/net"))=={"lo"},"network not isolated")
    def children(code,n):
        ps=[]
        try:
            for _ in range(n):
                ps.append(subprocess.Popen([sys.executable,"-I","-S","-c",code],
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
            return ps
        except BaseException:
            stop(ps);raise
    def stop(ps):
        for p in ps:
            if p.poll() is None: p.kill()
        for p in ps: p.wait(timeout=3)
    initial=counters(cg/"cpu.stat")["nr_throttled"]
    ps=children("import time; end=time.monotonic()+1.5\nwhile time.monotonic()<end: pass",2)
    try:
        require(all(p.wait(timeout=5)==0 for p in ps),"CPU worker failed")
    finally: stop(ps)
    require(counters(cg/"cpu.stat")["nr_throttled"]>initial,"CPU quota not exercised")
    before=counters(cg/"pids.events")["max"]
    ps=[]
    try:
        for _ in range(20):
            try: ps.append(subprocess.Popen([sys.executable,"-I","-S","-c","import time;time.sleep(4)"]))
            except OSError as e:
                require(e.errno==errno.EAGAIN,"unexpected PID error");break
        else: raise RuntimeError("PID cap not exercised")
        require(counters(cg/"pids.events")["max"]>before,"PID limit not recorded")
    finally: stop(ps)
    before=counters(cg/"memory.events")["oom_kill"]
    ps=children("import time; open('/proc/self/oom_score_adj','w').write('500'); b=bytearray(100*1024**2); time.sleep(2)",2)
    try:
        codes=[p.wait(timeout=6) for p in ps]
    finally: stop(ps)
    require(-9 in codes and counters(cg/"memory.events")["oom_kill"]>before,"memory limit not exercised")
    print("ACE_AGGREGATE_CGROUP_PASS",json.dumps({"memory_max_mib":160,"cpu_quota":1,
          "pids_max":16,"network":"loopback_only","oom_scope":"dedicated_service","model_called":False}))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["sdk","codex","aggregate"])
    p.add_argument("--binary",type=Path)
    a=p.parse_args()
    if a.mode=="sdk": asyncio.run(asyncio.wait_for(sdk(),45))
    elif a.mode=="codex":
        require(a.binary is not None,"binary required")
        asyncio.run(asyncio.wait_for(codex(a.binary.resolve(strict=True)),60))
    else: aggregate()
if __name__=="__main__": main()

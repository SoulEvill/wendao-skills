"""Run against a disposable T3 server only. No login, inference or pairing."""
import concurrent.futures
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
from install import definition

T3 = os.environ.get("PORTFOLIO_TEST_T3")
ITEM = dict(id="CASE-1", project="Example", initiative="Build", outcome="Measure drift", next="Read diff",
            owner="Owner", state="Active", tags=["test"], threads=[], refs=[], parent="")


@unittest.skipUnless(T3, "Set PORTFOLIO_TEST_T3 to an absolute t3 executable to run native probes")
class Native(unittest.TestCase):
    @contextlib.contextmanager
    def server(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with tempfile.TemporaryFile(dir=self.tmp) as log:
            proc = subprocess.Popen([T3,"serve","--host","127.0.0.1","--port",str(port),"--no-browser"],
                env=self.env,cwd=self.tmp,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            try:
                for _ in range(60):
                    if proc.poll() is not None:
                        self.fail("test host stopped")
                    try:
                        with socket.create_connection(("127.0.0.1",port),timeout=.25):
                            break
                    except OSError:
                        time.sleep(.2)
                for _ in range(15):
                    if self.call("list", soft=True) is not None:
                        break
                    time.sleep(.25)
                time.sleep(.55)
                yield
            except BaseException:
                log.seek(0)
                lines = log.read().decode(errors="ignore").splitlines()
                print([t[:200] for t in lines if "workflow" in t.lower() and "token" not in t.lower()][-5:])
                raise
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=7)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()

    def setUp(self):
        self.assertTrue(Path(T3).is_absolute())
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name).resolve()
        home=self.tmp/"t3"
        (home/"userdata").mkdir(parents=True)
        (home/"workflows").mkdir()
        (home/"userdata/settings.json").write_text('{"workflowsEnabled":true,"defaultRuntimeMode":"approval-required"}')
        (home/"workflows/wd-portfolio.ts").write_text(definition({"Other":"other"},pulse=True,view=str(self.tmp/"wd-portfolio-view.json")))
        self.env=dict(HOME=str(self.tmp),USER="pilot",PATH="/usr/bin:/bin",TMPDIR=str(self.tmp),
            T3CODE_HOME=str(home),T3CODE_WORKFLOWS=str(home/"workflows"),T3CODE_TELEMETRY_ENABLED="false",
            T3CODE_TELEMETRY_TIER="off",DO_NOT_TRACK="1",OTEL_SDK_DISABLED="true",
            DD_TRACE_ENABLED="false",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull)

    def call(self,*args,soft=False):
        r=subprocess.run([T3,"workflow",*args,"--json"],text=True,capture_output=True,env=self.env,cwd=self.tmp,timeout=25)
        if r.returncode and soft:
            return None
        self.assertEqual(r.returncode,0,r.stderr[:320])
        return json.loads(r.stdout)

    def run_native(self,key,payload,workflow="wd-portfolio"):
        run=self.call("start",workflow,"--key",key,"--input",json.dumps(payload))["run"]
        for _ in range(30):
            if run["status"]=="waiting" and key=="resume":
                subprocess.run([T3,"workflow","signal",'{"choice":"Release"}',"--run",run["runId"],"--wait","resume"],
                               env=self.env,cwd=self.tmp,check=True,timeout=12,stdout=subprocess.DEVNULL)
            elif run["status"]!="running":
                break
            time.sleep(.08)
            run=self.call("show",run["runId"])["run"]
        self.assertEqual(run["status"],"completed",str(run)[:500])
        return run["result"]

    def post(self,key,**args):
        return self.run_native(key,{"command":args})["ok"]

    def test_native(self):
        def read():
            return self.call("store","list","portfolio/v1/item/")
        def publish(i):
            return self.post("r"+str(i),op="report",event="e"+str(i),summary="patch",link="",thread="mcp:t",revision=1,id="CASE-1")
        with self.server():
            self.assertFalse(self.post("dup",op="seed",items=[ITEM,ITEM]))
            self.assertEqual(read(),[])
            self.assertTrue(self.post("seed",op="seed",items=[ITEM]))
            self.assertFalse(self.post("twice",op="seed",items=[ITEM]))
            self.assertFalse(self.post("wrong",op="create",item=dict(ITEM,id="BAD-2",refs=["javascript:fail"])))
            self.assertFalse(self.run_native("other",dict(id="CASE-1",project="other",brief="Check",revision=1),"wd-assignment")["ok"])
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                a=ex.submit(self.post,"move",op="edit",id="CASE-1",revision=1,patch={"state":"Review"})
                b=ex.submit(self.post,"pause",op="hold",id="CASE-1",revision=1,reason="Owner")
                self.assertTrue(all(ex.map(publish, range(12))))
                self.assertTrue(b.result())
                a.result()
            self.assertTrue(publish(0))
            self.assertFalse(self.post("late",op="edit",id="CASE-1",revision=1,patch={"state":"Ready"}))
            self.assertFalse(self.post("dup2",op="report",id="CASE-1",revision=1,event="e1",summary="different",link="",thread=""))
            self.assertEqual(len(self.call("store","list","portfolio/v1/fact/")),12)
            view=self.tmp/"wd-portfolio-view.json"
            self.assertEqual(view.stat().st_mode & 0o777,0o600)
            projection=json.loads(view.read_text())["items"][0]
            self.assertEqual(projection["evidenceCount"],12)
            self.assertTrue(projection["held"])
            self.assertNotIn("threads",projection)
            self.assertNotIn("patch",view.read_text())
            before=read()
            self.assertTrue(before[0]["value"]["held"])
            tick=dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
            self.assertEqual(self.run_native("pulse",{"scheduledAt":tick},"wd-pulse")["held"],["CASE-1"])
            self.assertFalse(self.run_native("unbound",dict(id="CASE-1",project="example",brief="Check",revision=1),"wd-assignment")["ok"])
        with self.server():
            self.assertEqual(read(),before)
            rev=before[0]["value"]["revision"]
            self.assertTrue(self.post("resume",op="resume",id="CASE-1",revision=rev))
            self.assertTrue(publish(0))
            self.assertFalse(self.post("badclose",op="close",id="CASE-1",revision=rev+1,event="e1",next="Old"))
            self.assertTrue(self.post("report",op="report",id="CASE-1",revision=rev+1,event="verified",summary="tests",thread="",link=""))
            self.assertTrue(self.post("close",op="close",id="CASE-1",revision=rev+1,event="verified",next="Verified"))
            self.assertEqual(read()[0]["value"]["state"],"Done")

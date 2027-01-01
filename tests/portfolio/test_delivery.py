"""Prove the installed tools with two isolated local T3 servers and a manual relay."""
import contextlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import unittest

import test_portfolio_native as fixture

SKILL = Path(__file__).resolve().parents[2] / "skills/wd-portfolio"
RELEASE = "a9" * 20


class Host:
    def __init__(self, test, title):
        self.test, self.env = test, test.env
        self.root, self.home = test.tmp, test.tmp / "t3"
        self.repo = self.root / title
        self.profile = self.root / "wd-portfolio.json"
        self.run(["git", "init", "-q", self.repo], cwd=self.root)
        self.run(["git","-c","user.name=Test","-c","user.email=test@example.invalid",
                  "commit","--allow-empty","-qm","Synthetic baseline"])
        definition = self.home / "workflows/wd-portfolio.ts"
        definition.unlink()  # Only the fixture's placeholder in this temporary home.
        with test.server():
            added = self.run([fixture.T3, "project", "add", self.repo], cwd=self.root)
            self.project_id = re.search(r"Added project ([a-zA-Z0-9:-]+) ", added)[1]
        self.profile.write_text(json.dumps(dict(
            cli=fixture.T3, coordinator="Desk", home=str(self.home),
            workflows=str(self.home/"workflows"), projects={"Desk":str(self.repo)},
            bindings={"Desk":self.project_id}, view=str(self.root/"wd-portfolio-view.json"),
            pulse=False, limit=2, allowCliPayloads=True)))
        self.profile.chmod(0o600)
        self.run([sys.executable,"-IB",SKILL/"install.py",self.profile])
        (self.root/"wd-roadmap.json").write_text(json.dumps(dict(version=1,tracks=[
            dict(name="Adoption",goal="Check the handoff",
                 phases=[dict(name="Confirm",items=["KIT-1"])])])))

    def run(self, cmd, *, cwd=None, data=None, reject=None, env=None):
        result=sp.run(cmd,env=env or self.env,cwd=cwd or self.repo,input=data,
                      timeout=35,capture_output=True,text=True)
        if reject is not None:
            self.test.assertNotEqual(result.returncode,0)
            self.test.assertIn(reject,result.stderr)
            self.test.assertFalse(result.stdout)
        else:
            self.test.assertEqual(result.returncode,0,result.stderr[:250])
        return result.stdout

    def wd(self,*args,**kw):
        return self.run([sys.executable,"-IB",SKILL/"wd.py","--profile",self.profile,*args],**kw)

    def create(self, name):
        item=dict(fixture.ITEM,id="KIT-1",state="Waiting",project="Desk",outcome=name,
                  next="Wait for confirmation",tags=["release-"+RELEASE])
        self.wd("apply",data=json.dumps(dict(op="create",item=item)))

    def receipt(self, seq, state):
        return self.run([sys.executable,"-IB",SKILL/"exchange.py",RELEASE,str(seq),state])


@unittest.skipUnless(fixture.T3, "Set PORTFOLIO_TEST_T3 to run two disposable T3 servers")
class Delivery(unittest.TestCase):
    def test_two_servers(self):
        with contextlib.ExitStack() as stack:
            def create_host(name):
                test = fixture.Native("test_native")
                stack.callback(test.doCleanups)
                test.setUp()
                host = Host(test, name)
                stack.enter_context(test.server())
                return host
            publisher, consumer = create_host("origin"), create_host("destination")
            publisher.create("Publisher-only sample")
            consumer.create("Consumer-only sample")
            self.assertIn("Consumer-only sample",consumer.wd("roadmap"))
            self.assertNotIn("Publisher-only sample",consumer.wd("html"))
            self.assertNotIn("Consumer-only sample",publisher.wd("html"))
            publisher.wd("pulse", env=consumer.env,reject="Wrong T3 environment")
            args=("receipt","KIT-1","--confirm-source")
            first=consumer.receipt(1,"received")
            publisher.wd("receipt","KIT-1",data=first,reject="Verify the approved channel")
            publisher.wd(*args,data=first.replace(RELEASE,"f"*40),reject="Wrong or ambiguous release")
            publisher.wd(*args,data=first)
            def check_receipt(seq, state):
                row=json.loads(publisher.wd("get","KIT-1"))
                self.assertEqual(row["state"],"Waiting")
                self.assertEqual(row["evidence"],[])
                self.assertIn(f"receipt-{seq}-{state}",row["tags"])
            check_receipt(1,"received")
            self.assertIn("already current",publisher.wd(*args,data=first))
            publisher.wd(*args,data=consumer.receipt(2,"blocked"))
            publisher.wd(*args,data=first,reject="Late or conflicting")
            publisher.wd(*args,data=consumer.receipt(2,"adopted"),reject="Late or conflicting")
            check_receipt(2,"blocked")
            self.assertIn("Reported blocked",publisher.wd("roadmap"))
            self.assertNotIn("Reported blocked",consumer.wd("roadmap"))
            publisher.wd(*args,data=consumer.receipt(3,"verified"))
            check_receipt(3,"verified")
            self.assertIn("Reported verified",publisher.wd("html"))
            publisher.wd(*args,data=consumer.receipt(4,"adopted"))
            final=json.loads(publisher.wd("get","KIT-1"))
            self.assertEqual((final["state"],final["revision"]),("Waiting",5))
            self.assertIn("Reported adopted",publisher.wd("view"))
            self.assertEqual(json.loads(consumer.wd("get","KIT-1"))["revision"],1)
            self.assertFalse(json.loads(publisher.wd("snapshot"))["failures"])
            def action(op, rev, **kwargs):
                cmd = dict(id="KIT-1",revision=rev,op=op,**kwargs)
                publisher.wd("apply",data=json.dumps(cmd))
            action("report",5,event="owner",summary="Synthetic owner confirmed",link="",thread="")
            action("close",5,event="owner",next="Complete")
            rollback=consumer.receipt(5,"rolled-back")
            publisher.wd(*args,data=rollback,reject="Waiting")
            action("reopen",6,next="Review rollback")
            action("edit",7,patch={"state":"Waiting"})
            publisher.wd(*args,data=rollback)
            self.assertIn("Reported rolled-back",publisher.wd("roadmap"))

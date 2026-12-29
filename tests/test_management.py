import contextlib
import errno
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import texview as tv
from support import application, Browser, manuscript


class ManagementTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.a=self.root/"allowed"/"a"
        self.b=self.root/"allowed"/"b"
        self.bad=self.root/"unlisted"
        for folder in (self.a,self.b,self.bad):
            manuscript(folder)
        self.home=self.root/"home"
        env=mock.patch.dict(os.environ,{"TEXVIEW_HOME":str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def test_global_config(self):
        self.home.mkdir()
        (self.home/"config.toml").write_text(
            f'port=8200\ntoken="test-phrase"\nprojects=["{self.a}", "{self.b}"]\n')
        args=tv.options(["serve"])
        self.assertEqual((args.port,args.token,args.dirs),(8200,"test-phrase",[str(self.a),str(self.b)]))
        args=tv.options(["serve","--port","8767",str(self.b),"--token","x"])
        self.assertEqual((args.port,args.token,args.dirs),(8767,"x",[str(self.b)]))
        self.assertFalse(tv.options(["serve","--no-token"]).token)
        self.assertEqual(tv.options(["status"]).port,8200)

    def test_reported_scope(self):
        (self.a/"extra.pdf").write_bytes(b"%PDF")
        (self.a/"chapter.tex").write_text("one")
        tv.publish(self.a,".texview/history/main_20261227_121212.pdf",b"%PDF",internal=True)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(tv.main(["list",str(self.a),"--all","--json"]),0)
        data=json.loads(buf.getvalue())["a"]
        self.assertEqual(len(data["mains"]),1)
        self.assertEqual(len(data["sources"]),2)
        self.assertEqual(data["pdfs"][0]["path"],"extra.pdf")
        self.assertEqual(len(data["history"]["main.tex"]),1)
        app=application(self.a,extra=["--pdf-only","--bind","127.0.0.1"])
        status=tv.Control(app,8766).info()
        self.assertTrue(status["pdf_only"])
        self.assertEqual(status["bind"],"127.0.0.1")
        self.assertFalse(status["partial"])

    def test_no_implicit_service_root(self):
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            tv.options(["serve","--require-projects"])
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            tv.options(["serve","--token","same","--admin-token","same"])
        args=tv.options(["serve",str(self.a),"--allow-build-button"])
        self.assertTrue(args.show_admin)
        self.assertNotEqual(args.token,args.admin_token)

    def test_pid_file_never_owns_other_process(self):
        port=8234
        record=self.home/f"texview-{port}.pid"
        with tv.pid_record(port,False):
            self.assertFalse(self.home.exists())
        with tv.pid_record(port,True):
            self.assertEqual(record.stat().st_mode&0o777,0o600)
            self.assertEqual(record.read_text().strip(),str(os.getpid()))
        self.assertFalse(record.exists())
        foreign=self.root/"foreign"
        foreign.write_text("123")
        record.symlink_to(foreign)
        with self.assertRaises(PermissionError),tv.pid_record(port,True):
            pass
        self.assertEqual(foreign.read_text(),"123")

    def test_control_identity_and_role(self):
        app=application(self.a,extra=["--bind","127.0.0.1"])
        app.scan()
        local=tv.Control(app,8766)
        self.assertNotIn("?token",local.answer("status")["url"])
        self.assertIn("?token=",local.answer("open")["url"])
        ticket=local.answer("ticket")["ticket"]
        b=Browser(app)
        self.assertEqual(b.request("/?ticket="+ticket)[0],200)
        self.assertFalse(b.get("/api/state")["caps"]["admin"])
        self.assertEqual(b.request("/?ticket="+ticket)[0],401)
        with mock.patch("os.kill",side_effect=AssertionError),mock.patch("os.killpg",side_effect=AssertionError):
            local.answer("stop")
            self.assertTrue(app.stop_event.is_set())
        conn=mock.Mock()
        conn.getsockopt.return_value=struct.pack("3i",100,os.getuid()+1,0)
        with self.assertRaises(PermissionError):
            tv.peer(conn)

    def test_spoofed_service_never_gets_stop(self):
        conn=mock.MagicMock()
        conn.__enter__.return_value=conn
        conn.getsockopt.return_value=struct.pack("3i",995,os.getuid(),0)
        fake={"pid":994,"protocol":"texview/2","id":"0"*32,"port":8123}
        conn.recv.return_value=(json.dumps(fake)+"\n").encode()
        with mock.patch.object(tv.socket,"socket",return_value=conn),self.assertRaises(ValueError):
            tv.query_instance(8123,"stop")
        conn.sendall.assert_not_called()

    def test_occupied_port_does_not_build_or_kill(self):
        with mock.patch("texview_core.cli.Server",side_effect=OSError(errno.EADDRINUSE,"busy")), \
                mock.patch("texview_core.scheduler.build",side_effect=AssertionError), \
                mock.patch.object(tv.os,"kill",side_effect=AssertionError), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(tv.main(["serve",str(self.a),"--build"]),1)
        self.assertIn("--port",err.getvalue())
        self.assertFalse((self.a/".texview").exists())

    def test_startup_report_and_shutdown_without_listeners(self):
        args=tv.options(["serve",str(self.a),"--build","--bind","127.0.0.1","--detach"])
        app=tv.App(args)
        pid=self.home/f"texview-{args.port}.pid"
        srv=mock.MagicMock()
        srv.__enter__.return_value=srv
        srv.server_port=args.port
        def shutdown():
            self.assertEqual(int(pid.read_text()),os.getpid())
            app.stop_event.set()
        srv.handle_request.side_effect=shutdown
        with mock.patch("texview_core.cli.Server",return_value=srv), \
                mock.patch.object(tv.Control,"__enter__",lambda self:self), \
                mock.patch.object(tv.Control,"__exit__",lambda *_:None), \
                mock.patch.object(tv.signal,"signal"), \
                mock.patch("texview_core.scheduler.build",return_value={"status":"ok"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            tv.serve(args,app)
        self.assertIn("http://127.0.0.1:8766/?token=",out.getvalue())
        self.assertIn("1 份主稿",out.getvalue())
        self.assertIn("自动构建开启",out.getvalue())
        self.assertIn("█",out.getvalue())
        self.assertFalse(pid.exists())
        self.assertTrue(all(not t.is_alive() for t in app.threads+app.scheduler.workers))

    def test_temporary_ssh_example_uses_only_requested_directory(self):
        for name in ("minimal","chinese"):
            args=tv.options(["serve","--example",name,"--ssh-session","--build","--port","59502"])
            self.assertEqual(args.dirs,[str(tv.HERE.parent/"examples"/name)])
            self.assertEqual(args.bind,"127.0.0.1")
            self.assertNotEqual(args.token,"")
            self.assertTrue(args.build)
            self.assertFalse(args.detach)
        for bad in (["--detach"],["--no-token"],["--bind","0.0.0.0"],
                    ["--example","minimal"],["--example","../else"]):
            with self.subTest(flags=bad),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                tv.options(["serve","--ssh-session",str(self.a),*bad])
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            tv.options(["serve","--ssh-session"])

    def test_temporary_ssh_lifetime_and_single_use_ticket(self):
        args=tv.options(["serve",str(self.a),"--port","59210","--ssh-session","--token","long-term-secret"])
        app=tv.App(args)
        srv=mock.MagicMock()
        srv.__enter__.return_value=srv
        srv.server_port=args.port
        output=io.StringIO()
        read,write=os.pipe()
        with os.fdopen(read,"rb") as stdin,os.fdopen(write,"wb") as channel:
            def check():
                marker,identity,ticket=output.getvalue().strip().split()
                self.assertEqual((marker,identity),("TEXVIEW1",app.identity))
                self.assertNotIn(args.token,output.getvalue())
                b=Browser(app)
                self.assertEqual(b.request("/?ticket="+ticket)[0],200)
                self.assertEqual(b.get("/api/projects"),["a"])
                self.assertEqual(Browser(app).request("/?ticket="+ticket)[0],401)
                channel.close()
            srv.handle_request.side_effect=check
            with mock.patch("texview_core.cli.Server",return_value=srv), \
                    mock.patch.object(tv.Control,"__enter__",lambda self:self), \
                    mock.patch.object(tv.Control,"__exit__",lambda *_:None), \
                    mock.patch.object(tv.signal,"signal"),mock.patch.object(tv.sys,"stdin",stdin), \
                    contextlib.redirect_stdout(output):
                tv.serve(args,app)
        srv.handle_request.assert_called_once()
        self.assertTrue(app.stop_event.is_set())
        self.assertFalse(self.home.exists())

    def test_example_port_busy_notifies_launcher_without_running_a_build(self):
        with mock.patch("texview_core.cli.Server",side_effect=OSError(errno.EADDRINUSE,"busy")), \
                mock.patch("texview_core.scheduler.build",side_effect=AssertionError), \
                mock.patch.object(tv.os,"kill",side_effect=AssertionError), \
                contextlib.redirect_stderr(io.StringIO()) as stderr,contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(tv.main(["serve","--example","minimal","--ssh-session","--port","51001","--build"]),1)
        self.assertEqual(out.getvalue(),"TEXVIEW_PORT_BUSY\n")
        self.assertIn("51001",stderr.getvalue())

    def test_windows_entry_points(self):
        client=tv.HERE.parent/"client"
        powershell=(client/"texview.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("-Example",(client/"texview-example.cmd").read_text())
        self.assertIn("-Setup",(client/"texview-setup.cmd").read_text())
        self.assertIn("serve --example minimal --build --bind 127.0.0.1 --port $remotePort --ssh-session",powershell)
        self.assertIn("TEXVIEW_PORT_BUSY",powershell)
        self.assertIn("Get-TexviewLocalPort",powershell)
        self.assertNotIn("StrictHostKeyChecking=no",powershell)
        self.assertNotIn("-Example",(client/"texview.cmd").read_text())

    def test_ticket_expires_and_cannot_manage(self):
        app=application(self.a,extra=["--allow-projects-under",str(self.a.parent)])
        local=tv.Control(app,8766)
        with mock.patch.object(tv.time,"monotonic",return_value=10):
            ticket=local.answer("ticket")["ticket"]
        with mock.patch.object(tv.time,"monotonic",return_value=71):
            self.assertEqual(Browser(app).request("/?ticket="+ticket)[0],401)
        b=Browser(app)
        self.assertEqual(b.request("/?ticket="+local.answer("ticket")["ticket"])[0],200)
        b.csrf=b.get("/api/state")["csrf"]
        data={"action":"add","path":"b"}
        self.assertEqual(b.request("/api/projects","POST",data)[0],403)
        self.assertEqual(Browser(app).request("/api/projects","POST",data,
                                             headers={"Authorization":"Bearer admin"})[0],200)

    def test_dynamic_authorization_and_symlink(self):
        data={"action":"add","path":"b"}
        b=Browser(application(self.a));b.login("admin")
        self.assertEqual(b.request("/api/projects","POST",data)[0],403)
        app=application(self.a,extra=["--allow-projects-under",str(self.a.parent)])
        visitor=Browser(app);visitor.login("read")
        self.assertEqual(visitor.request("/api/projects","POST",data)[0],403)
        owner=Browser(app);owner.login("admin")
        (self.a.parent/"link").symlink_to(self.bad,target_is_directory=True)
        for path in ("../unlisted","link","/","..",""):
            s,_,_=owner.request("/api/projects","POST",{"action":"add","path":path})
            self.assertEqual(s,403,path)
        self.assertEqual(owner.request("/api/projects","POST",data)[0],200)
        app.scan()
        self.assertEqual(visitor.get("/api/projects"),["a","b"])
        self.assertEqual(len(visitor.get("/api/files?p=b")["mains"]),1)
        s,_,_=owner.request("/api/projects","POST",{"action":"remove","p":"b"})
        self.assertEqual(s,200)
        self.assertEqual(visitor.request("/f/b/main.tex")[0],404)
        self.assertTrue((self.b/"main.tex").exists())

    def test_private_header_and_no_token_logging(self):
        app=application(self.a,extra=["--verbose"])
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code,headers,_=Browser(app).request("/?token=read","HEAD")
        self.assertEqual(code,200)
        self.assertEqual(headers["X-Texview-Instance"],app.identity)
        self.assertNotIn("read",err.getvalue())
        self.assertNotIn("token",err.getvalue())

    def test_qr_independent_decoded_vectors(self):
        for text,digest in [
            ("a","becbf8de70b53eefd4fc82a706553a31e4194362b5116484c6892a8140de92b1"),
            ("c"*164,"c0c92779f5ca1560eb6d0e93eb7cbb36d880c9732fb99bba7cb6f70acbe36065"),
            ("d"*255,"20423afcb68012c841932f4a0ceda293773ef551fd6b3685ab8d925d2a87f4c1"),
            ("f"*2953,"89109c2e1774f87178a6bf01e332087f50dd65f73c66c79aa5e21a20ae6dfcf2")]:
            matrix=tv.qr_matrix(text)
            self.assertEqual(hashlib.sha256(bytes(bit for row in matrix for bit in row)).hexdigest(),digest)
        with self.assertRaises(ValueError):
            tv.qr_matrix("z"*2954)
        rendered=tv.qr_text("http://127.0.0.1:8766/?token=sample")
        self.assertIn("█",rendered)
        self.assertNotIn("\x1b",rendered)

    @unittest.skipUnless(shutil.which("bash"),"Bash unavailable")
    def test_ssh_launcher_no_credentials_on_disk(self):
        client=Path(__file__).resolve().parents[1]/"client"/"texview.sh"
        fake=self.root/"ssh"
        fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/args"\nexit 255\n')
        fake.chmod(0o700)
        env={**os.environ,"PATH":str(self.root)+":"+os.environ.get("PATH",""),
             "HOME":str(self.root),"XDG_CONFIG_HOME":str(self.root/"config")}
        def invoke(data):
            return subprocess.run(["bash",str(client),"--setup"],input=data,text=True,capture_output=True,
                                  cwd=self.root,env=env,timeout=5)
        r=invoke("viewer@paper-host\n8766\n9876\n\n")
        self.assertNotEqual(r.returncode,0)
        args=(self.root/"args").read_text()
        self.assertIn("127.0.0.1:9876:127.0.0.1:8766",args)
        self.assertIn("ExitOnForwardFailure=yes",args)
        self.assertIn("--ssh-session",args)
        self.assertNotIn("StrictHostKeyChecking=no",args)
        conf=self.root/"config/texview/connection"
        self.assertEqual(conf.stat().st_mode&0o777,0o600)
        (self.root/"args").unlink()
        self.assertNotEqual(invoke("-not-an-alias\n\n\n\n").returncode,0)
        self.assertFalse((self.root/"args").exists())
    @unittest.skipUnless(shutil.which("bash"),"Bash unavailable")
    def test_launcher_opens_short_lived_url_only_for_correct_instance(self):
        # The temporary stand-in supplies an HTTP response via the same header parser.
        client=Path(__file__).resolve().parents[1]/"client"/"texview.sh"
        local=self.root/"local.sh"
        code=client.read_text()
        old=next(line for line in code.splitlines() if "exec 9<>" in line)
        local.write_text(code.replace(old, '    exec 9<> "$HOME/header"'))
        identity="c"*32
        ticket="T_"*16
        for script,text in {"ssh":f"echo 'TEXVIEW1 {identity} {ticket}'",
                            "xdg-open":'printf "%s" "$1" > "$HOME/url"'}.items():
            file=self.root/script
            file.write_text("#!/bin/sh\n"+text+"\n")
            file.chmod(0o700)
        env={**os.environ,"PATH":str(self.root)+":"+os.environ["PATH"],
             "HOME":str(self.root),"XDG_CONFIG_HOME":str(self.root/"config")}
        for correct in (False,True):
            marker=identity if correct else "d"*32
            (self.root/"header").write_bytes((" "*128+"\r\nX-Texview-Instance: "+marker+"\r\n\r\n").encode())
            proc=subprocess.run(["bash",str(local),"--setup"],cwd=self.root,env=env,timeout=6,
                                input="test-alias\n8766\n9876\n~/papers/texview.py\n",text=True,capture_output=True)
            self.assertEqual(proc.returncode==0,correct,proc.stderr)
            self.assertNotIn(ticket,proc.stdout+proc.stderr)
            self.assertNotIn(ticket,(self.root/"config/texview/connection").read_text())
            if not correct:
                self.assertFalse((self.root/"url").exists())
        for _ in range(100):
            if (self.root/"url").exists() and (self.root/"url").stat().st_size:
                break
            tv.time.sleep(.01)
        self.assertEqual((self.root/"url").read_text(),"http://127.0.0.1:9876/?ticket="+ticket)

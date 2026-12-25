"""標準CLIとGitHubを合成し、当回だけのRunner契約を検証する。"""
import concurrent.futures
from contextlib import redirect_stdout
from datetime import datetime
import fcntl
import hashlib
import io
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit
import threading
import unittest
import unicodedata
import uuid
from types import SimpleNamespace
from unittest import mock
import zlib

SCRIPT = Path(__file__).resolve().with_name("issue")
LOADER = SourceFileLoader("issue_under_test", str(SCRIPT))
SPEC = spec_from_loader(LOADER.name, LOADER)
ISSUE = module_from_spec(SPEC)
sys.modules[LOADER.name] = ISSUE
LOADER.exec_module(ISSUE)
SID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
REPO = "fixture/one"
REPORT = {"schema_version": 1, "result": "PASS"}
FINGERPRINT = hashlib.sha256(b"technical fixture").hexdigest()
FILE_NAME = "formal_dashboard_operations.py"
TECHNICAL_VALUES = (
    "完了: dashboard_operation_boundary_probe_fixture",
    "参照: scheduler_delivery_observation_fixture",
    FILE_NAME,
    FINGERPRINT,
    SID,
    "provider/fixture-model-with-long-identifier-20260101",
    f"/tmp/fixture directory/{FILE_NAME}",
    r'''printf '%s\n' "$candidate_sha256" > ./verify_manifest.txt''',
    'https://example.invalid/report?mode=check',
    'credential_policy @ team',
    'api_key="$RUNTIME_KEY"',
    "token: なし / credentials: 未検出 / Authorization: 標準CLIへ委譲",
    "password=input()",
    'token = os.environ["TOKEN"]',
    "the report performs basic validation",
    "ssh://git@github.com/fixture/one.git",
    "https://git@github.com/fixture/one.git",

)
SECRET_VALUES = (
    f"API_TOKEN={FINGERPRINT}",
    f'password="{FILE_NAME}"',
    f"--api-key '{FILE_NAME}'",
    f"Authorization: Bearer {SID}",
    f"https://user:{SID}@example.invalid/",
    "gho_" + "A" * 36,
    "AKIA" + "A1" * 8,
    "sk-ant-api" + "A" * 40,
)


def marked(body, history=""):
    return f"<!-- current-instruction-start -->\n{body}\n<!-- current-instruction-end -->\n{history}"


def reference(number=1, identifier=100, repo=REPO):
    return f"https://github.com/{repo}/issues/{number}#issuecomment-{identifier}"


def sized_response(characters, byte_count):
    """文字数とUTF-8バイト数を個別に調整した最終応答を返す。"""
    ending = "\nISSUE_REPORT: " + json.dumps(REPORT)
    extra = byte_count - characters
    four_byte, two_byte = divmod(extra, 3)
    ascii_count = characters - len(ending) - four_byte - two_byte
    result = "𠮷" * four_byte + "é" * two_byte + "a" * ascii_count + ending
    assert (len(result), len(result.encode())) == (characters, byte_count)
    return result


MOCK = r'''
import json,os,sys,time
from pathlib import Path
p=Path(os.environ["IR_FIXTURE"])
control=json.loads((p/"control.json").read_text())
args=sys.argv[1:]
tool=Path(sys.argv[0]).name
if tool in ('codex','claude') and 'ISSUE_RUNNER_HOOK_CONTEXT' in os.environ:
    context=json.loads(os.environ['ISSUE_RUNNER_HOOK_CONTEXT'])
    import hashlib
    state=json.loads(Path(context['state_path']).read_text())
    assert state==dict(context=hashlib.sha256(json.dumps(context,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
                       continuations=0,no_progress=0,score=None,digest=None,outcome='initial')
    with (p/'hook-contexts.jsonl').open('a') as out:print(json.dumps(context),file=out)
with (p/"calls.jsonl").open("a") as out:
    print(json.dumps(dict(tool=tool,args=args,cwd=str(Path.cwd()))),file=out)
def event(**row):
    print(json.dumps(row,ensure_ascii=control.get("escape_events",False)),flush=True)
if tool=="gh":
    assert os.environ["GH_HOST"]=="github.com"
    if args[:2]==["issue","view"]:
        stage="fetch" if "body" in args[-1].split(",") else "precheck"
    else:
        stage="readback" if args[0]=="api" else "send"
    if control.get("gh_stage")==stage:
        print("stdout fixture must stay private")
        sys.stderr.write(control.get("gh_stderr",""))
        sys.exit(control["gh_code"])
    if args[:2]==["issue","view"]:
        number=int(args[2]);repo=args[4].removeprefix("github.com/")
        for_post="body" not in args[-1].split(",")
        content=dict(number=control.get("number",number),state=control.get("state","OPEN"),
                     url=control.get("url",f"https://github.com/{repo}/issues/{number}"))
        if for_post:
            content.update(state=control.get("post_state",content["state"]),url=control.get("post_url",content["url"]))
        else:
            content["body"]=control.get("body","合成指示")
        event(**content)
    elif args[:2]==["issue","comment"]:
        if control.get("post")=="reject":
            print("HTTP 403",file=sys.stderr);sys.exit(1)
        assert args[-2:]==["--body-file","-"]
        body=sys.stdin.buffer.read()
        (p/"posted.txt").write_bytes(body)
        if control.get("post")=="too_long":
            print("gh: Body is too long (HTTP 422)",file=sys.stderr);sys.exit(1)
        if control.get("post")=="lost":sys.exit(1)
        print(control.get("receipt","https://github.com/fixture/one/issues/1#issuecomment-300"),
              end="" if control.get("post")=="receipt_fragment" else "\n")
        if control.get("post") in ("nonzero_receipt","receipt_fragment"):sys.exit(1)
    elif args[0]=="api":
        identifier=int(args[-1].rsplit("/",1)[1])
        if identifier==300:
            calls=[json.loads(line) for line in (p/'calls.jsonl').read_text().splitlines()]
            posted=max((n for n,row in enumerate(calls) if row['tool']=='gh' and row['args'][:2]==['issue','comment']),default=-1)
            reads=sum(row['tool']=='gh' and row['args'][0]=='api' for row in calls[posted+1:])
            if reads<=control.get('readback_failures',0):
                print('gh: temporarily unavailable (HTTP 503)',file=sys.stderr);sys.exit(1)
            if control.get("post")=="readback_fail":sys.exit(1)
            body=(p/"posted.txt").read_bytes().decode()
            event(id=301 if control.get("post")=="wrong_id" else 300,
                  html_url="https://github.com/fixture/one/issues/1#issuecomment-300",
                  issue_url="https://api.github.com/repos/fixture/one/issues/1",
                  body=body+"不一致" if control.get("post")=="wrong_body" else body)
        else:sys.exit(90)
    else:sys.exit(90)
    sys.exit(0)
assert tool in ("codex","claude")
assert os.environ["STANDARD_SETTING"]=="keep"
assert "GH_PRIVATE_TEST" not in os.environ
(p/"stdin.txt").write_bytes(sys.stdin.buffer.read())
if control.get("cli_fail"):
    print("error: model unavailable",file=sys.stderr);sys.exit(7)
sid=control.get("sid","11111111-1111-4111-8111-111111111111")
if "--resume" in args:sid=args[args.index("--resume")+1]
if tool=="codex" and "resume" in args and "--last" not in args:sid=args[-2]
sid=control.get("start_sid",sid)
report=json.loads((p/"report.json").read_text())
text=control.get("prose","実施内容\n")+"ISSUE_REPORT: "+control.get("raw_report",json.dumps(report,ensure_ascii=False))
text+=control.get("suffix","")
if control.get("bad_report"):text=control.get("prose","不正報告")
if not control.get("missing_start"):
    if tool=="codex":event(type="thread.started",thread_id=sid)
    else:event(type="system",subtype="init",session_id=sid,**control.get("claude_init",{}))
for extra in control.get("events",[]):event(**extra)
if "cli_stderr" in control:print(control["cli_stderr"],file=sys.stderr)
if control.get("progress"):
    progress=control["progress"]
    print("非JSON "+progress,flush=True)
    print("warning: 応答 "+progress[:len(progress)//2],file=sys.stderr,end="",flush=True)
    print(progress[len(progress)//2:],file=sys.stderr,flush=True)
    if tool=="codex":
        event(type="item.started",item=dict(type="command_execution",command=progress))
        event(type="item.completed",item=dict(type="command_execution",exit_code=0,aggregated_output=progress))
    else:
        event(type="assistant",message=dict(content=[dict(type="tool_use",name="Bash",input=dict(command=progress))]))
        event(type="user",message=dict(content=[dict(type="tool_result",content=progress)]))
if control.get("oversize"):
    print('{"type": "' + "大" * 700000,flush=True,end="" if control.get("oversize_eof") else "\n")
    if control.get("oversize_eof"):sys.exit()
if control.get("malformed_event"):
    print('{"type": "',flush=True)
if control.get("invalid_utf8_event"):
    sys.stdout.buffer.write(b'{"private":"\xff"}\n')
    sys.stdout.buffer.flush()
if tool=="codex":
    event(type="item.started",item=dict(type="command_execution",command="fixture-test"))
    event(type="item.completed",item=dict(type="command_execution",exit_code=0,aggregated_output="試験成功"))
    if control.get("duplicate_response"):
        event(type="item.completed",item=dict(type="agent_message",text=text))
    if not control.get("missing_response"):
        event(type="item.completed",item=dict(type="agent_message",text=control.get("codex_message",text)))
    final=Path(args[args.index("--output-last-message")+1])
    assert final.stat().st_mode&0o777==0o600 and final.parent.stat().st_mode&0o777==0o700
    if control.get("invalid_utf8_final"):
        final.write_bytes(b"private\xff")
    else:
        final.write_text(control.get("codex_final",text))
    terminal=dict(type="turn.failed" if control.get("failed_event") else "turn.completed")
else:
    if not control.get("missing_response"):
        event(type="assistant",session_id=sid,message=dict(content=[dict(type="text",text=text)]),**control.get("assistant_fields",{}))
    terminal=dict(type="result",subtype="success",is_error=False,session_id=control.get("result_sid",sid),result=text,
                  modelUsage={control.get("observed_model","claude-opus-4-20250514"): {}})
    if control.get("missing_result_id"):del terminal["session_id"]
    if control.get("bad_result"):terminal.update(result=[])
for extra in control.get("after_response_events",[]):event(**extra)
terminal.update(control.get("terminal",{}))
if control.get("wrong_event_id"):
    terminal["thread_id" if tool=="codex" else "session_id"]="22222222-2222-4222-8222-222222222222"
if not control.get("missing_terminal"):
    event(**terminal)
    if control.get("duplicate_terminal"):event(**terminal)
    if control.get("contradictory_terminal"):
        if tool=="codex":event(type="turn.failed",thread_id=sid)
        else:event(**{**terminal,"result":"矛盾","is_error":True})
if control.get("pause"):
    (p/"started").write_text(str(os.getpid()));time.sleep(20)
sys.exit(control.get("exit_code",0))
'''


def make_repo(root, repo=REPO):
    """有効なGit断面とoriginを一時領域へ直接用意する。"""
    root.mkdir()
    folder = root / ".git"
    (folder / "objects").mkdir(parents=True)
    (folder / "refs/heads").mkdir(parents=True)
    def obj(kind, raw):
        data = kind.encode() + b" " + str(len(raw)).encode() + b"\0" + raw
        sha = hashlib.sha1(data).hexdigest()
        path = folder / "objects" / sha[:2] / sha[2:]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(zlib.compress(data))
        return sha
    tree = obj("tree", b"")
    commit = obj("commit", f"tree {tree}\nauthor Fixture <fixture@example.invalid> 1 +0000\ncommitter Fixture <fixture@example.invalid> 1 +0000\n\nfixture\n".encode())
    (folder / "HEAD").write_text("ref: refs/heads/main\n")
    (folder / "refs/heads/main").write_text(commit + "\n")
    (folder / "config").write_text(f'[core]\nrepositoryformatversion = 0\n[remote "origin"]\nurl = https://github.com/{repo}.git\n')
    return root


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="issue-test-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        (self.home / ".local/bin").mkdir(parents=True)
        self.root = make_repo(self.base / "clone")
        self.outside = self.base / "outside"
        self.outside.mkdir()
        self.bin = self.base / "tools"
        self.bin.mkdir()
        for name in ("gh", "codex", "claude"):
            path = self.bin / name
            path.write_text(f"#!{sys.executable}\n" + MOCK)
            path.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + ":/usr/bin:/bin",
                        IR_FIXTURE=str(self.base), GH_PRIVATE_TEST="hidden", STANDARD_SETTING="keep")
        self.control()
        self.write("report.json", REPORT)

    def write(self, name, value):
        (self.base / name).write_text(json.dumps(value))

    def control(self, **values):
        self.write("control.json", values)

    def calls(self):
        path = self.base / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def launches(self):
        return [row for row in self.calls() if row["tool"] in ("codex", "claude")]

    def posts(self):
        return [row for row in self.calls() if row["args"][:2] == ["issue", "comment"]]

    def usage_channel_args(self):
        if not getattr(self, "capture_usage", False):
            return [], ()
        channel = tempfile.TemporaryFile(); self.addCleanup(channel.close)
        self.usage_channel = channel
        control = json.loads((self.base / "control.json").read_text())
        digest = hashlib.sha256(control.get("body", "合成指示").encode()).hexdigest()
        return ["--request-id", SID, "--body-sha256", digest, "--server-event-fd", str(channel.fileno())], (channel.fileno(),)

    def invoke(self, *args, expected=0, cwd=None):
        extra, descriptors = self.usage_channel_args() if "--notify" not in args else ([], ())
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *extra, *(() if "--notify" in args else ("--no-accept-updates",)), *args], cwd=cwd or self.root,
                                env=self.env, pass_fds=descriptors, capture_output=True, text=True, timeout=12)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def assert_runner_prefix(self, output, ref):
        native_body = False
        for line in output.rstrip().splitlines():
            if line == ISSUE.BODY_RULE:
                native_body = not native_body
            elif not native_body and line and line != ISSUE.SUMMARY_RULE:
                self.assertRegex(line, r"^🔗 (?:🚀|🏁|ℹ️|⏳|📥|📨|✅|⚠️|❌|⏹️) \[" + re.escape(ref) + r"\] ")
        self.assertFalse(native_body)

class Integration(Fixture):
    def test_finish_time_uses_local_slash_format_for_both_clis(self):
        self.env["TZ"] = "Asia/Tokyo"
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                text = self.invoke("1", "--cli", cli)
                self.assertRegex(text, r"Time: [0-9]{4}/[0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} JST \(elapsed ")

    def test_unconfirmed_resume_keeps_requested_id_separate_and_shows_runner_version(self):
        self.control(cli_fail=True)
        output=self.invoke("1","--cli","codex","--resume",OTHER,expected=3)
        self.assertIn("Session: Codex / ID unconfirmed",output)
        self.assertIn("Requested resume: Codex / "+OTHER+" (actual session unconfirmed)",output)
        self.assertIn("Runner version: "+ISSUE.VERSION,output)
        self.assertNotIn("Session: Codex / "+OTHER,output)
        self.assertFalse(self.posts())

    def test_both_clis_all_modes_and_native_resume_without_runner_history(self):
        for cli in ("codex", "claude"):
            for mode in ("review", "implement"):
                for operation in ((), ("--last",), ("--resume", OTHER)):
                    with self.subTest(cli=cli, mode=mode, operation=operation):
                        out = self.invoke("1", "--cli", cli, "--mode", mode, *operation)
                        args = self.launches()[-1]["args"]
                        if cli == "codex":
                            self.assertEqual("resume" in args, bool(operation))
                            self.assertEqual("--last" in args, operation == ("--last",))
                            self.assertEqual(args[args.index("--sandbox") + 1], "read-only" if mode == "review" else "workspace-write")
                        else:
                            self.assertEqual("--continue" in args, operation == ("--last",))
                            self.assertEqual("--resume" in args, bool(operation) and operation[0] == "--resume")
                        self.assert_summary(out, "Completed")
                        summary = out.split(ISSUE.SUMMARY_RULE)[1].strip().splitlines()
                        sid = OTHER if operation[:1] == ("--resume",) else SID
                        tokens = "Tokens: unavailable (not reported by native CLI)"
                        self.assertEqual(summary[:-1], [
                            "🔗 🏁 [fixture/one#1] Finished: Runner | ✅ Completed (exit 0)",
                            f"🔗 ℹ️ [fixture/one#1] Session: {ISSUE.LABELS[cli]} / {sid}",
                            "🔗 ℹ️ [fixture/one#1] Work result: PASS",
                            "🔗 ✅ [fixture/one#1] GitHub report: posted and verified " + reference(identifier=300),
                            "🔗 ℹ️ [fixture/one#1] " + tokens,
                        ])
        self.assertFalse((self.home / ".local/state").exists())
        self.assertEqual(len(self.posts()), 12)

    def test_non_git_requires_qualified_issue_and_keeps_current_root(self):
        self.invoke("1", cwd=self.outside, expected=2)
        for cli in ("codex", "claude"):
            self.invoke(REPO + "#1", "--cli", cli, "--last", cwd=self.outside)
            self.assertEqual(self.launches()[-1]["cwd"], str(self.outside))
            self.assertEqual("--skip-git-repo-check" in self.launches()[-1]["args"], cli == "codex")

    def test_wrong_git_origin_does_not_fall_back_to_non_git(self):
        self.invoke("fixture/other#1", expected=2)
        self.assertEqual(self.launches(), [])

    def test_old_runner_records_are_neither_interpreted_nor_modified(self):
        directory = self.home / ".local/state/issue/runs"
        directory.mkdir(parents=True)
        path = directory / "unreadable-format.json"
        path.write_text("not JSON; running")
        self.invoke("1", "--last")
        self.assertEqual(path.read_text(), "not JSON; running")
        self.assertEqual(list((self.home / ".local/state/issue").rglob("*")), [directory, path])

    def test_issue_number_state_body_and_url_are_validated(self):
        for control in ({"number": 2}, {"state": "CLOSED"}, {"body": " "},
                        {"url": "https://github.com/fixture/other/issues/1"}):
            self.control(**control)
            self.invoke("1", expected=2)
        self.assertEqual(self.launches(), [])

    def test_issue_body_is_passed_verbatim_and_never_reloaded_for_launch(self):
        body = marked("区分B。必須追補：" + reference(2) + "\r\n#38コメント 7254549213",
                      "## 旧指示\n" + "\n".join(TECHNICAL_VALUES + SECRET_VALUES) + "\n"
                      + "長文の指示を渡す。\r\n" * 6000)
        self.assertGreater(len(body.encode()), 128 * 1024)
        self.control(body=body)
        for cli in ("codex", "claude"):
            before = len(self.calls())
            self.invoke("1", "--cli", cli)
            prompt = (self.base / "stdin.txt").read_bytes()
            self.assertEqual(prompt, body.encode() + ISSUE.REPORT_CONTRACT)
            self.assertEqual(prompt.count("【Issue Runnerへの最終報告】".encode()), 1)
            for required in ("U+200C", "UTF-8", "LFまたはCRLF", "秘密値",
                             "作業判定を変えない", "ISSUE_REPORT: ", *ISSUE.RESULTS):
                self.assertIn(required.encode(), ISSUE.REPORT_CONTRACT)
            calls = self.calls()[before:]
            self.assertEqual([row["args"][-1] for row in calls if row["args"][:2] == ["issue", "view"]],
                             ["number,body,state,url", "number,state,url"])
            self.assertEqual([row["args"][-1] for row in calls if row["args"][0] == "api"],
                             [f"repos/{REPO}/issues/comments/300"])

    def test_post_target_is_rechecked(self):
        for control in ({"post_state": "CLOSED"}, {"post_url": "https://github.com/fixture/other/issues/1"}):
            self.control(**control)
            self.invoke("1", expected=3)
            self.assertEqual(self.posts(), [])

    def test_no_comment_list_or_cli_version_probe(self):
        self.invoke("1")
        self.assertFalse(any("--paginate" in row["args"] or "--version" in row["args"] for row in self.calls()))

    def test_long_dated_model_identifiers_are_accepted(self):
        model = "claude-sonnet-4-5-20250929"
        self.assertGreaterEqual(len(model), 24)
        for cli in ("codex", "claude"):
            self.control(observed_model="claude-opus-4-1-20250805")
            self.invoke("1", "--cli", cli, "--model", model)
            self.assertIn(model, (self.base / "posted.txt").read_text())
        self.assertIn("claude-opus-4-1-20250805", (self.base / "posted.txt").read_text())

    def test_observed_secret_never_reaches_terminal_or_post_or_persistent_state(self):
        secret = "sk-ant-api" + "z" * 40
        self.control(observed_model=secret)
        out = self.invoke("1", "--cli", "claude")
        self.assertNotIn(secret, out)
        self.assertNotIn(secret, (self.base / "posted.txt").read_text())
        self.assertEqual(len(self.posts()), 1)
        self.assertFalse((self.home / ".local/state").exists())

    def test_claude_wrong_result_id_is_not_substituted_from_assistant(self):
        self.control(result_sid=OTHER)
        out = self.invoke("1", "--cli", "claude", expected=3)
        self.assertIn("start session ID mismatch", out)
        self.assertEqual(self.posts(), [])
        self.assertNotIn("Report body (full, safety checked", out)

    def test_end_event_failures_do_not_change_cli_failure_to_success(self):
        for cli in ("codex", "claude"):
            for anomaly in ("missing_terminal", "duplicate_terminal", "failed_event"):
                if cli == "claude" and anomaly in ("missing_terminal", "failed_event"):
                    continue
                with self.subTest(cli=cli, anomaly=anomaly):
                    self.control(**{anomaly: True})
                    before = len(self.posts())
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertIn("Process exit 0", out)
                    self.assertEqual(len(self.posts()), before + (anomaly == "failed_event"))
                    if anomaly == "failed_event":
                        self.assert_summary(out, "Failed", 3)
                        reason = "Process exit 0, turn failure reported (turn.failed)"
                        self.assertIn(reason, out)
                        self.assertIn(reason, (self.base / "posted.txt").read_text())

    def test_claude_missing_result_is_not_invented(self):
        self.control(missing_terminal=True)
        self.invoke("1", "--cli", "claude", expected=3)
        self.assertEqual(self.posts(), [])

    def test_missing_start_or_final_never_posts(self):
        for cli in ("codex", "claude"):
            for setting in (dict(missing_start=True), dict(bad_report=True, prose="")):
                self.control(**setting)
                out = self.invoke("1", "--cli", cli, expected=3)
                self.assertIn("Process exit 0", out)
        self.assertEqual(self.posts(), [])

    def test_safe_report_without_work_result_is_posted_by_both_clis(self):
        good = "ISSUE_REPORT: " + json.dumps(REPORT)
        cases = (
            "通常のMarkdown",
            "ISSUE_REPORT: {",
            "ISSUE_REPORT: {}",
            "ISSUE_REPORT: " + json.dumps(dict(schema_version=True, result="PASS")),
            "ISSUE_REPORT: " + json.dumps(dict(schema_version=1, result="OTHER")),
            good + "\n" + good,
            good + " " + json.dumps(REPORT),
        )
        for cli in ("codex", "claude"):
            for final in cases:
                with self.subTest(cli=cli, case=cases.index(final)):
                    self.control(bad_report=True, prose=final)
                    count = len(self.posts())
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertEqual(len(self.posts()), count + 1)
                    self.assertIn("Process exit 0", out)
                    self.assertIn("Report validation: invalid work result", out)
                    self.assertIn("GitHub report: posted and verified", out)
                    self.assertIn("Work result: undetermined", out)
                    self.assertIn("Finished: Runner | ❌ Failed (exit 3)", out)
                    self.assertTrue((self.base / "posted.txt").read_bytes().endswith(final.encode()))
        self.assertEqual(len(self.posts()), 2 * len(cases))

    def test_nonzero_exit_keeps_work_and_post_result_separate(self):
        self.control(exit_code=7)
        out = self.invoke("1", expected=3)
        self.assertIn("Process exit 7", out)
        self.assertIn("Work result: PASS", out)
        self.assertIn("GitHub report: posted and verified", out)

    def test_cli_and_post_failures_keep_both_reasons_and_exact_body(self):
        self.control(failed_event=True, post="lost", prose="一部完了の報告\n")
        self.write("report.json", {**REPORT, "result": "PARTIAL"})
        out = self.invoke("1", expected=3)
        before, summary, body, after = out.split(ISSUE.SUMMARY_RULE)
        self.assertIn("Started: Runner", before)
        self.assertIn("Finished: Runner | ⚠️ Unknown (exit 3)", summary)
        self.assertIn("Work result: PARTIAL", summary)
        self.assertIn("CLI execution: Codex / Process exit 0, turn failure reported", summary)
        self.assertIn("Reason: Posting: gh exit 1", summary)
        self.assertIn("check existing comments before resending", summary)
        self.assertEqual(body, "\n" + (self.base / "posted.txt").read_text() + "\n")
        self.assertEqual(after, "\n")
        self.assertEqual(len(self.posts()), 1)

    def test_standard_cli_failure_never_falls_back_or_retries(self):
        self.control(cli_fail=True)
        self.invoke("1", "--last", expected=3)
        self.assertEqual(len(self.launches()), 1)
        self.assertEqual(self.posts(), [])

    def test_post_states_and_precise_readback_without_retry(self):
        for control, expected in (("reject", "rejected"), ("lost", "outcome unknown"),
                                  ("readback_fail", "outcome unknown"), ("wrong_id", "outcome unknown"),
                                  ("wrong_body", "outcome unknown"), ("nonzero_receipt", "posted and verified"),
                                  ("receipt_fragment", "outcome unknown")):
            with self.subTest(control=control):
                before = len(self.posts())
                self.control(post=control)
                out = self.invoke("1", expected=0 if expected == "posted and verified" else 3)
                self.assertIn("GitHub report: " + expected, out)
                result = {"rejected": "❌ Rejected", "outcome unknown": "⚠️ Unknown",
                          "posted and verified": "✅ Completed"}[expected]
                self.assertIn("Finished: Runner | " + result, out)
                self.assertEqual(len(self.posts()), before + 1)
                if control in ("lost", "readback_fail"):
                    self.assertIn("gh exit 1 (nonzero)", out)
                    self.assertIn("stderr empty", out)
                if expected == "posted and verified":
                    self.assertIn("GitHub report: posted and verified " + reference(identifier=300), out)
                    self.assertNotIn("Report body (full, safety checked", out)
                else:
                    self.assertNotIn("GitHub report: posted and verified", out)
                    self.assertIn("Report body (full, safety checked", out)
                    self.assertIn("実施内容\nISSUE_REPORT: ", out)
                    self.assertEqual("Check: " + reference(identifier=300) in out,
                                     control in ("readback_fail", "wrong_id", "wrong_body"))
        self.assertFalse(any("--paginate" in row["args"] for row in self.calls()))

    def test_long_post_rejection_or_missing_receipt_preserves_report_without_retry(self):
        prose = "日本語の実施記録です。\n" * 1000
        final = prose + "ISSUE_REPORT: " + json.dumps(REPORT, ensure_ascii=False)
        for post, status in (("too_long", "rejected"), ("lost", "outcome unknown")):
            with self.subTest(post=post):
                before = len(self.calls())
                self.control(prose=prose, post=post)
                out = self.invoke("1", expected=3)
                calls = self.calls()[before:]
                self.assertEqual(sum(row["tool"] == "codex" for row in calls), 1)
                self.assertEqual(sum(row["args"][:2] == ["issue", "comment"] for row in calls), 1)
                self.assertFalse(any(row["args"][0] == "api" for row in calls))
                body = (self.base / "posted.txt").read_bytes()
                self.assertTrue(body.endswith(final.encode()))
                self.assertTrue(out.endswith("Report body (full, safety checked; " + status + ")\n" + ISSUE.SUMMARY_RULE + "\n" + body.decode()
                                             + "\n" + ISSUE.SUMMARY_RULE + "\n"))
                self.assertNotIn("CLI execution: ", out)
                self.assertIn("Work result: PASS", out)
                self.assertIn("GitHub report: " + status, out)
                self.assertIn("gh exit 1 (nonzero)", out)
                self.assertIn("Check: ", out)
                if post == "too_long":
                    self.assertIn("Body is too long (HTTP 422)", out)
                else:
                    self.assertIn("check existing comments before resending", out)

    def test_transient_report_readback_recovers_both_clis_without_restarting_or_reposting(self):
        self.write('report.json',{**REPORT,'result':'PARTIAL'})
        for cli,failures in (('codex',1),('claude',2)):
            with self.subTest(cli=cli):
                self.control(readback_failures=failures)
                before=len(self.calls());out=self.invoke('1','--cli',cli)
                calls=self.calls()[before:]
                reads=[row for row in calls if row['tool']=='gh' and row['args'][0]=='api']
                self.assertIn('Work result: PARTIAL',out)
                self.assertIn('GitHub report: posted and verified',out)
                self.assertEqual(sum(row['tool']==cli for row in calls),1)
                self.assertEqual(sum(row['args'][:2]==['issue','comment'] for row in calls),1)
                self.assertEqual(len(reads),failures+1)
                self.assertTrue(all(row['args'][-1]==f'repos/{REPO}/issues/comments/300' for row in reads))
                final='実施内容\nISSUE_REPORT: '+json.dumps({**REPORT,'result':'PARTIAL'},ensure_ascii=False)
                self.assertTrue((self.base/'posted.txt').read_bytes().endswith(final.encode()))

    def test_exhausted_readback_keeps_unknown_without_reposting_or_restarting(self):
        self.control(readback_failures=3)
        out=self.invoke('1',expected=3)
        self.assertIn('GitHub report: outcome unknown',out)
        self.assertIn('Reason: Readback:',out)
        self.assertEqual(len(self.posts()),1);self.assertEqual(len(self.launches()),1)
        reads=[row for row in self.calls() if row['tool']=='gh' and row['args'][0]=='api']
        self.assertEqual(len(reads),3)
        self.assertIn('Report body (full, safety checked; outcome unknown)',out)

    def test_gh_errors_identify_stage_and_never_echo_stdout_or_retry(self):
        for stage, label, posting in (("fetch", "Issue fetch", "not sent"),
                                      ("precheck", "Destination recheck", "not sent"),
                                      ("send", "Posting", "outcome unknown"),
                                      ("readback", "Readback", "outcome unknown")):
            for code in (7, 0):
                with self.subTest(stage=stage, code=code):
                    self.control(gh_stage=stage, gh_code=code, gh_stderr="gh: 接続先を確認" if code else "")
                    posts, launches = len(self.posts()), len(self.launches())
                    out = self.invoke("1", expected=2 if stage == "fetch" else 3)
                    self.assertIn("Reason: " + label + ":", out)
                    self.assertIn(f"gh exit {code}", out)
                    self.assertIn("gh: 接続先を確認" if code else "Invalid response", out)
                    if not code:
                        self.assertIn("stderr empty", out)
                    self.assertIn("GitHub report: " + posting, out)
                    self.assertNotIn("stdout fixture must stay private", out)
                    self.assertEqual(len(self.posts()) - posts, int(stage in ("send", "readback")))
                    self.assertEqual(len(self.launches()) - launches, int(stage != "fetch"))

    def test_gh_fetch_checks_complete_stderr_before_display(self):
        for value in ('gh: ' + 'a'*410 + ' 引用 `"` {"token":"$FIXTURE_REF"}',
                      "gh: fixture head\npass\nword=fixtureTail", "gh: fixture\x1b[31m",
                      "gh: fixture ISSUE_REPORT: {}", "gh: GH_CONFIG_DIR=fixture"):
            with self.subTest(stderr=value):
                self.control(gh_stage="fetch", gh_code=6, gh_stderr=value)
                out = self.invoke("1", expected=2)
                self.assertIn("gh exit 6", out)
                self.assertIn(ISSUE.HIDDEN_LINE, out)
                for fragment in ("fixture", "$FIXTURE_REF", "aaaa", "stdout fixture"):
                    self.assertNotIn(fragment, out.split("Issue fetch:", 1)[1].splitlines()[0])
        self.assertFalse(self.launches() or self.posts())

    def test_identical_reports_from_separate_invocations_are_not_rejected(self):
        self.invoke("1")
        self.invoke("1")
        self.assertEqual(len(self.posts()), 2)

    def test_work_failure_does_not_become_cli_failure(self):
        for result, label in (("FAIL", "FAIL"), ("PARTIAL", "PARTIAL"),
                              ("未受入", "NOT ACCEPTED"), ("UNKNOWN", "UNKNOWN (agent report)")):
            with self.subTest(result=result):
                self.write("report.json", {**REPORT, "result": result})
                out = self.invoke("1")
                self.assertIn("Work result: " + label + "\n🔗 ✅ [fixture/one#1] GitHub report: posted and verified", out)
                self.assert_summary(out, "Completed")

    def test_model_effort_and_native_argument_boundaries(self):
        out = self.invoke("1", "--model", "gpt-6.2-sol", "--effort", "high", "--color=never")
        self.assertNotIn("gpt-6.2-sol", out)
        self.assertIn("- Requested model: gpt-6.2-sol", (self.base / "posted.txt").read_text())
        args = self.launches()[-1]["args"]
        self.assertIn('model_reasoning_effort="high"', args)
        self.assertIn("--color=never", args)
        self.invoke("1", "--cli", "claude", "--", "--name", "案 A")
        self.assertEqual(self.launches()[-1]["args"][-2:], ["--name", "案 A"])

    def test_unknown_argument_is_rejected_without_fetch_or_launch(self):
        for tz, label, offset in (("Asia/Tokyo", "JST", "+09:00"), ("UTC", "UTC", "+00:00")):
            with self.subTest(tz=tz):
                self.env["TZ"] = tz
                before = int(time.time())
                out = self.invoke("1", "--not-a-runner-option", expected=2)
                self.assert_summary(out, "Not started", 2)
                stamp = out.split("🔗 ℹ️ [unresolved] Time: ", 1)[1].split(" (elapsed", 1)[0]
                local, zone = stamp.rsplit(" ", 1)
                self.assertEqual(zone, label)
                timestamp = datetime.strptime(local + offset, "%Y/%m/%d %H:%M:%S%z").timestamp()
                self.assertLessEqual(before, timestamp)
                self.assertLessEqual(timestamp, time.time())
                self.assertIn("[unresolved]", out)
                self.assertIn("Argument validation", out)
                self.assertIn("Session: not started", out)
                self.assertIn("Work result: not run", out)
                self.assertNotIn("報告コメント", out)
        self.assertEqual(self.calls(), [])

    def test_temporary_files_are_removed_after_success_and_failure(self):
        temporary = self.base / "tmp"
        temporary.mkdir()
        self.env["TMPDIR"] = str(temporary)
        self.invoke("1")
        self.assertEqual(list(temporary.iterdir()), [])
        self.control(result_sid=OTHER)
        self.invoke("1", "--cli", "claude", expected=3)
        self.assertEqual(list(temporary.iterdir()), [])

    def test_sigterm_stops_own_child_and_cleans_temporary_files(self):
        self.check_signal_cleanup(signal.SIGTERM)

    def test_sighup_stops_own_child_and_cleans_temporary_files(self):
        self.check_signal_cleanup(signal.SIGHUP)

    def check_signal_cleanup(self, signum):
        temporary = self.base / "tmp"
        temporary.mkdir()
        self.env["TMPDIR"] = str(temporary)
        self.control(pause=True)
        proc = subprocess.Popen([sys.executable, "-B", str(SCRIPT), "1", "--no-accept-updates"], cwd=self.root,
                                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(150):
                started = self.base / "started"
                if started.exists() and started.stat().st_size:
                    break
                time.sleep(0.02)
            child_pid = int(started.read_text())
            proc.send_signal(signum)
            self.assertEqual(proc.wait(timeout=8), 130)
            out, error = proc.communicate(timeout=8)
            self.assertEqual(proc.returncode, 130, out + error)
            self.assert_summary(out, "Interrupted", 130)
            self.assertEqual(list(temporary.iterdir()), [])
            self.assertEqual(self.posts(), [])
            with self.assertRaises(ProcessLookupError):
                os.kill(child_pid, 0)
        finally:
            if started.exists() and started.stat().st_size:
                try:
                    os.kill(int(started.read_text()), signal.SIGTERM)
                except ProcessLookupError:
                    pass
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=8)

    def test_event_with_different_session_cannot_publish_codex_final_file(self):
        self.control(wrong_event_id=True)
        self.invoke("1", expected=3)
        self.assertEqual(self.posts(), [])

    def test_secret_model_and_effort_are_delegated_but_not_published(self):
        secret = "ghp_" + "z" * 40
        for cli in ("codex", "claude"):
            out = self.invoke("1", "--cli", cli, "--model", secret, "--effort", secret)
            self.assertTrue(any(secret in arg for arg in self.launches()[-1]["args"]))
            self.assertNotIn(secret, out)
            self.assertNotIn(secret, (self.base / "posted.txt").read_text())

    def test_invalid_resume_does_not_fetch_or_launch_either_cli(self):
        for cli in ("codex", "claude"):
            for value in ("", " ", "invalid"):
                with self.subTest(cli=cli, value=value):
                    self.invoke("1", "--cli", cli, "--resume=" + value, expected=2)
        self.assertEqual(self.calls(), [])

    def test_explicit_resume_rejects_different_start_for_both_clis(self):
        self.control(start_sid=SID)
        for cli in ("codex", "claude"):
            out = self.invoke("1", "--cli", cli, "--resume", OTHER, expected=3)
            self.assertIn("start session ID mismatch", out)
            self.assertIn(OTHER, self.launches()[-1]["args"])
        self.assertEqual(len(self.launches()), 2)
        self.assertEqual(self.posts(), [])

    def test_normal_execution_ignores_symlink_and_locked_install_directory(self):
        installed = self.home / ".local/bin"
        relocated = self.home / "placement"
        installed.rename(relocated)
        installed.symlink_to(relocated, target_is_directory=True)
        fd = os.open(relocated, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for cli in ("codex", "claude"):
                self.invoke("1", "--cli", cli)
        finally:
            os.close(fd)
        self.assertEqual(len(self.posts()), 2)

    def test_git_subdirectory_and_distinct_push_url_keep_fetch_target(self):
        config = self.root / ".git/config"
        with config.open("a") as handle:
            handle.write("\tpushurl = git@github.com:fixture/other.git\n")
        cwd = self.root / "subdirectory"
        cwd.mkdir()
        self.invoke("1", cwd=cwd)
        self.assertEqual(self.launches()[-1]["cwd"], str(cwd))
        self.assertEqual(self.posts()[0]["args"][4], "github.com/" + REPO)

    def test_model_alias_and_length_boundary_reach_both_cli_and_publication(self):
        for cli, model in (("claude", "sonnet[1m]"), ("codex", "x" * 200)):
            with self.subTest(cli=cli):
                self.control(observed_model=model)
                self.invoke("1", "--cli", cli, "--model", model)
                self.assertIn(model, self.launches()[-1]["args"])
                self.assertIn(model, (self.base / "posted.txt").read_text())

    def test_cli_value_structure_is_checked_and_meaning_is_delegated(self):
        for cli in ("codex", "claude"):
            native = "--name" if cli == "claude" else "--color"
            for flag, value in (("--model", ""), ("--model", "-injected"), ("--model", "x" * 201),
                                ("--model", "model\nforged"), ("--effort", ""), (native, "名前\x1b[31m")):
                with self.subTest(cli=cli, flag=flag, value=value):
                    self.invoke("1", "--cli", cli, flag + "=" + value, expected=2)
        self.assertEqual(self.calls(), [])
        for cli in ("codex", "claude"):
            self.invoke("1", "--cli", cli, "--model", "モデル[other]", "--effort", "custom:level")
            args = self.launches()[-1]["args"]
            self.assertIn("モデル[other]", args)
            self.assertTrue(any("custom:level" in arg for arg in args))

    def test_cli_error_details_reach_progress_and_failure_summary_only(self):
        for cli, events, terminal, code, details in (
            ("codex", [{"type": "item.completed", "item": {"type": "error", "message": "再開モデルを変更"}},
                       {"type": "turn.started"}], {}, 0, ["再開モデルを変更"]),
            ("codex", [{"type": "error", "message": "接続が切れました"}],
             {"type": "turn.failed", "error": {"message": "応答待ちの期限超過"}}, 3,
             ["接続が切れました", "応答待ちの期限超過"]),
            ("claude", [{"type": "system", "subtype": "api_retry", "error_status": 503, "error": "server_error"},
                        {"type": "assistant", "error": "authentication_failed",
                         "message": {"content": [{"type": "text", "text": "ログイン期限切れ"}]}}],
             {"is_error": True, "subtype": "error_during_execution", "errors": ["取得できません", "再試行終了"]},
             3, ["server_error", "HTTP 503", "ログイン期限切れ", "取得できません", "再試行終了"]),
        ):
            with self.subTest(cli=cli, code=code):
                self.control(events=events, terminal=terminal)
                out = self.invoke("1", "--cli", cli, expected=code)
                progress, summary, _ = out.split(ISSUE.SUMMARY_RULE)
                posted = (self.base / "posted.txt").read_text()
                for detail in details:
                    self.assertIn(detail, progress)
                    self.assertEqual(detail in summary, code != 0)
                    self.assertNotIn(detail, posted)
                if code == 0:
                    self.assertLess(progress.index(details[0]), progress.index("Started: Codex turn"))
                self.assertIn("posted and verified", summary)

    def test_native_capacity_stops_before_report_and_keeps_session(self):
        for cli, event in (
            ("codex", dict(type="error", message="Reconnecting... 1/5 / Selected model is at capacity. Please try a different model.")),
            ("claude", dict(type="system", subtype="api_retry", session_id=SID, error="overloaded", error_status=529)),
        ):
            with self.subTest(cli=cli):
                self.control(events=[event])
                text = self.invoke("1", "--cli", cli, expected=3)
                self.assertIn("Model capacity unavailable", text)
                self.assertIn(SID, text)
                self.assertIn("GitHub report: not sent", text)
                self.assertFalse(self.posts())

    def test_tool_and_api_failures_show_cli_reasons_without_changing_outcome(self):
        for cli, events, expected in (
            ("codex", [
                {"type": "item.completed", "item": {"type": "mcp_tool_call", "status": "failed",
                                                    "error": {"message": "tool unavailable", "input": "非公開引数"}}},
                {"type": "item.completed", "item": {"type": "command_execution", "exit_code": 9,
                                                    "aggregated_output": "file unavailable"}},
                {"type": "item.completed", "item": {"type": "file_change", "status": "failed",
                                                    "changes": [{"path": "src/file"}], "message": "edit conflict"}},
            ], ["tool unavailable", "file unavailable", "src/file", "edit conflict"]),
            ("claude", [
                {"type": "error", "error": {"message": "API unavailable", "request": "非公開引数"}},
                {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour"}},
                {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True,
                    "content": [{"type": "text", "text": "path not found"}]}]}},
            ], ["API unavailable", "five_hour", "path not found"]),
        ):
            with self.subTest(cli=cli):
                self.control(events=events)
                out = self.invoke("1", "--cli", cli)
                progress, summary, _ = out.split(ISSUE.SUMMARY_RULE)
                self.assertIn("Finished: Runner | ✅ Completed (exit 0)", summary)
                self.assertNotIn("非公開引数", out)
                for detail in expected:
                    self.assertIn(detail, progress)
                    self.assertNotIn(detail, summary)

    def test_claude_failure_without_final_shows_reason_and_never_posts(self):
        for subtype in ("error_during_execution", "success"):
            with self.subTest(subtype=subtype):
                self.control(terminal={"subtype": subtype, "is_error": True, "result": None,
                                       "errors": ["configuration file is invalid"]})
                out = self.invoke("1", "--cli", "claude", expected=3)
                progress, summary, _ = out.split(ISSUE.SUMMARY_RULE)
                for part in (progress, summary):
                    self.assertIn("configuration file is invalid", part)
                    self.assertIn(f"subtype={subtype}, is_error=true", part)
                    self.assertNotIn("❌ Failed: success", part)
                self.assertEqual(self.posts(), [])

    def test_claude_native_path_keeps_child_messages_out_of_parent_report(self):
        events=[dict(type="tool_progress",session_id=OTHER,parent_tool_use_id="toolu_child",tool_use_id="toolu_bash",tool_name="Bash",elapsed_time_seconds=30),
                dict(type="user",session_id=OTHER,parent_tool_use_id="toolu_child",isReplay=True,
                     message=dict(role="user",content="child private prompt")),
                dict(type="assistant",session_id=OTHER,parent_tool_use_id="toolu_child",
                     message=dict(role="assistant",content=[dict(type="text",text="child private report")])),
                dict(type="rate_limit_event",session_id=SID,rate_limit_info=dict(status="allowed",rateLimitType="seven_day",utilization=.9,resetsAt=2000000000))]
        self.control(events=events)
        text=self.invoke("1","--cli","claude")
        self.assertNotIn("child private",text+(self.base/"posted.txt").read_text())
        self.assertIn("7d / 10% remaining",text)
        self.assertEqual(len(self.posts()),1)

    def test_cli_stderr_reports_safe_reasons_without_dumping_logs(self):
        for cli in ("codex", "claude"):
            for rc, value, shown in (
                (7, "model unavailable", "model unavailable"),
                (0, "2026-12-01T01:02:03.004Z WARN client: 接続を再試行", "接続を再試行"),
                (7, "warning: pass\nerror: word=fixtureTail", ISSUE.HIDDEN_LINE),
                (0, 'warning: {"error":{"message":"モデル変更"},"trace":"非公開の入力"}', "モデル変更"),
                (7, 'error: HTTP 403 {"error":{"message":"投稿不可"},"request":"非公開の入力"}', "投稿不可"),
                (7, 'warning: {"error":{"message":"pass"}}\nerror: {"message":"word=fixtureTail"}',
                 ISSUE.HIDDEN_LINE),
            ):
                with self.subTest(cli=cli, rc=rc, shown=shown):
                    self.control(cli_stderr=value, exit_code=rc)
                    out = self.invoke("1", "--cli", cli, expected=3 if rc else 0)
                    self.assertIn(shown, out)
                    self.assertNotIn("非公開の入力", out)
                    self.assertNotIn("fixtureTail", out)

    def test_diagnostics_and_progress_hide_known_signatures(self):
        signature = "ghp_" + "X" * 40
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                self.control(progress="前段 " + signature + " \x1b 後段", exit_code=7)
                out = self.invoke("1", "--cli", cli, expected=3)
                self.assertNotIn(signature, out)
                self.assertNotIn("X" * 24, out)
                self.assertNotIn("\x1b", out)
                self.assertNotIn("非JSON", out)
                self.assertNotIn("前段", out)
                self.assertNotIn("後段", out)
                self.assertIn(ISSUE.HIDDEN_LINE, out)
                self.assertIn("試験成功" if cli == "codex" else "Started: Claude Code session", out)

    def test_punctuated_credentials_hide_whole_output_and_refuse_publication(self):
        value = "合成前段 password=fixtureHead!mark:fixtureTail 合成後段"
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                self.control(progress=value, prose=value + "\n", observed_model=value)
                out = self.invoke("1", "--cli", cli, "--model", value, expected=3)
                self.assertIn(ISSUE.HIDDEN_LINE, out)
                self.assertIn("GitHub report: not sent", out)
                self.assertNotIn("観測モデル ：", out)
                self.assertNotIn("モデル指定 ", out)
                for part in ("合成前段", "fixtureHead", "fixtureTail", "合成後段"):
                    self.assertNotIn(part, out)
        self.assertFalse(self.posts())

    def test_typed_null_round_trip_and_credential_strings(self):
        nested = [{"任意": {"access_token": None}}, {"token": None}]
        markdown = "```json\n" + json.dumps(nested, ensure_ascii=False, indent=2) + "\n```\n"
        shell = '設定例\n```sh\napi_key="$RUNTIME_KEY"\n```\n'
        final = shell + markdown + "ISSUE_REPORT: " + json.dumps({**REPORT, "任意": nested}, ensure_ascii=False)
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                self.control(bad_report=True, prose=final)
                before = len(self.calls())
                out = self.invoke("1", "--cli", cli)
                self.assertIn("GitHub report: posted and verified", out)
                calls = self.calls()[before:]
                self.assertEqual(sum(r["args"][:2] == ["issue", "comment"] for r in calls), 1)
                self.assertEqual(sum(r["args"][:1] == ["api"] for r in calls), 1)
                self.assertTrue((self.base / "posted.txt").read_bytes().endswith(final.encode()))
                count = len(self.posts())
                for field in ({"token": "null"}, {"任意": [{"password": "fake!tail"}]},
                              {"入れ子": [{"api_key": "$RUNTIME_KEY"}]}):
                    unsafe = markdown + "ISSUE_REPORT: " + json.dumps({**REPORT, "detail": field})
                    self.control(bad_report=True, prose=unsafe, progress=json.dumps(field))
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertIn("GitHub report: not sent", out)
                    self.assertNotIn(json.dumps(field), out)
                    self.assertNotIn("fake!tail", out)
                    self.assertNotIn("$RUNTIME_KEY", out)
                self.assertEqual(len(self.posts()), count)

    def test_inline_json_after_prose_quote_in_progress_and_publication(self):
        prefix = '引用符 `"` の後の例 '
        for cli in ("codex", "claude"):
            for hidden, literal in ((True, '"$FIXTURE_REF"'), (False, 'null')):
                sample = prefix + r'{"\u0074oken":' + literal + '}'
                final = sample + "\nISSUE_REPORT: " + json.dumps(REPORT)
                with self.subTest(cli=cli, hidden=hidden):
                    self.control(bad_report=True, prose=final, progress=sample)
                    before = len(self.calls())
                    out = self.invoke("1", "--cli", cli, expected=3 if hidden else 0)
                    calls = [r["args"] for r in self.calls()[before:]]
                    self.assertEqual(sum(a[:2] == ["issue", "comment"] for a in calls), int(not hidden))
                    self.assertEqual(sum(a[:1] == ["api"] for a in calls), int(not hidden))
                    if hidden:
                        self.assertIn(ISSUE.HIDDEN_LINE, out)
                        self.assertNotIn("$FIXTURE_REF", out)
                        self.assertNotIn(prefix, out)
                    else:
                        self.assertIn(sample, out)
                        self.assertIn("GitHub report: posted and verified", out)
                        self.assertTrue((self.base / "posted.txt").read_bytes().endswith(final.encode()))

    def test_ambiguous_termination_does_not_publish_either_cli(self):
        for cli in ("codex", "claude"):
            for case in ("duplicate_terminal", "contradictory_terminal", "missing_terminal", "malformed_event",
                         "oversize", "oversize_eof"):
                with self.subTest(cli=cli, case=case):
                    self.control(**({"oversize": True, "oversize_eof": True} if case == "oversize_eof"
                                    else {case: True}))
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertIn("Work result: undetermined", out)
                    self.assertIn("Process exit 0", out)
                    self.assertIn("GitHub report: not sent", out)
                    self.assertNotIn("Report body (full, safety checked", out)
        self.assertEqual(self.posts(), [])

    def test_claude_result_missing_id_or_body_cannot_use_assistant_message(self):
        for case in ("missing_result_id", "bad_result"):
            self.control(**{case: True})
            out = self.invoke("1", "--cli", "claude", expected=3)
            self.assertIn("GitHub report: not sent", out)
        self.assertEqual(self.posts(), [])

    def test_secret_after_long_report_text_is_refused_without_disclosure(self):
        prose = "日本語の実施記録です。\n" * 1000
        escaped_secret = r"\u0067" + SECRET_VALUES[5][1:]
        raw = json.dumps({**REPORT, "evidence": [{"detail": prose}]}, ensure_ascii=False)
        raw = raw[:-1] + ',"note":"' + escaped_secret + '"}'
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                self.control(raw_report=raw)
                out = self.invoke("1", "--cli", cli, expected=3)
                self.assertIn("Secret detected", out)
                self.assertIn("GitHub report: not sent", out)
                self.assertNotIn("ISSUE_REPORT:", out)
                self.assertNotIn(escaped_secret, out)
        self.assertEqual(self.posts(), [])

    def test_whole_markdown_is_posted_and_read_back_once_by_both_clis(self):
        sha = hashlib.sha256(b"fixture").hexdigest()
        name = "formal_dashboard_operations.py"
        path = "/tmp/fixture/" + name
        distribution = (SCRIPT.parent / "README.md").read_text().split("```sh", 1)[1].split("```", 1)[0]
        prose = (
            "# 合成の技術報告\r\n\r\n"
            + "\r\n".join(TECHNICAL_VALUES) + "\r\n\r\n"
            "| ファイル | SHA256 |\r\n| --- | --- |\r\n"
            f"| `{path}` | `{sha}` |\r\n\r\n"
            f"標準CLIセッションID: `{SID}`\r\n\r\n"
            f"```sh\r\nscript_sha256='{sha}'\r\n"
            f"printf '%s  %s\\n' \"$script_sha256\" '{path}' | sha256sum -c\r\n"
            "sha256sum ./issue\r\n"
            "```\r\n\r\n"
            f"```sh{distribution}```\n\n")
        suffix = "\r\n\r\n"
        report = {**REPORT, "evidence": [{"name": name, "path": path}],
                  "deliverables": [{"detail": TECHNICAL_VALUES[0]}],
                  "verification": {"notes": [TECHNICAL_VALUES[1], path, sha, SID, TECHNICAL_VALUES[-1]]}}
        self.write("report.json", report)
        raw = json.dumps(report, ensure_ascii=False)
        self.control(prose=prose, suffix=suffix)
        for cli in ("codex", "claude"):
            before = len(self.calls())
            out = self.invoke("1", "--cli", cli, "--model", "fixture-model", "--effort", "high")
            body = (self.base / "posted.txt").read_bytes().decode()
            self.assertTrue(body.endswith(prose + "ISSUE_REPORT: " + raw + suffix))
            self.assertEqual(body.count("ISSUE_REPORT:"), 1)
            self.assertNotIn("全体結果\n", body)
            self.assertNotIn(prose.splitlines()[0], out)
            self.assertNotIn(sha, out)
            self.assert_summary(out, "Completed")
            self.assertIn("[fixture/one#1]", out)
            summary = "\n".join(line for line in out.splitlines() if "] Tokens: " not in line)
            self.assertNotIn("fixture-model", summary)
            self.assertIn(f"Session: {ISSUE.LABELS[cli]} / {SID}", out)
            self.assertIn("GitHub report: posted and verified " + reference(identifier=300), out)
            self.assertIn(" (elapsed ", out)
            self.assertNotIn("観測モデル", out)
            calls = self.calls()[before:]
            self.assertEqual(sum(row["args"][:2] == ["issue", "comment"] for row in calls), 1)
            self.assertEqual(sum(row["args"][-1] == f"repos/{REPO}/issues/comments/300" for row in calls), 1)

    def test_unsafe_full_response_is_not_sent_or_echoed_by_either_cli(self):
        sha = hashlib.sha256(b"credential fixture").hexdigest()
        name = "test_collector_owner_ledger_registration.py"
        for cli in ("codex", "claude"):
            for prose, hidden, reason in (
                (f"export API_TOKEN='{sha}'\n", sha, "Secret detected"),
                (f'```json\n{{"password": "{name}"}}\n```\n', name, "Secret detected"),
                (f"--api-key '{name}'\n", name, "Secret detected"),
                (f"https://git:{OTHER}@example.invalid/\n", OTHER, "Secret detected"),
                (f'API_TOKEN_SHA256="{sha}"\n', sha, "Secret detected"),
                (f"Authorization: Bearer {OTHER}\n", OTHER, "Secret detected"),
                ("-----BEGIN PRIVATE KEY-----\n合成内容\n", "合成内容", "Secret detected"),
            ):
                with self.subTest(cli=cli, reason=reason):
                    self.control(prose=prose)
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertIn(reason, out)
                    self.assert_summary(out, "Failed", 3)
                    self.assertIn("hidden because safety validation did not pass", out)
                    self.assertIn(f"Session: {ISSUE.LABELS[cli]} / {SID}", out)
                    self.assertIn("GitHub report: not sent", out)
                    self.assertIn("Process exit 0", out)
                    self.assertIn("Report validation: rejected by safety check", out)
                    self.assertNotIn("Report body (full, safety checked", out)
                    self.assertNotIn(prose.strip(), out)
                    self.assertNotIn(hidden, out)
        self.assertEqual(self.posts(), [])

    def test_report_controls_post_original_and_warn_without_terminal_body(self):
        prefix = "\r\n" * 32 + "日" * 418 + "💡e\u0301\ts"
        for cli in ("codex", "claude"):
            for prose, extra, expected in (
                (prefix + "\u200c非公開断片\n", {}, "report text at line 33, character 424"),
                ("非公開断片\n", {"非公開項目": ["日\n💡\u200c"]}, "decoded JSON string at line 2, character 2"),
                ("\n"*81+"日"*366+"\u200b非公開断片\u200b\n", {}, "report text at line 82, character 367"),
            ):
                with self.subTest(cli=cli, decoded=bool(extra)):
                    self.control(prose=prose, escape_events=cli == "claude",
                                 raw_report=json.dumps({**REPORT, "result": "PARTIAL", **extra}))
                    before = len(self.calls())
                    out = self.invoke("1", "--cli", cli)
                    self.assertEqual([row["tool"] for row in self.calls()[before:]], ["gh", cli,"gh","gh","gh"])
                    self.assertIn("Report text warning:",out)
                    self.assertIn("U+200B, category Cf, count 2" if "\u200b" in prose else "U+200C, category Cf, count 1", out)
                    self.assertIn(expected, out)
                    if extra:
                        self.assertIn("structured report string #5", out)
                    self.assertIn("PARTIAL", out)
                    self.assertIn("GitHub report: posted and verified", out)
                    expected_final=prose+"ISSUE_REPORT: "+json.dumps({**REPORT,"result":"PARTIAL",**extra})
                    self.assertTrue((self.base/"posted.txt").read_bytes().endswith(expected_final.encode()))
                    for private in ("非公開断片", "非公開項目", "\u200c", "ISSUE_REPORT:"):
                        self.assertNotIn(private, out)

    def test_control_report_post_failure_never_echoes_original_or_retries(self):
        final="非公開の報告\u200b\x1b[31m\x00\nISSUE_REPORT: "+json.dumps(REPORT)
        for cli in ("codex","claude"):
            for post in ("reject","lost","wrong_body"):
                with self.subTest(cli=cli,post=post):
                    self.control(bad_report=True,prose=final,post=post)
                    (self.base/"posted.txt").unlink(missing_ok=True)
                    before=len(self.calls())
                    out=self.invoke("1","--cli",cli,expected=3)
                    calls=self.calls()[before:]
                    self.assertEqual(sum(c["args"][:2]==["issue","comment"] for c in calls),1)
                    if post=="reject":
                        self.assertFalse((self.base/"posted.txt").exists())
                    else:
                        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
                    self.assertIn("Report body: hidden on terminal",out)
                    self.assertIn("Original: open "+("codex resume" if cli=="codex" else "claude --resume"),out)
                    self.assertNotIn("Report body (full, safety checked",out)
                    self.assertNotIn("非公開の報告",out)
                    for char in ("\u200b","\x1b","\x00"):self.assertNotIn(char,out)

    def test_invalid_transport_diagnostics_do_not_expose_or_retry(self):
        for cli in ("codex", "claude"):
            for setting, reason in (("invalid_utf8_event", "native CLI event UTF-8"),
                                    ("malformed_event", "native CLI event JSON")):
                self.control(**{setting: True})
                out = self.invoke("1", "--cli", cli, expected=3)
                self.assertIn(reason, out)
                self.assertNotIn("private", out)
                self.assertIn("GitHub report: not sent", out)
        self.control(invalid_utf8_final=True)
        out = self.invoke("1", expected=3)
        self.assertIn("Final response read", out)
        self.assertIn("Invalid UTF-8 text", out)
        self.assertNotIn("private", out)
        self.control(terminal={"result": "private\ud800"}, escape_events=True)
        out = self.invoke("1", "--cli", "claude", expected=3)
        self.assertIn("U+D800, category Cs", out)
        self.assertNotIn("private", out)
        self.assertEqual(len(self.launches()), 6)
        self.control(body="private\n日\ud800", escape_events=True)
        out = self.invoke("1", expected=2)
        self.assertIn("U+D800, category Cs, count 1, first in Issue body at line 2, character 2", out)
        self.assertNotIn("private", out)
        self.assertEqual(len(self.launches()), 6)
        self.assertFalse(self.posts())

    def test_nested_or_invalid_json_cannot_send_secrets(self):
        escaped = r"\u0067" + SECRET_VALUES[5][1:]
        cases = (
            'ISSUE_REPORT: {"result":"PASS","schema_version":1,"任意":[{"任意":["' + escaped + '"]}]}',
            'ISSUE_REPORT: {"任意":{"' + escaped + '":"値"}}',
            'ISSUE_REPORT: {"result":"PASS","schema_version":1,"x":"' + escaped + '","x":"上書き"}',
            'ISSUE_REPORT: {"evidence":{"\\u0070assword":"' + FINGERPRINT + '"}}',
            'ISSUE_REPORT: {"未閉鎖": "' + escaped + '"',
            'ISSUE_REPORT: {"未閉鎖": ' + SECRET_VALUES[5],
            "前段\n" + ' ```json\n{"任意":"' + escaped + '"}\n```',
        )
        for cli in ("codex", "claude"):
            for index, final in enumerate(cases):
                with self.subTest(cli=cli, case=index):
                    self.control(bad_report=True, prose=final)
                    out = self.invoke("1", "--cli", cli, expected=3)
                    self.assertIn("Secret detected", out)
                    self.assertIn("GitHub report: not sent", out)
                    self.assertIn("saved conversation for this native CLI run", out)
                    self.assertNotIn(SECRET_VALUES[5], out)
                    self.assertNotIn(escaped, out)
                    self.assertNotIn(FINGERPRINT, out)
                    self.assertNotIn("Report body (full, safety checked", out)
                    self.assert_summary(out, "Failed", 3)
        self.assertEqual(self.posts(), [])
        self.assertFalse((self.base / "posted.txt").exists())

    def test_legacy_json_only_report_still_posts_and_reads_back(self):
        self.control(prose="")
        out = self.invoke("1")
        body = (self.base / "posted.txt").read_bytes().decode()
        self.assertTrue(body.endswith("ISSUE_REPORT: " + json.dumps(REPORT, ensure_ascii=False)))
        self.assertIn("GitHub report: posted and verified " + reference(identifier=300), out)
        self.assertEqual(len(self.posts()), 1)

    def test_long_reports_keep_full_header_original_and_readback_for_both_clis(self):
        report = {**REPORT, "evidence": [{"detail": "詳細な日本語報告" * 90_000}],
                  "verification": {"notes": ["検証済み"] * 1000}}
        raw = json.dumps(report, ensure_ascii=False)
        self.assertGreater(len(raw.encode()), 2 * 1024 * 1024)
        cases = [sized_response(7950, 7950), sized_response(8001, 8001), sized_response(7900, 24001),
                 "実施内容\nISSUE_REPORT: " + raw + "\r\n"]
        for cli in ("codex", "claude"):
            for final in cases:
                with self.subTest(cli=cli, bytes=len(final.encode())):
                    before = len(self.calls())
                    self.control(bad_report=True, prose=final)
                    out = self.invoke("1", "--cli", cli, "--model", "fixture-model", "--effort", "high")
                    header, original = (self.base / "posted.txt").read_bytes().split(b"\n\n", 1)
                    self.assertTrue(original == final.encode(), "報告の原文が一致しません")
                    label = ISSUE.LABELS[cli]
                    lines = header.decode().splitlines()
                    self.assertRegex(lines[4], r"^- Elapsed: \d+\.\ds$")
                    del lines[4]
                    expected = [f"{label} CLI execution report (Issue #1)", f"- Issue: {REPO}#1",
                                f"- {label}: Process exit 0", "- Work result: PASS",
                                "- Native CLI session: " + SID, "- Requested model: fixture-model",
                                "- Requested effort: high"]
                    if cli == "claude":
                        expected.append("- Observed model: claude-opus-4-20250514")
                    self.assertEqual(lines, expected)
                    self.assertIn("GitHub report: posted and verified", out)
                    calls = self.calls()[before:]
                    self.assertEqual(sum(row["args"][:2] == ["issue", "comment"] for row in calls), 1)
                    self.assertEqual(sum(row["args"][-1] == f"repos/{REPO}/issues/comments/300" for row in calls), 1)

    def test_codex_final_file_is_independent_of_unconfirmed_intermediate_messages(self):
        final = "ファイル正本\nISSUE_REPORT: " + json.dumps(REPORT)
        for hooks in ([],["--hooks","on"],["--hooks","off"]):
            self.control(codex_final=final,codex_message="別の途中応答")
            self.invoke("1",*hooks)
            self.assertTrue((self.base/"posted.txt").read_text().endswith(final))
        for settings in (dict(missing_response=True), dict(duplicate_response=True)):
            self.control(prose="ファイル正本\n",codex_final=final, **settings)
            out = self.invoke("1")
            body = (self.base / "posted.txt").read_bytes().decode()
            self.assertTrue(body.endswith(final))
            self.assertNotIn("別の応答", out + body)
        self.control(codex_final="")
        self.invoke("1", expected=3)
        self.assertEqual(len(self.posts()), 5)

    def assert_summary(self, output, title, code=0):
        lines = output.rstrip().splitlines()
        start = lines.index(ISSUE.SUMMARY_RULE)
        self.assertEqual(lines.count(ISSUE.SUMMARY_RULE), 2)
        icon = {0: "✅", 2: "❌", 130: "⏹️"}.get(code, "❌")
        ref = "unresolved" if code == 2 else "fixture/one#1"
        self.assertEqual(lines[start + 1], f"🔗 🏁 [{ref}] Finished: Runner | {icon} {title} (exit {code})")
        stamps = [line for line in lines[start:] if line.startswith(f"🔗 ℹ️ [{ref}] Time: ")]
        self.assertEqual(len(stamps), 1)
        self.assertRegex(stamps[0], r"^🔗 ℹ️ \[" + re.escape(ref) + r"\] Time: \d{4}/\d\d/\d\d \d\d:\d\d:\d\d .+ \(elapsed .+\.\ds\)$")
        self.assertEqual(lines[-1], ISSUE.SUMMARY_RULE)
        self.assert_runner_prefix(output, ref)



class AuthorizationStates(unittest.TestCase):
    """権限の状態語と資格情報を、公開・表示に共通する境界で確認する。"""

    def test_permission_status_report_counterexample_is_preserved(self):
        for value in ('状態 {"restart_authorization":"UNCONFIRMED"}',
                      'restart_authorization=UNCONFIRMED', "restart_authorization='UNCONFIRMED'",
                      '--restart-authorization UNCONFIRMED',
                      '```json\n[{"deployment_authorization":"NOT_GRANTED"}]\n```',
                      r'{"restart_authoriz\u0061tion":"UNCONF\u0049RMED"}'):
            with self.subTest(value=value):
                self.assertFalse(ISSUE.has_secret(value))
                self.assertEqual(ISSUE.publication_bytes(value), value.encode())
                self.assertEqual(ISSUE.terminal_text(value), value)
                self.assertNotEqual(ISSUE.cli_diagnostic('warning: '+value), ISSUE.HIDDEN_LINE)

    def test_fixed_state_vocabulary_does_not_authorize_operations_or_change_work_result(self):
        for state in ISSUE.AUTHORIZATION_STATES:
            for name in ('restart_authorization', 'deployment-authorization', 'WRITE_AUTHORIZATION'):
                body = json.dumps({name:state}) + '\nISSUE_REPORT: ' + json.dumps({**REPORT,'result':'PARTIAL'})
                with self.subTest(name=name,state=state):
                    self.assertEqual(ISSUE.publication_bytes(body), body.encode())
                    self.assertEqual(ISSUE.parse_report(body), 'PARTIAL')

    def test_credential_fields_and_authorization_headers_are_not_status_fields(self):
        for name in ('password', 'token', 'access_token', 'api_key', 'Authorization', 'proxy-authorization',
                     'proxy_authorization', 'HTTP_AUTHORIZATION', 'request_header_authorization',
                     'restart_authorization_sha256'):
            for state in ('UNCONFIRMED', 'GRANTED'):
                with self.subTest(name=name,state=state):
                    value=json.dumps({name:state})
                    self.assertTrue(ISSUE.has_secret(value))
                    self.assertEqual(ISSUE.terminal_text(value), ISSUE.HIDDEN_LINE)

    def test_unknown_strings_and_malformed_members_remain_refused(self):
        for value in ('synthetic-private-value', 'UNCONFIRMED_EXTRA', 'unconfirmed', 'null', '$EXAMPLE', '${EXAMPLE}'):
            data=json.dumps({'restart_authorization':value})
            with self.subTest(value=value):self.assertTrue(ISSUE.has_secret(data))
        for data in ('{"restart_authorization":"UNCONFIRMED",}', '{"restart_authorization":"UNCONFIRMED"',
                     'restart_authorization="UNCONFIRMED', 'restart_authorization=UNCONFIRMED:private',
                     'restart_authorization="UNCONFIRMED"private', 'restart_authorization=UNCONFIRMED/private',
                     '{"restart_authorization":"UNCONFIRMED","restart_authorization":"GRANTED"}'):
            with self.subTest(data=data):self.assertTrue(ISSUE.has_secret(data))

    def test_status_match_cannot_hide_adjacent_signatures_or_other_credentials(self):
        safe='{"restart_authorization":"UNCONFIRMED"}'
        token=SECRET_VALUES[5]
        for data in (safe+' '+token, token+' '+safe,
                     json.dumps({'restart_authorization':'UNCONFIRMED','password':'synthetic-private-value'}),
                     json.dumps({token+'_authorization':'UNCONFIRMED'}),
                     'operation_'+token+'_authorization=UNCONFIRMED',
                     json.dumps({'restart_authorization':token}),
                     json.dumps({'restart_authorization':'UNCONFIRMED','note':token})):
            with self.subTest(length=len(data)):
                self.assertTrue(ISSUE.has_secret(data))
                with self.assertRaises(ISSUE.ReportError):ISSUE.publication_bytes(data)
                self.assertEqual(ISSUE.terminal_text(data), ISSUE.HIDDEN_LINE)

    def test_control_split_credentials_are_checked_even_next_to_a_status(self):
        for char in ('\u200b','\u200c','\x00','\u202e'):
            token=SECRET_VALUES[5][:3]+char+SECRET_VALUES[5][3:]
            data=json.dumps({'restart_authorization':'UNCONFIRMED','note':token},ensure_ascii=False)
            with self.subTest(codepoint=ord(char)),self.assertRaises(ISSUE.ReportError) as exc:
                ISSUE.publication_bytes(data)
            self.assertEqual(exc.exception.code,'secret')


class AuthorizationStateExecution(Fixture):
    """両CLIからの権限状態報告を原文で投稿し、秘密混在時は未送信にする。"""

    def final(self):
        return '合成の状態報告\n{"restart_authorization":"UNCONFIRMED"}\nISSUE_REPORT: '+json.dumps({**REPORT,'result':'PARTIAL'})

    def test_native_paths_post_exact_partial_report_and_read_back_once(self):
        final=self.final()
        for cli in ('codex','claude'):
            with self.subTest(cli=cli):
                self.control(bad_report=True,prose=final,progress='{"restart_authorization":"UNCONFIRMED"}')
                before=len(self.calls());text=self.invoke('1','--cli',cli)
                self.assertIn('Work result: PARTIAL',text)
                self.assertIn('GitHub report: posted and verified',text)
                self.assertTrue((self.base/'posted.txt').read_bytes().endswith(final.encode()))
                calls=self.calls()[before:]
                self.assertEqual(sum(r['args'][:2]==['issue','comment'] for r in calls),1)
                self.assertEqual(sum(r['args'][:1]==['api'] for r in calls),1)

    def test_mixed_secret_hides_whole_event_and_never_posts(self):
        final=self.final().replace('合成の状態報告','合成の状態報告 password=synthetic-private-value')
        for cli in ('codex','claude'):
            with self.subTest(cli=cli):
                self.control(bad_report=True,prose=final,
                             progress='{"restart_authorization":"UNCONFIRMED","password":"synthetic-private-value"}')
                text=self.invoke('1','--cli',cli,expected=3)
                self.assertIn('Secret detected',text)
                self.assertNotIn('synthetic-private-value',text)
                self.assertFalse(self.posts())

    def check_updates(self,cli):
        final=self.final();self.control(final=final)
        proc,stream=Updates.start_updates(self,cli)
        text=Updates.finish_updates(self,proc,stream)
        self.assertIn('Work result: PARTIAL',text)
        self.assertTrue((self.base/'posted.txt').read_bytes().endswith(final.encode()))
        self.assertEqual(sum(r['args'][:1]==['api'] for r in self.calls()),1)

    def test_codex_updates_preserve_original_report(self):
        self.check_updates('codex')

    def test_claude_updates_preserve_original_report(self):
        self.check_updates('claude')


class UsageLimits(unittest.TestCase):
    """利用上限の正規エラーと、警告・再試行・子の通知を区別する。"""

    def test_native_classification_does_not_interpret_arbitrary_messages_or_http_codes(self):
        for cli, event, expected in (
            ("codex", dict(type="error", error=dict(codexErrorInfo="usageLimitExceeded")), True),
            ("codex", dict(type="turn.failed", error=dict(codexErrorInfo="usageLimitExceeded")), True),
            ("codex", dict(type="error", error=dict(codexErrorInfo="rateLimitExceeded", httpStatusCode=429)), False),
            ("codex", dict(type="error", error=dict(codexErrorInfo="serverOverloaded")), False),
            ("codex", dict(type="error", message="You've hit your usage limit"), False),
            ("codex", dict(type="item.completed", item=dict(error=dict(codexErrorInfo="usageLimitExceeded"))), False),
            ("claude", dict(type="assistant", error="rate_limit"), True),
            ("claude", dict(type="assistant", error="billing_error"), False),
            ("claude", dict(type="system", subtype="api_retry", error="rate_limit", error_status=429), False),
            ("claude", dict(type="assistant", message=dict(content="You've hit your 5-hour limit")), False),
            ("claude", dict(type="rate_limit_event", rate_limit_info=dict(status="allowed_warning", rateLimitType="five_hour")), False),
            ("claude", dict(type="rate_limit_event", rate_limit_info=dict(status="rejected", rateLimitType="five_hour")), True),
            ("claude", dict(type="rate_limit_event", rate_limit_info=dict(status="rejected", rateLimitType="seven_day")), True),
            ("claude", dict(type="rate_limit_event", rate_limit_info=dict(status="rejected", errorCode="credits_required")), True),
            ("claude", dict(type="rate_limit_event", rate_limit_info=dict(status="rejected")), False),
            ("claude", dict(type="user", message=dict(content=[dict(type="tool_result", content="rate_limit")])), False),
        ):
            with self.subTest(cli=cli, event=event):
                self.assertEqual(ISSUE.usage_limit_error(cli, event), expected)
        for field in (dict(parent_tool_use_id="tool-child"), dict(agent_id="child"), dict(subagent_retry=True)):
            self.assertFalse(ISSUE.usage_limit_error("claude", dict(type="assistant", error="rate_limit", **field)))

    def test_receiving_a_limit_does_not_fail_a_run_until_native_failure(self):
        item = dict(session_id=SID)
        event = dict(type="assistant", session_id=SID, error="rate_limit")
        ISSUE.note_usage_limit(item, "claude", event)
        self.assertNotIn("cli_failure_kind", item)
        self.assertNotIn("event_failure", item)
        ISSUE.note_usage_limit(item, "claude", dict(type="result", session_id=SID, is_error=True), failed=True)
        self.assertEqual(item["cli_failure_kind"], "USAGE_LIMIT")
        self.assertEqual(item["event_failure"], "Usage limit reached")

    def test_recovery_or_a_different_api_error_does_not_keep_a_stale_limit(self):
        for following in (dict(type="assistant", session_id=SID),
                          dict(type="assistant", session_id=SID, error="server_error")):
            item = dict(session_id=SID)
            ISSUE.note_usage_limit(item, "claude", dict(type="assistant", session_id=SID, error="rate_limit"))
            ISSUE.note_usage_limit(item, "claude", following)
            ISSUE.note_usage_limit(item, "claude", dict(type="result", session_id=SID, is_error=True), failed=True)
            self.assertNotIn("cli_failure_kind", item)

    def test_unrelated_warning_does_not_erase_a_confirmed_limit_error(self):
        item = dict(session_id=SID)
        ISSUE.note_usage_limit(item, "claude", dict(type="assistant", session_id=SID, error="rate_limit"))
        ISSUE.note_usage_limit(item, "claude", dict(type="rate_limit_event", session_id=SID,
                               rate_limit_info=dict(status="allowed_warning", rateLimitType="seven_day")))
        ISSUE.note_usage_limit(item, "claude", dict(type="result", session_id=SID, is_error=True), failed=True)
        self.assertEqual(item["cli_failure_kind"], "USAGE_LIMIT")

    def test_missing_foreign_and_child_sessions_do_not_set_parent_failure(self):
        for sid, fields in ((None, dict(session_id=SID)), (SID, dict(session_id=OTHER)),
                            (SID, dict(session_id=SID, agent_id="child")),
                            (SID, dict(session_id=SID, parent_tool_use_id="child"))):
            item = dict(session_id=sid)
            ISSUE.note_usage_limit(item, "claude", dict(type="assistant", error="rate_limit", **fields), failed=True)
            self.assertNotIn("cli_failure_kind", item)


class UsageLimitExecution(Fixture):
    """既存の終了・原文投稿契約を維持したまま利用上限を表示する。"""
    capture_usage = True

    def test_native_failures_show_a_limit_without_reinterpreting_process_exit_zero(self):
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                event = (dict(type="error", error=dict(codexErrorInfo="usageLimitExceeded", message="fixture quota"))
                         if cli == "codex" else dict(type="assistant", session_id=SID, error="rate_limit",
                             message=dict(content=[dict(type="text", text="You've hit your 5-hour limit")])) )
                self.control(events=[event], missing_response=True, failed_event=cli=="codex", codex_final="",
                             terminal=dict(subtype="success", is_error=True, result=None) if cli=="claude" else {})
                text = self.invoke("1", "--cli", cli, expected=3)
                self.assertIn("Finished: Runner | ❌ Usage limit reached (exit 3)", text)
                self.assertIn("Failure type: Usage limit reached (USAGE_LIMIT)", text)
                self.assertIn("Process exit 0", text)
                self.assertIn("GitHub report: not sent", text)
                self.assertFalse(self.posts())

    def test_recovered_native_claude_request_keeps_successful_report(self):
        self.control(events=[dict(type="assistant", session_id=SID, error="rate_limit"),
                             dict(type="assistant", session_id=SID, message=dict(content=[]))])
        text = self.invoke("1", "--cli", "claude")
        self.assertIn("Finished: Runner | ✅ Completed (exit 0)", text)
        self.assertNotIn("Failure type:", text)
        self.assertEqual(len(self.posts()), 1)

    def test_usage_limit_does_not_hide_unknown_publication_or_resend_report(self):
        event = dict(type="error", error=dict(codexErrorInfo="usageLimitExceeded", message="fixture quota"))
        self.control(events=[event], failed_event=True, post="lost")
        text = self.invoke("1", expected=3)
        self.assertIn("Finished: Runner | ⚠️ Unknown (exit 3)", text)
        self.assertIn("Failure type: Usage limit reached (USAGE_LIMIT)", text)
        self.assertIn("GitHub report: outcome unknown", text)
        self.assertEqual(len(self.posts()), 1)

    def test_updates_classify_parent_quota_and_preserve_latest_claude_usage(self):
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                if cli == "codex":
                    self.control(codex_events=[dict(method="error", params=dict(threadId=SID, turnId="turn-one",
                                 willRetry=False, error=dict(codexErrorInfo="usageLimitExceeded", message="fixture quota")))])
                else:
                    self.control(claude_events=[dict(type="assistant", session_id=SID, error="rate_limit",
                                 message=dict(content=[dict(type="text", text="You've hit your 5-hour limit")]))],
                                 usage_result=dict(subtype="success", is_error=True, usage=dict(input_tokens=0), modelUsage={},
                                                   total_cost_usd=0, num_turns=1, duration_ms=3544, duration_api_ms=0))
                proc, stream = Updates.start_updates(self, cli)
                self.assertEqual(proc.wait(timeout=8), 3)
                stream.seek(0); text = stream.read().decode()
                self.assertIn("Finished: Runner | ❌ Usage limit reached (exit 3)", text)
                self.assertIn("Failure type: Usage limit reached (USAGE_LIMIT)", text)
                if cli == "claude":
                    row = TokenUsageExecution.raw_usage(self, text)["records"][0]
                    self.assertEqual(row["data"]["usage"], dict(input_tokens=0))
                    self.assertEqual(row["data"]["subtype"], "success")
                self.assertFalse(self.posts())

    def test_unclassified_codex_retry_and_child_limits_do_not_become_parent_limits(self):
        self.control(codex_events=[dict(method="error", params=dict(threadId=SID, turnId="turn-one", willRetry=True,
                     error=dict(codexErrorInfo="rateLimitExceeded", message="fixture retry")))])
        proc, stream = Updates.start_updates(self, "codex")
        text = Updates.finish_updates(self, proc, stream)
        self.assertNotIn("USAGE_LIMIT", text)
        self.assertIn("Codex native retry", text)

    def test_failed_codex_turn_uses_its_native_quota_code(self):
        self.control(codex_events=[dict(method="turn/completed", params=dict(threadId=SID,
                     turn=dict(id="turn-one", status="failed", error=dict(codexErrorInfo="usageLimitExceeded",
                                                                                  message="fixture quota"), items=[])))])
        proc, stream = Updates.start_updates(self, "codex")
        self.assertEqual(proc.wait(timeout=8), 3)
        stream.seek(0); text = stream.read().decode()
        self.assertIn("Failure type: Usage limit reached (USAGE_LIMIT)", text)
        self.assertFalse(self.posts())


class Contracts(unittest.TestCase):
    def test_capacity_classification_excludes_quota_transport_tools_and_children(self):
        phrase="Selected model is at capacity. Please try a different model."
        for cli, event, expected in (
            ("codex",dict(type="error",error=dict(codexErrorInfo="serverOverloaded",message="fixture")),True),
            ("codex",dict(type="error",message=phrase),True),
            ("codex",dict(type="error",error=dict(codexErrorInfo="usageLimitExceeded",message=phrase)),False),
            ("codex",dict(type="error",message="connection lost; retrying"),False),
            ("codex",dict(type="item.completed",item=dict(type="command_execution",aggregated_output=phrase)),False),
            ("claude",dict(type="system",subtype="api_retry",error="overloaded"),True),
            ("claude",dict(type="system",subtype="api_retry",error_status=529),True),
            ("claude",dict(type="system",subtype="api_retry",error="rate_limit",error_status=429),False),
            ("claude",dict(type="system",subtype="api_retry",error="server_error",error_status=503),False),
            ("claude",dict(type="system",subtype="api_retry",error="overloaded",agent_id="child"),False),
            ("claude",dict(type="system",subtype="api_retry",error="overloaded",parent_tool_use_id="tool-child"),False),
            ("claude",dict(type="system",subtype="api_retry",error="overloaded",subagent_retry=True),False),
            ("claude",dict(type="assistant",message=dict(content=phrase)),False),
        ):
            with self.subTest(cli=cli,event=event):self.assertEqual(ISSUE.model_capacity_error(cli,event),expected)
        event=dict(type="system",subtype="api_retry",error="overloaded",session_id=OTHER)
        item=dict(session_id=SID)
        ISSUE.stop_for_capacity(item,event,"claude",issue=f"{REPO}#1")
        self.assertNotIn("event_failure",item)

    def test_codex_auxiliary_notifications_never_select_parent_or_child(self):
        for method in ("warning","mcpServer/oauthLogin/completed","mcpServer/startupStatus/updated"):
            for expected in (None,SID):
                for observed in (None,SID,OTHER):
                    with self.subTest(method=method,unbound=expected is None,target=observed):
                        event=dict(method=method,params=dict(threadId=observed))
                        self.assertFalse(ISSUE.codex_parent_notification(event,expected))
            self.assertFalse(ISSUE.codex_parent_notification(dict(method=method,params=dict(threadId={})),SID))

    def test_codex_metadata_notifications_do_not_control_execution_identity(self):
        for method in ("configWarning","skills/changed","account/updated","account/rateLimits/updated",
                       "thread/status/changed","thread/tokenUsage/updated","hook/started","hook/completed",
                       "turn/plan/updated","model/rerouted","thread/realtime/started","future/metadata"):
            for expected in (None,SID):
                with self.subTest(method=method,bound=expected is not None):
                    event=dict(method=method,params=dict(threadId=OTHER,turnId="other-turn"))
                    self.assertFalse(ISSUE.codex_parent_notification(event,expected,rpc={}))

    def test_codex_session_mismatch_diagnostic_uses_actual_pending_rpc_and_turn(self):
        event=dict(method="turn/completed",params=dict(threadId=None,turn=dict(id="turn-one",status="completed")))
        with self.assertRaises(ISSUE.Refused) as caught:
            ISSUE.codex_parent_notification(event,SID,rpc={1:"thread"},expected_turn="turn-one")
        self.assertIn("pending_rpc=1",str(caught.exception))
        self.assertIn("turn_match=True",str(caught.exception))
        self.assertIn("thread_match=False",str(caught.exception))

    def test_codex_thread_selection_does_not_depend_on_child_relationship_order(self):
        third="33333333-3333-4333-8333-333333333333"
        def started(identifier,parent):
            return dict(method="thread/started",params=dict(thread=dict(id=identifier,source=dict(subAgent=dict(thread_spawn=dict(parent_thread_id=parent,depth=1))))))
        self.assertFalse(ISSUE.codex_parent_notification(started(OTHER,SID),None))
        self.assertFalse(ISSUE.codex_parent_notification(started(OTHER,SID),SID))
        self.assertFalse(ISSUE.codex_parent_notification(started(third,OTHER),SID))
        for method in ("turn/started","item/completed","turn/completed","error"):
            self.assertFalse(ISSUE.codex_parent_notification(dict(method=method,params=dict(threadId=third)),SID))
            self.assertFalse(ISSUE.codex_parent_notification(dict(method=method,params=dict(threadId=OTHER)),None))
            self.assertTrue(ISSUE.codex_parent_notification(dict(method=method,params=dict(threadId=SID)),SID))
        collab=dict(method="item/completed",params=dict(threadId=SID,item=dict(type="collabAgentToolCall",senderThreadId=SID,receiverThreadIds=[OTHER])))
        self.assertTrue(ISSUE.codex_parent_notification(collab,SID))
        for identifier in (None,False,{},""):
            with self.subTest(identifier_type=type(identifier).__name__),self.assertRaises(ISSUE.Refused):
                ISSUE.codex_parent_notification(dict(method="turn/completed",params=dict(threadId=identifier)),SID)

    def test_rate_limit_values_are_optional_safe_and_reset_warning_state_by_window(self):
        item={}
        with redirect_stdout(io.StringIO()) as output, mock.patch.object(ISSUE.time,"time",return_value=1900000000):
            ISSUE.display_rate_limits(item,"claude",dict(rateLimitType="five_hour",resetsAt=2000000000),issue="fixture/one#1")
            ISSUE.display_rate_limits(item,"claude",dict(rateLimitType="five_hour",utilization=.8,resetsAt=2000000000),issue="fixture/one#1")
            ISSUE.display_rate_limits(item,"claude",dict(rateLimitType="five_hour",utilization=.85),issue="fixture/one#1")
            ISSUE.display_rate_limits(item,"claude",dict(rateLimitType="five_hour",utilization=.8,resetsAt=2000000100),issue="fixture/one#1")
            ISSUE.display_rate_limits(item,"claude",dict(rateLimitType="seven_day",utilization=.9,resetsAt=1000000000),issue="fixture/one#1")
        text=output.getvalue()
        self.assertEqual(text.count("5h / 20% remaining"),2)
        self.assertEqual(text.count("remaining unavailable"),1)
        self.assertNotIn("15% remaining",text)
        self.assertIn("current availability unconfirmed",text)
        stamp=ISSUE.datetime.fromtimestamp(2000000000).astimezone().strftime("%Y/%m/%d %H:%M:%S %Z")
        self.assertIn(stamp,text)
        for unsafe in (dict(limitId=SECRET_VALUES[0],primary=dict(usedPercent=80,resetsAt=2000000000)),
                       dict(primary=dict(usedPercent=float('nan'),resetsAt=float('inf'))),
                       dict(primary=dict(usedPercent=True,resetsAt=False)),
                       dict(primary=dict(usedPercent=1,resetsAt=10**300))):
            with self.subTest(fields=tuple(unsafe)),redirect_stdout(io.StringIO()) as hidden:
                ISSUE.display_rate_limits({},"codex",unsafe,issue="fixture/one#1")
                self.assertEqual(hidden.getvalue(),"")
        sparse={}
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.display_rate_limits(sparse,"codex",dict(primary=dict(usedPercent=40,windowDurationMins=300,resetsAt=2000000000)),issue="fixture/one#1")
            ISSUE.display_rate_limits(sparse,"codex",dict(primary=dict(usedPercent=80)),issue="fixture/one#1")
        self.assertIn("5h / 20% remaining",output.getvalue())
        self.assertNotIn("primary /",output.getvalue())
        self.assertNotIn("reset time unavailable",output.getvalue())

    def test_claude_child_terminal_never_supplies_parent_final(self):
        item={}
        event=dict(type="result",session_id=SID,parent_tool_use_id="toolu_child",subtype="success",is_error=False,result="child report")
        with self.assertRaises(ISSUE.Refused):
            ISSUE.handle_event(item,event,SimpleNamespace(cli="claude",resume=None))
        self.assertEqual(item,{})

    def test_claude_child_progress_never_changes_parent_receipt_or_completion(self):
        item=dict(session_id=SID,terminal_count=0,response_valid=True)
        event=dict(type="tool_progress",session_id=OTHER,parent_tool_use_id="toolu_child",
                   tool_use_id="toolu_bash",tool_name="Bash",elapsed_time_seconds=30)
        ISSUE.handle_event(item,event,SimpleNamespace(cli="claude",resume=None))
        self.assertEqual(item,dict(session_id=SID,terminal_count=0,response_valid=True))

    def test_claude_failed_result_labels_subtype_and_error_flag_safely(self):
        for subtype, is_error in (("success", True), ("error_during_execution", False)):
            with self.subTest(subtype=subtype), redirect_stdout(io.StringIO()) as output:
                detail = ISSUE.claude_event(dict(type="result", subtype=subtype, is_error=is_error), issue="fixture/one#1")
                status = f"subtype={subtype}, is_error={str(is_error).lower()}"
                self.assertIn(status, detail)
                self.assertIn(status, output.getvalue())
                self.assertNotIn("❌ Failed: success", detail)
                self.assertNotIn("✅ Completed", output.getvalue())
        for subtype in (SECRET_VALUES[0], "private\u200cvalue"):
            with self.subTest(unsafe=True), redirect_stdout(io.StringIO()) as output:
                detail = ISSUE.claude_event(dict(type="result", subtype=subtype, is_error=True), issue="fixture/one#1")
                self.assertIn(ISSUE.HIDDEN_LINE, detail)
                self.assertNotIn(subtype, output.getvalue())

    def test_claude_important_notices_use_safe_diagnostics(self):
        notices=[
            (dict(type="system",subtype="informational",level="warning",content="fixture warning"),"fixture warning"),
            (dict(type="system",subtype="session_writes_lost",error_code="ENOSPC",lost=["transcript"]),"ENOSPC"),
            (dict(type="system",subtype="worker_shutting_down",reason="host_exit"),"host_exit"),
            (dict(type="system",subtype="permission_denied",tool_name="Bash",message="fixture denied",decision_reason="fixture rule"),"fixture denied")]
        for event,marker in notices:
            with self.subTest(subtype=event["subtype"]),redirect_stdout(io.StringIO()) as output:
                detail=ISSUE.claude_event(event,issue="fixture/one#1")
                self.assertIn(marker,output.getvalue())
                self.assertIn(marker,detail)
                self.assertNotIn("Finished: Runner",output.getvalue())
        for private in (SECRET_VALUES[0],"private\u200c"):
            for event in (dict(type="system",subtype="informational",level="warning",content=private),
                          dict(type="system",subtype="permission_denied",tool_name="Bash",message=private)):
                with self.subTest(subtype=event["subtype"],unsafe=True),redirect_stdout(io.StringIO()) as output:
                    detail=ISSUE.claude_event(event,issue="fixture/one#1")
                    self.assertIn(ISSUE.HIDDEN_LINE,detail)
                    self.assertNotIn(private,output.getvalue())
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.claude_event(dict(type="system",subtype="permission_denied",message="password=\"part",decision_reason="remainder\""),issue="fixture/one#1")
        self.assertIn(ISSUE.HIDDEN_LINE,output.getvalue())
        self.assertNotIn("remainder",output.getvalue())
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.claude_event(dict(type="system",subtype="informational",level="info",content="quiet progress"),issue="fixture/one#1")
        self.assertEqual(output.getvalue(),"")

    def test_claude_result_origin_cannot_supply_initial_input_identity(self):
        pending = {SID: dict(initial=True, ack=True)}
        event = dict(type="result", subtype="success", is_error=False, session_id=SID)
        self.assertEqual(ISSUE.claude_result_inputs(event,pending,True,SID),[SID])
        for kind in ISSUE.CLAUDE_NON_HUMAN_ORIGINS:
            with self.subTest(kind=kind):
                foreign = {**event,"origin":{"kind":kind}}
                self.assertIsNone(ISSUE.claude_result_inputs(foreign,pending,True,SID))
                self.assertIsNone(ISSUE.claude_result_inputs({**foreign,"user_message_uuids":[]},pending,True,SID))
                self.assertIsNone(ISSUE.claude_result_inputs({**foreign,"user_message_uuids":[SID]},pending,True,SID))
        for fields in (dict(origin={"kind":"unknown"}), dict(origin={"kind":[]}),dict(origin="human"), dict(user_message_uuids=None),
                       dict(user_message_uuids=[]), dict(user_message_uuids=[SID],user_message_uuid=OTHER)):
            with self.subTest(fields=tuple(fields)),self.assertRaises(ISSUE.Refused):
                ISSUE.claude_result_inputs({**event,**fields},pending,True,SID)
        self.assertEqual(ISSUE.claude_result_inputs({**event,"user_message_uuids":[SID],"user_message_uuid":SID},pending,True,SID),[SID])
        with self.assertRaises(ISSUE.Refused):
            ISSUE.claude_result_inputs(event,pending,False,SID)

    def test_codex_protocol_diagnostics_hide_error_fragments_and_arbitrary_ids(self):
        private = SECRET_VALUES[0] + "\u200cprivate"
        event = dict(id=private,method=private,params=dict(threadId=private,turnId=private,willRetry=private))
        detail = ISSUE.codex_protocol_detail(event,{1:"start"},SID,OTHER)
        self.assertIn("request_id=invalid",detail)
        self.assertIn("will_retry=invalid",detail)
        self.assertIn("turn_match=False",detail)
        self.assertNotIn("private",detail)
        item = {}
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.codex_error_diagnostic(item,"Codex native retry",dict(message="pass",additionalDetails="word=fixtureTail"),
                                        issue="fixture/one#1",icon="⚠️")
        self.assertIn(ISSUE.HIDDEN_LINE,output.getvalue())
        self.assertNotIn("fixtureTail",output.getvalue())
        self.assertFalse(ISSUE.has_control(detail))
        self.assertFalse(ISSUE.has_secret(detail))

    def test_claude_replay_classifies_only_explicit_same_session_synthetic_messages(self):
        pending = {SID: dict(initial=True, ack=False)}
        own = dict(type="user", isReplay=True, uuid=SID, session_id=SID)
        synthetic = dict(type="user", isReplay=True, isSynthetic=True, uuid=OTHER, session_id=SID,
                         parent_tool_use_id=None, message=dict(role="user", content="private\u200c"))
        self.assertEqual(ISSUE.claude_replay_receipt(own, pending, SID), SID)
        self.assertIsNone(ISSUE.claude_replay_receipt(synthetic, pending, SID))
        self.assertFalse(pending[SID]["ack"])
        self.assertEqual(len(pending), 1)
        for replacement in (dict(isSynthetic=False), dict(isSynthetic="true"), dict(isReplay="true"),
                            dict(session_id=OTHER), dict(parent_tool_use_id="private"),
                            dict(message={}), dict(uuid=None), dict(uuid=SECRET_VALUES[0])):
            with self.subTest(fields=tuple(replacement)), self.assertRaises(ISSUE.Refused):
                ISSUE.claude_replay_receipt({**synthetic, **replacement}, pending, SID)
        with self.assertRaises(ISSUE.Refused):
            ISSUE.claude_replay_receipt(synthetic, pending, None)

    def test_claude_native_replay_origin_never_supplies_runner_receipt(self):
        for kind in ISSUE.CLAUDE_NON_HUMAN_ORIGINS:
            for ack in (False, True):
                for identifier in (SID, OTHER):
                    for flags in ({}, dict(isSynthetic=False), dict(isSynthetic=True)):
                        with self.subTest(kind=kind,ack=ack,own=identifier==SID,flags=flags):
                            pending={SID:dict(initial=True,ack=ack)}
                            event=dict(type="user",isReplay=True,uuid=identifier,session_id=SID,
                                       parent_tool_use_id=None,origin=dict(kind=kind),
                                       message=dict(role="user",content=SECRET_VALUES[0]+"\u200c"),**flags)
                            with redirect_stdout(io.StringIO()) as output:
                                try:
                                    receipt=ISSUE.claude_replay_receipt(event,pending,SID)
                                except ISSUE.Refused:
                                    self.fail("Native replay was rejected as a Runner receipt")
                            self.assertIsNone(receipt)
                            self.assertEqual(pending,{SID:dict(initial=True,ack=ack)})
                            self.assertEqual(output.getvalue(),"")

    def test_claude_native_replay_requires_valid_same_session_metadata(self):
        pending={SID:dict(initial=True,ack=False)}
        event=dict(type="user",isReplay=True,uuid=OTHER,session_id=SID,parent_tool_use_id=None,
                   origin=dict(kind="task-notification"),message=dict(role="user",content="private\u200c"))
        self.assertIsNone(ISSUE.claude_replay_receipt({**event,"message":dict(role="user",content=[])},pending,SID))
        for fields in (dict(type="assistant"),dict(isReplay=False),dict(isReplay="true"),
                       dict(isSynthetic=None),dict(isSynthetic="true"),dict(session_id=OTHER),
                       dict(parent_tool_use_id="toolu_child"),dict(message={}),
                       dict(message=dict(role="assistant",content="private")),
                       dict(message=dict(role="user",content=None)),dict(uuid=None),dict(uuid="invalid"),
                       dict(origin=dict(kind="human")),dict(origin=dict(kind="plugin")),
                       dict(origin=dict(kind="unknown")),dict(origin=dict(kind=[])),dict(origin=None)):
            with self.subTest(fields=tuple(fields)),self.assertRaises(ISSUE.Refused):
                ISSUE.claude_replay_receipt({**event,**fields},pending,SID)
        with self.assertRaises(ISSUE.Refused):
            ISSUE.claude_replay_receipt(event,pending,None)
        self.assertEqual(pending,{SID:dict(initial=True,ack=False)})

    def test_claude_protocol_diagnostic_never_quotes_payload_or_invalid_metadata(self):
        pending = {SID: dict(ack=True), OTHER: dict(ack=False)}
        private = SECRET_VALUES[0] + "\u200cprivate"
        event = dict(type="user", uuid=private, session_id=private, isReplay=private, isSynthetic=private,
                     origin={"kind":private}, parent_tool_use_id=private,
                     message={"role":"user", "content":private})
        detail = ISSUE.claude_protocol_detail(event, pending, SID)
        self.assertIn("uuid=invalid", detail)
        self.assertIn("synthetic=invalid", detail)
        self.assertIn("pending=2; acked=1", detail)
        self.assertIn("content=text", detail)
        self.assertLessEqual(len(detail),400)
        self.assertNotIn("private", detail)
        self.assertNotIn(SECRET_VALUES[0], detail)
        self.assertFalse(ISSUE.has_control(detail))
        self.assertFalse(ISSUE.has_secret(detail))
        result = ISSUE.claude_protocol_detail(dict(type="result",user_message_uuids=[private,{}]), {}, SID)
        self.assertIn("result_inputs=[invalid,invalid]", result)
        self.assertNotIn("private", result)

    def test_child_cleanup_reports_only_a_successful_termination_request(self):
        proc = SimpleNamespace(pid=999999,returncode=None)
        def wait(**_kwargs):
            proc.returncode = -signal.SIGTERM
        proc.wait = wait
        with mock.patch.object(ISSUE.os,"killpg") as kill:
            self.assertTrue(ISSUE.stop_child(proc))
            kill.assert_called_once_with(proc.pid,signal.SIGTERM)
        with mock.patch.object(ISSUE.os,"killpg") as kill:
            self.assertFalse(ISSUE.stop_child(proc))
            kill.assert_not_called()

    def test_issue_prefix_does_not_leak_or_persist_between_calls(self):
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.runner_line("First", issue="Fixture/one#1")
            ISSUE.runner_line("Second", issue="fixture/two#2")
            ISSUE.emit("Codex output", "日本語\n次の行", issue="fixture/one#1")
            ISSUE.runner_line("No target")
            for value in ("invalid\nname", SECRET_VALUES[0], "fixture/one#1\u200c", None):
                ISSUE.runner_line("Invalid target", issue=value)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[:3], ["🔗 ℹ️ [fixture/one#1] First", "🔗 ℹ️ [fixture/two#2] Second",
                                   "🔗 ℹ️ [fixture/one#1] Codex output"])
        self.assertEqual(lines[3:7], [ISSUE.BODY_RULE, "日本語", "次の行", ISSUE.BODY_RULE])
        self.assertEqual(lines[7:], ["🔗 ℹ️ [unresolved] No target"] + ["🔗 ℹ️ [unresolved] Invalid target"] * 4)

    def test_native_lifecycle_uses_fixed_start_finish_icons_and_observed_results(self):
        with redirect_stdout(io.StringIO()) as output:
            for event in ({"type": "turn.started"}, {"type": "turn.completed"}, {"type": "turn.failed"}):
                ISSUE.codex_event(event, issue="fixture/one#1")
            for code in (0, 9, None, False):
                ISSUE.codex_event({"type": "item.completed", "item": {
                    "type": "command_execution", "exit_code": code}}, issue="fixture/one#1")
            ISSUE.claude_event({"type": "system", "subtype": "init"}, issue="fixture/one#1")
            for is_error in (False, True, None):
                ISSUE.claude_event({"type": "user", "message": {"content": [{
                    "type": "tool_result", "is_error": is_error, "content": "ツールの説明"}]}}, issue="fixture/one#1")
            ISSUE.claude_event({"type": "result", "subtype": "success", "is_error": False, "result": "原文"},
                               issue="fixture/one#1")
        headers = [line for line in output.getvalue().splitlines() if line.startswith("🔗")]
        self.assertIn("🔗 🚀 [fixture/one#1] Started: Codex turn", headers)
        self.assertIn("🔗 🚀 [fixture/one#1] Started: Claude Code session", headers)
        for process in ("Codex turn", "Codex command", "Claude Code tool"):
            for result in ("✅ Completed", "❌ Failed"):
                self.assertTrue(any(f"🏁 [fixture/one#1] Finished: {process} | {result}" in line for line in headers))
        self.assertEqual(headers.count("🔗 🏁 [fixture/one#1] Finished: Codex command | ⚠️ Unknown (exit UNKNOWN)"), 2)
        self.assertIn("🔗 🏁 [fixture/one#1] Finished: Claude Code tool | ⚠️ Unknown", headers)
        self.assertIn("🔗 🏁 [fixture/one#1] Finished: Claude Code turn | ✅ Completed", headers)

    def test_runner_prefix_and_native_body_boundaries_preserve_language(self):
        native = "日本語の説明\n次の行"
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.emit("Codex output", native)
            ISSUE.claude_event({"type": "assistant", "message": {
                "content": [{"type": "text", "text": native}]}})
            ISSUE.show_cli_diagnostic("Claude Code API retry", "再試行の理由", icon="⚠️")
        self.assertEqual(output.getvalue(),
                         "🔗 ℹ️ [unresolved] Codex output\n" + ISSUE.BODY_RULE + "\n" + native + "\n" + ISSUE.BODY_RULE + "\n"
                         "🔗 ℹ️ [unresolved] Claude Code output\n" + ISSUE.BODY_RULE + "\n" + native + "\n" + ISSUE.BODY_RULE + "\n"
                         "🔗 ⚠️ [unresolved] Claude Code API retry\n" + ISSUE.BODY_RULE + "\n再試行の理由\n" + ISSUE.BODY_RULE + "\n")
        with redirect_stdout(io.StringIO()) as hidden:
            ISSUE.emit("Codex output", SECRET_VALUES[0])
        self.assertEqual(hidden.getvalue(), "🔗 ℹ️ [unresolved] Codex output\n🔗 ⚠️ [unresolved] " + ISSUE.HIDDEN_LINE + "\n")

    def test_help_and_version_use_english_runner_prefix(self):
        for flag in ("--help", "--version"):
            with self.subTest(flag=flag), redirect_stdout(io.StringIO()) as output:
                with self.assertRaises(SystemExit) as result:
                    ISSUE.parse_args([flag])
                self.assertEqual(result.exception.code, 0)
                lines = output.getvalue().splitlines()
                self.assertTrue(lines)
                self.assertTrue(all(line.startswith("🔗 ℹ️ [runner] ") for line in lines))
                self.assertNotRegex(output.getvalue(), r"[ぁ-んァ-ヶ一-龠]")
                if flag == "--version":
                    self.assertEqual(lines, ["🔗 ℹ️ [runner] Issue Runner " + ISSUE.VERSION])

    def test_report_character_policy_counts_codepoints_without_disclosure(self):
        for char in ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad", "\u202e", "\u2069",
                     "\x00", "\x1b", "\x7f", "\r", "\u2028", "\u2029", "\udfff"):
            text = "非公開の項目💡e\u0301" + char + "末尾\n" + SECRET_VALUES[5] + "\x1b"
            with self.subTest(codepoint=ord(char)):
                detail=ISSUE.control_detail(text)
                if unicodedata.category(char)!="Cs":
                    safe="報告"+char+"末尾"
                    self.assertEqual(ISSUE.publication_bytes(safe),safe.encode())
                with self.assertRaises(ISSUE.ReportError) as err:ISSUE.publication_bytes(text)
                self.assertEqual(err.exception.code,"encoding" if unicodedata.category(char)=="Cs" else "secret")
            self.assertIn(f"U+{ord(char):04X}", detail)
            self.assertIn("count 2, first in report text at line 1, character 10", detail)
            self.assertFalse(ISSUE.has_control(detail))
            self.assertNotIn("非公開", detail)
            self.assertNotIn(SECRET_VALUES[5], detail)
        for safe in ("日本語\t💡e\u0301\r\n次の行\n\ue000", r'{"s":"a\r\nb\tc"}', r'{"s":"\\u200c"}'):
            self.assertEqual(ISSUE.publication_bytes(safe), safe.encode())
        literal=r'ISSUE_REPORT: {"x":["\u200b","\u200d","\ud800"]}'
        self.assertEqual(ISSUE.publication_bytes(literal),literal.encode())
        self.assertIn("count 3, first in decoded JSON string at line 1, character 1",ISSUE.control_detail(literal))
        pieces = ["非公開の前半", "分断\u200cされた値", "非公開の後半"]
        with redirect_stdout(io.StringIO()) as output:
            ISSUE.emit_event("Codex", [("Task item", part, "36") for part in pieces])
        self.assertEqual(output.getvalue(), "🔗 ℹ️ [unresolved] Codex output\n🔗 ⚠️ [unresolved] " + ISSUE.HIDDEN_LINE + "\n")
        self.assertEqual(ISSUE.cli_diagnostic(r'warning: {"x":"hidden\u200c"}'), ISSUE.HIDDEN_LINE)

    def test_codex_final_uses_delivery_identity_and_matching_completion(self):
        final=dict(type="agentMessage",id="final",text="原文",phase="final_answer")
        notice={**final,"id":"notice","delivery":"async","questions":[{}]}
        self.assertEqual(ISSUE.codex_final([notice,final,final],[final]),("final","原文"))
        self.assertEqual(ISSUE.codex_final([notice,{**final,"phase":None}]),("final","原文"))
        for rows in ([notice],[{**final,"phase":"commentary"}],
                     [final,{**final,"id":"different"}],[final,{**final,"text":"相違"}]):
            with self.subTest(rows=len(rows)),self.assertRaises(ISSUE.Refused):
                ISSUE.codex_final(rows)
        with self.assertRaises(ISSUE.Refused):
            ISSUE.codex_final([final],[{**final,"text":"終端の相違"}])
        with self.assertRaises(ISSUE.Refused):
            ISSUE.codex_final([final],[notice])

    def test_elapsed_time_rounds_before_splitting_minutes_and_hours(self):
        for seconds, result in ((0, "0.0s"), (59.99, "1m 0.0s"), (517.8, "8m 37.8s"),
                                (3599.99, "1h 0m 0.0s"), (4724.7, "1h 18m 44.7s")):
            with self.subTest(seconds=seconds):
                self.assertEqual(ISSUE.elapsed_time(seconds), result)

    def test_strict_origin_and_reference_forms(self):
        for value in ("https://github.com/Fixture/One.git", "git@github.com:fixture/one.git",
                      "ssh://git@github.com/fixture/one", "ssh://git@github.com:22/fixture/one"):
            self.assertEqual(ISSUE.origin_repo(value), REPO)
        for value in ("https://a@github.com/fixture/one", "git@github.com:/fixture/one",
                      "https://github.com/fixture/%6fne", "https://github.com/fixture/one?x=1",
                      "https://github.com/fixture/../one", "https://github.com/fixture/one.git.git",
                      "https://github.com/fixture/.git"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ISSUE.origin_repo(value)
        self.assertEqual(ISSUE.issue_ref("1"), (None, 1))
        self.assertEqual(ISSUE.issue_ref("Fixture/One#1"), (REPO, 1))
        self.assertEqual(ISSUE.issue_ref("https://github.com/fixture/one/issues/1"), (REPO, 1))
        for value in ("01", REPO + "#0", REPO + "#1 ", "https://github.com/fixture/one/pull/1",
                      "https://github.com/fixture/one/issues/1#issuecomment-1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ISSUE.issue_ref(value)

    def test_work_result_uses_only_a_unique_final_marker_and_two_keys(self):
        line = "ISSUE_REPORT: " + json.dumps(REPORT)
        for final in (line, "本文\n" + line + "\r\n",
                      "```json\n" + line + "\n```\n説明\n" + line,
                      "    " + line + "\n\n" + line,
                      'ISSUE_REPORT: {"schema_version":1,"result":"PASS","evidence":[{"name":"資料"}]}'):
            self.assertEqual(ISSUE.parse_report(final), "PASS")
        for final, code in ((line + "\n追記", "format"), (line + "\n" + line, "multiple_reports"),
                            ("~~~json\n" + line + "\n~~~", "missing_report"), ("> " + line, "format"),
                            ("ISSUE_REPORT: {", "json"), ("ISSUE_REPORT: []", "structure"),
                            ('ISSUE_REPORT: {"schema_version":1,"result":"PASS","result":"FAIL"}', "json")):
            with self.subTest(code=code), self.assertRaises(ISSUE.ReportError) as exc:
                ISSUE.parse_report(final)
            self.assertEqual(exc.exception.code, code)
        for value, field in (({"result": "PASS"}, "version"),
                             ({"schema_version": 1.0, "result": "PASS"}, "version"),
                             ({"schema_version": 2, "result": "PASS"}, "version"),
                             ({"schema_version": 1}, "result"),
                             ({"schema_version": 1, "result": []}, "result")):
            with self.subTest(field=field), self.assertRaises(ISSUE.ReportError) as exc:
                ISSUE.parse_report("ISSUE_REPORT: " + json.dumps(value))
            self.assertEqual(exc.exception.code, field)
            self.assertNotIn("$", str(exc.exception))
        for result in ISSUE.RESULTS:
            self.assertEqual(ISSUE.parse_report("ISSUE_REPORT: " + json.dumps({**REPORT, "result": result})), result)

    def test_final_send_and_display_share_concrete_secret_rules(self):
        for index, value in enumerate(TECHNICAL_VALUES):
            with self.subTest(accepted=index):
                self.assertEqual(ISSUE.publication_bytes(value), value.encode())
                self.assertEqual(ISSUE.terminal_text(value), value)
                self.assertEqual(ISSUE.cli_diagnostic("warning: " + value), "warning: " + value)
                final = "ISSUE_REPORT: " + json.dumps({**REPORT, "任意": {"入れ子": [value]}})
                self.assertEqual(ISSUE.publication_bytes(final), final.encode())
        secrets = list(zip(SECRET_VALUES, (FINGERPRINT, FILE_NAME, FILE_NAME, SID, SID, *SECRET_VALUES[5:]),
                           strict=True)) + [
            (f'password="文言 {FILE_NAME}"', FILE_NAME),
            (f'password="文言 {FILE_NAME}', FILE_NAME),
            (f"Cookie: first=abc; second={SID}", SID),
            (f"Authorization: Basic {FINGERPRINT}", FINGERPRINT),
            (f"-----BEGIN PRIVATE KEY-----\n{FINGERPRINT}\n-----END PRIVATE KEY-----", FINGERPRINT),
        ]
        for index, (value, hidden) in enumerate(secrets):
            with self.subTest(refused=index), mock.patch.object(ISSUE, "gh") as gh:
                with self.assertRaises(ISSUE.ReportError) as exc:
                    ISSUE.post_report(None, {}, None, value)
                self.assertEqual(exc.exception.code, "secret")
                self.assertNotIn(hidden, str(exc.exception))
                self.assertNotIn(hidden, ISSUE.terminal_text(value))
                self.assertNotIn(hidden, ISSUE.cli_diagnostic("warning: " + value))
                gh.assert_not_called()

    def test_publication_inspection_rejects_credentials_split_by_controls(self):
        for char in ("\u200b","\u200c","\x00","\x7f","\u202e"):
            token=SECRET_VALUES[5][:3]+char+SECRET_VALUES[5][3:]
            values=(token,json.dumps({"note":token}),json.dumps({"to"+char+"ken":"fixture"}))
            for value in values:
                with self.subTest(codepoint=ord(char)),self.assertRaises(ISSUE.ReportError) as err:
                    ISSUE.publication_bytes(value)
                self.assertEqual(err.exception.code,"secret")
        for value in (json.dumps({"note":"日本語\u200b", "token":None}),
                      json.dumps({"note":'説明 {"token":"$EXAMPLE"}\u200b',"token":None})):
            self.assertEqual(ISSUE.publication_bytes(value),value.encode())

    def test_json_null_requires_a_valid_container_and_preserves_key_context(self):
        for data in ('{"token":null}', r'[{"\u0074oken":null}]',
                     '本文 {"token":null} と {"password":null}'):
            self.assertEqual(ISSUE.publication_bytes(data), data.encode())
            self.assertEqual(ISSUE.terminal_text(data), data)
        for data in (r'[{"\u0074oken":"\u0024{RUNTIME_KEY}"}]', '{"token":"$RUNTIME_KEY",}',
                     '{"token":null,}', '{"token":null', '{"token":\n null,}', 'token=null',
                     r'{"\u0074oken":"null"}', '{"token":null,"password":"fixture"}',
                     r'{"token":null,"note":"\u0067' + SECRET_VALUES[5][1:] + '"}'):
            with self.subTest(data=data), self.assertRaises(ISSUE.ReportError):
                ISSUE.publication_bytes(data)
            self.assertEqual(ISSUE.terminal_text(data), ISSUE.HIDDEN_LINE)

    def test_json_boundaries_in_mixed_text(self):
        safe = json.dumps({"note": '説明 {"token":"$EXAMPLE"} と " 引用', "token": None})
        unsafe = r'[{"任意":{"\u0074oken":"\u0024{EXAMPLE}"}}]'
        for prefix in ('', '記号 `"` ', '"説明" ', '" [broken] {} ', '前文\n```json\n', '{"broken": '):
            with self.subTest(prefix=prefix):
                self.assertTrue(ISSUE.has_secret(prefix + unsafe + ' 続き "'))
        for tail in (unsafe, SECRET_VALUES[5], r'{"note":"\u0067' + SECRET_VALUES[5][1:] + '"}'):
            self.assertTrue(ISSUE.has_secret('引用 " ' + safe + " " + tail))
        for value in ('記号 " ' + safe, safe + ' 後ろの "', '{"note":"' + FILE_NAME + '"} ' + safe,
                      '記号 " ' + safe + '\n```sh\napi_key="${RUNTIME_KEY}"\n```'):
            self.assertEqual(ISSUE.publication_bytes(value), value.encode())

    def test_json_candidate_scan_skips_consumed_values_and_bounds_retries(self):
        decode = json.JSONDecoder.raw_decode
        nested = json.dumps([{"note": '引用 {"token":"$EXAMPLE"}', "token": None}])
        with mock.patch.object(json.JSONDecoder, "raw_decode", autospec=True, side_effect=decode) as reader:
            self.assertFalse(ISSUE.has_secret('記号 " ' + (nested + " ") * 100))
            self.assertEqual(sum(call.args[1].startswith(("[", "{")) for call in reader.call_args_list), 100)
            reader.reset_mock()
            ambiguous = "[" * 200 + '{"note":"' + "a" * 4000
            self.assertTrue(ISSUE.has_secret(ambiguous))
            large_windows = [len(call.args[1]) for call in reader.call_args_list if len(call.args[1]) > 256]
            self.assertLessEqual(sum(large_windows), 8 * len(ambiguous))
        for padding in range(240, 258):
            value = '{"note":"' + 'x' * padding + r'\u65e5\u672c","token":null}'
            self.assertFalse(ISSUE.has_secret(value))
            self.assertTrue(ISSUE.has_secret(value.replace("null", '"$EXAMPLE"')))

    def test_split_display_and_diagnostic_keep_no_credential_fragments(self):
        pieces = ["password=fixtureHead:", "fixtureTail"]
        parts = [dict(type="text", text=part) for part in pieces]
        for kind, content in (("assistant", parts), ("user", [dict(type="tool_result", content=parts)]),
                              ("user", [dict(type="tool_result", content=p) for p in pieces])):
            with redirect_stdout(io.StringIO()) as output:
                ISSUE.claude_event(dict(type=kind, message=dict(content=content)))
            self.assertIn(ISSUE.HIDDEN_LINE, output.getvalue())
            for part in pieces:
                self.assertNotIn(part, output.getvalue())
        value = "".join(pieces)
        self.assertEqual(ISSUE.cli_diagnostic("warning: " + value), ISSUE.HIDDEN_LINE)
        self.assertEqual(ISSUE.terminal_text(ISSUE.error_text(ISSUE.Refused(value))), ISSUE.HIDDEN_LINE)
        self.assertFalse(ISSUE.public_metadata(value))

    def test_codex_event_displays_all_safe_items_or_one_notice(self):
        for kind, collection, field in (("file_change", "changes", "path"), ("todo_list", "items", "text")):
            for values, hidden in ((["docs/README.md", "試験完了"], False),
                                   (["password=fixtureHead!:", "fixtureTail"], True),
                                   (["pass", "word=", "fixtureHead!:fixtureTail"], True)):
                with self.subTest(kind=kind, hidden=hidden), redirect_stdout(io.StringIO()) as output:
                    item = {"type": kind, collection: [{field: v} for v in values]}
                    ISSUE.codex_event(dict(type="item.completed", item=item))
                    shown = output.getvalue()
                    self.assertEqual(shown.count(ISSUE.HIDDEN_LINE), int(hidden))
                    for fragment in values:
                        self.assertEqual(fragment in shown, not hidden)

    def test_sensitive_event_text_is_truncated(self):
        for value in ('前段\nISSUE_REPORT: {"a":"値"}\n続き',
                      '前段\nJSON {"schema_version":1}\n続き',
                      '前段\n値: {\\"schema_version\\":1}\n続き'):
            self.assertEqual(ISSUE.terminal_text(value), "前段")
        self.assertEqual(ISSUE.terminal_text("a\x1b[31m\ud800"), ISSUE.HIDDEN_LINE)
    def test_public_metadata_does_not_infer_model_format(self):
        self.assertTrue(ISSUE.public_metadata("provider/モデル[year]"))
        for value in ("x" * 201, "model\nforged", "sk-ant-api" + "x" * 40):
            self.assertFalse(ISSUE.public_metadata(value))

    def test_cli_stderr_is_fully_drained_before_selecting_diagnostics(self):
        limit = ISSUE.CLI_STDERR_BYTE_LIMIT
        for raw, expected in ((b"a"*limit, "a"*limit), (b"a"*(limit*3), ISSUE.HIDDEN_LINE),
                              (b"warn: \xff", ISSUE.HIDDEN_LINE)):
            stream = io.BytesIO(raw)
            self.assertEqual(ISSUE.read_cli_stderr(stream), expected)
            self.assertEqual(stream.read(), b"")

    def test_error_events_hide_unsafe_fragments_before_shortening(self):
        cases = [
            ("codex", {"type": "item.completed", "item": {"type": "error",
                       "message": "長"*500 + " password=fixtureHead", "error": {"message": "fixtureTail"}}}),
            ("codex", {"type": "turn.failed", "error": {"message": "fixtureHead\x1b[32m"}}),
            ("claude", {"type": "result", "is_error": True,
                        "errors": ["pass", "word=fixtureHead", "fixtureTail"]}),
            ("claude", {"type": "assistant", "error": "fixtureHead",
                        "message": {"content": [{"type": "text", "text": "ISSUE_REPORT: {}"}]}}),
        ]
        for cli, event in cases:
            with self.subTest(event=event), redirect_stdout(io.StringIO()) as output:
                getattr(ISSUE, cli + "_event")(event)
                self.assertIn(ISSUE.HIDDEN_LINE, output.getvalue())
                for fragment in ("fixtureHead", "fixtureTail", "ISSUE_REPORT", "長", "\x1b"):
                    self.assertNotIn(fragment, output.getvalue())

    def test_post_timeout_reads_back_only_complete_matching_receipts_without_retry(self):
        url = reference(identifier=300)
        body = "報告\n"
        row = {"id": 300, "html_url": url, "body": body,
               "issue_url": f"https://api.github.com/repos/{REPO}/issues/1"}
        options = SimpleNamespace(number=1)
        target = SimpleNamespace(repo=REPO)
        for name, receipt, readback, expected in (
            ("consistent", url + "\n", row, "SUCCESS"),
            ("fragment", url[:-1], None, ISSUE.UNKNOWN),
            ("no_line_ending", url, None, ISSUE.UNKNOWN),
            ("wrong_issue", reference(2, 300) + "\n", None, ISSUE.UNKNOWN),
            ("wrong_repo", reference(1, 300, "fixture/other") + "\n", None, ISSUE.UNKNOWN),
            ("wrong_body", url + "\n", {**row, "body": "不一致"}, ISSUE.UNKNOWN),
            ("wrong_id", url + "\n", {**row, "id": 301}, ISSUE.UNKNOWN),
            ("wrong_issue_url", url + "\n", {**row, "issue_url": reference(2)}, ISSUE.UNKNOWN),
            ("readback_failed", url + "\n", {}, ISSUE.UNKNOWN),
        ):
            responses = [subprocess.TimeoutExpired(["gh"], 40, output=receipt.encode())]
            if readback is not None:
                responses.append(subprocess.CompletedProcess([], int(not readback), json.dumps(readback).encode()))
            with self.subTest(case=name), mock.patch.object(ISSUE, "read_issue"), \
                 mock.patch.object(ISSUE, "gh", side_effect=responses) as gh:
                item = {}
                ISSUE.post_report(options, item, target, body)
                self.assertEqual(item["posting"], expected)
                self.assertEqual(gh.call_count, len(responses))
                self.assertEqual(gh.call_args_list[0].args[:2], ("issue", "comment"))
                if readback is not None:
                    self.assertEqual(gh.call_args_list[1].args[-1], f"repos/{REPO}/issues/comments/300")
                    if expected == ISSUE.UNKNOWN:
                        self.assertIn("sending gh timed out", item["error"])

    def test_gh_transport_errors_preserve_stage_and_uncertain_send(self):
        options, target = SimpleNamespace(number=1), SimpleNamespace(repo=REPO)
        issue = {"number": 1, "state": "OPEN", "url": reference().split("#")[0]}
        checked = subprocess.CompletedProcess([], 0, json.dumps(issue).encode(), b"")
        sent = subprocess.CompletedProcess([], 0, (reference(identifier=300) + "\n").encode(), b"")
        for error, expected in ((FileNotFoundError("fixture private"), "Cannot start gh"),
                                (subprocess.TimeoutExpired(["fixture private"], 40, output=b"fixture",
                                                           stderr=b"HTTP 403 fixture"), "gh timeout")):
            for stage, replies in (("Issue fetch", [error]), ("Destination recheck", [error]),
                                   ("Posting", [checked, error]), ("Readback", [checked, sent, error])):
                with self.subTest(error=expected, stage=stage), \
                     mock.patch.object(ISSUE, "run", side_effect=replies) as run:
                    item = {"stage": "Issue fetch", "posting": "NOT_POSTED"}
                    try:
                        if stage == "Issue fetch":
                            ISSUE.read_issue(target, 1)
                        else:
                            ISSUE.post_report(options, item, target, "試験報告")
                    except ISSUE.Refused as exc:
                        item["error"] = str(exc)
                    self.assertEqual(item["stage"], stage)
                    self.assertIn(expected, item["error"])
                    self.assertNotIn("fixture", item["error"])
                    self.assertNotIn("HTTP 403", item["error"])
                    self.assertEqual(item["posting"], ISSUE.UNKNOWN if len(replies) > 1 else "NOT_POSTED")
                    self.assertEqual(run.call_count, len(replies))

    def test_gh_stderr_limits_only_checked_single_lines(self):
        self.assertEqual(ISSUE.gh_stderr(b"gh: status\r\n"), "gh: status")
        self.assertEqual(ISSUE.gh_stderr(b""), "empty")
        self.assertEqual(ISSUE.gh_stderr(b"a"*401), "a"*399 + "…")
        for raw in (b"a"*ISSUE.GH_STDERR_BYTE_LIMIT + b"x", b"\xff", b"a\x00b", b"x\ny"):
            self.assertEqual(ISSUE.gh_stderr(raw), ISSUE.HIDDEN_LINE)


class ReportReadback(unittest.TestCase):
    def setUp(self):
        self.options=SimpleNamespace(number=1)
        self.target=ISSUE.Workspace(REPO,'/tmp',False)
        self.url=reference(identifier=300)
        self.body='合成報告\nISSUE_REPORT: {"schema_version":1,"result":"PARTIAL"}'
        self.row=dict(id=300,html_url=self.url,issue_url=f'https://api.github.com/repos/{REPO}/issues/1',body=self.body)
        self.sent=subprocess.CompletedProcess([],0,(self.url+'\n').encode(),b'')

    def response(self,row=None):
        return subprocess.CompletedProcess([],0,json.dumps(self.row if row is None else row).encode(),b'')

    def test_transient_failures_retry_same_get_and_preserve_original(self):
        failures=[subprocess.CompletedProcess([],1,b'',f'gh: unavailable (HTTP {code})'.encode()) for code in (408,500,502,503,504)]
        failures.extend((subprocess.TimeoutExpired(['gh'],40),ConnectionResetError(104,'fixture'),
                         subprocess.CompletedProcess([],1,b'',b'Get "https://api.github.com/": unexpected EOF')))
        for failure in failures:
            with self.subTest(failure=failure),mock.patch.object(ISSUE,'read_issue'), \
                 mock.patch.object(ISSUE,'gh',side_effect=[self.sent,failure,self.response()]) as gh, \
                 mock.patch.object(ISSUE.time,'sleep') as sleep:
                item=dict(final=self.body,work_result='PARTIAL')
                ISSUE.post_report(self.options,item,self.target,self.body)
                self.assertEqual(item['posting'],'SUCCESS');self.assertEqual(item['work_result'],'PARTIAL')
                self.assertEqual(item['report_sha256'],hashlib.sha256(self.body.encode()).hexdigest())
                self.assertEqual(gh.call_count,3);self.assertEqual(gh.call_args_list[0].kwargs['data'],self.body.encode())
                self.assertEqual(gh.call_args_list[1],gh.call_args_list[2])
                self.assertEqual(gh.call_args_list[1].args[-1],f'repos/{REPO}/issues/comments/300')
                self.assertEqual(sleep.call_args_list,[mock.call(1)])

    def test_transient_failure_budget_is_bounded(self):
        failures=[subprocess.CompletedProcess([],1,b'',f'gh: unavailable {n} (HTTP 503)'.encode()) for n in range(3)]
        with mock.patch.object(ISSUE,'read_issue'),mock.patch.object(ISSUE,'gh',side_effect=[self.sent,*failures]) as gh, \
             mock.patch.object(ISSUE.time,'sleep') as sleep:
            item={};ISSUE.post_report(self.options,item,self.target,self.body)
        self.assertEqual(item['posting'],ISSUE.UNKNOWN);self.assertEqual(item['stage'],'Readback')
        self.assertIn('unavailable 2',item['error']);self.assertEqual(gh.call_count,4)
        self.assertEqual(sleep.call_args_list,[mock.call(1),mock.call(2)])
        self.assertNotIn('report_comment_id',item)

    def test_permanent_errors_unclassified_failures_and_invalid_json_do_not_retry(self):
        failures=[subprocess.CompletedProcess([],1,b'',f'gh: denied (HTTP {code})'.encode()) for code in (400,401,403,404,410,422,429,501)]
        failures.extend((FileNotFoundError('fixture'),PermissionError('fixture'),subprocess.CompletedProcess([],1,b'',b''),
                         subprocess.CompletedProcess([],0,b'{',b''),subprocess.CompletedProcess([],0,b'[]',b''),
                         subprocess.CompletedProcess([],0,b'{"id":1,"id":2}',b''),
                         subprocess.CompletedProcess([],-15,b'',b'HTTP 503'),
                         subprocess.TimeoutExpired(['gh'],40,stderr=b'HTTP 403')))
        for failure in failures:
            with self.subTest(failure=failure),mock.patch.object(ISSUE,'read_issue'), \
                 mock.patch.object(ISSUE,'gh',side_effect=[self.sent,failure]) as gh,mock.patch.object(ISSUE.time,'sleep') as sleep:
                item={};ISSUE.post_report(self.options,item,self.target,self.body)
                self.assertEqual(item['posting'],ISSUE.UNKNOWN);self.assertEqual(gh.call_count,2);sleep.assert_not_called()

    def test_retry_still_rejects_destination_and_body_mismatches(self):
        transient=subprocess.CompletedProcess([],1,b'',b'HTTP 502')
        replies=[self.response({**self.row,**change}) for change in
                 ({'id':301},{'html_url':reference(2,300)},{'issue_url':f'https://api.github.com/repos/{REPO}/issues/2'},
                  {'body':self.body+' altered'})]
        replies.append(subprocess.CompletedProcess([],1,b'',b'HTTP 403'))
        for reply in replies:
            with self.subTest(reply=reply),mock.patch.object(ISSUE,'read_issue'), \
                 mock.patch.object(ISSUE,'gh',side_effect=[self.sent,transient,reply]) as gh,mock.patch.object(ISSUE.time,'sleep') as sleep:
                item={};ISSUE.post_report(self.options,item,self.target,self.body)
                self.assertEqual(item['posting'],ISSUE.UNKNOWN);self.assertEqual(gh.call_count,3)
                self.assertEqual(sleep.call_args_list,[mock.call(1)])

    def test_other_reads_and_posting_keep_single_attempt(self):
        failure=subprocess.CompletedProcess([],1,b'',b'HTTP 503')
        with mock.patch.object(ISSUE,'gh',return_value=failure) as gh,mock.patch.object(ISSUE.time,'sleep') as sleep:
            with self.assertRaises(ISSUE.Refused):ISSUE.read_issue(self.target,1)
            self.assertEqual(gh.call_count,1);sleep.assert_not_called()
        with mock.patch.object(ISSUE,'read_issue'),mock.patch.object(ISSUE,'gh',return_value=failure) as gh, \
             mock.patch.object(ISSUE.time,'sleep') as sleep:
            item={};ISSUE.post_report(self.options,item,self.target,self.body)
            self.assertEqual(item['posting'],ISSUE.UNKNOWN);self.assertEqual(gh.call_count,1);sleep.assert_not_called()

    def test_server_fetch_callback_keeps_existing_async_reconciliation(self):
        fetch=mock.Mock(side_effect=ISSUE.Refused('synthetic state read failure'))
        with mock.patch.object(ISSUE,'gh') as gh,mock.patch.object(ISSUE.time,'sleep') as sleep:
            with self.assertRaises(ISSUE.Refused):ISSUE.read_posted_comment(self.target,1,self.url,self.body,fetch=fetch)
            fetch.assert_called_once_with(300);gh.assert_not_called();sleep.assert_not_called()

    def test_interrupt_during_backoff_is_not_swallowed(self):
        failure=subprocess.CompletedProcess([],1,b'',b'HTTP 503')
        with mock.patch.object(ISSUE,'read_issue'),mock.patch.object(ISSUE,'gh',side_effect=[self.sent,failure]) as gh, \
             mock.patch.object(ISSUE.time,'sleep',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):ISSUE.post_report(self.options,{},self.target,self.body)
            self.assertEqual(gh.call_count,2)

    def test_retry_exhaustion_keeps_secret_diagnostics_hidden(self):
        failure=subprocess.CompletedProcess([],1,b'',b'HTTP 503 token=fixturePrivateValue')
        with mock.patch.object(ISSUE,'read_issue'),mock.patch.object(ISSUE,'gh',side_effect=[self.sent,*[failure]*3]) as gh, \
             mock.patch.object(ISSUE.time,'sleep'):
            item={};ISSUE.post_report(self.options,item,self.target,self.body)
        self.assertEqual(gh.call_count,4);self.assertEqual(item['posting'],ISSUE.UNKNOWN)
        self.assertNotIn('fixturePrivateValue',item['error']);self.assertIn(ISSUE.HIDDEN_LINE,item['error'])


class InstallationGuide(unittest.TestCase):
    """READMEの初回・更新共通の配置コマンドを一時HOMEで実行する。"""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="issue-guide-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.source = self.home / ".local/src/issue-runner/issue"
        self.source.parent.mkdir(parents=True)
        shutil.copy2(SCRIPT, self.source)
        self.destination = self.home / ".local/bin/issue"
        doc = SCRIPT.with_name("README.md").read_text()
        self.block = doc.split("### 3.2 配置\n", 1)[1].split("```sh\n", 1)[1].split("\n```", 1)[0]

    def test_documented_acquisition_checks_hash_and_refuses_overwrite(self):
        doc=SCRIPT.with_name('README.md').read_text()
        block=doc.split('### 3.1 初回配布物の取得と照合',1)[1].split('```sh\n',1)[1].split('\n```',1)[0]
        digest=hashlib.sha256(self.source.read_bytes()).hexdigest()
        block=block.replace('登録済みcommitの完全SHAへ置換','a'*40).replace('配布案内のSHA-256へ置換',digest)
        home=self.home/'download-home';home.mkdir();bin_path=self.home/'download-bin';bin_path.mkdir()
        gh=bin_path/'gh';gh.write_text('#!/bin/sh\ncat "$ISSUE_SOURCE_FIXTURE"\n');gh.chmod(0o755)
        env=dict(os.environ,HOME=str(home),PATH=str(bin_path)+':/usr/bin:/bin',ISSUE_SOURCE_FIXTURE=str(self.source))
        def run(script):return subprocess.run(['bash','--noprofile','--norc','-c',script],env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(run(block).returncode,0)
        target=home/'.local/src/issue-runner/issue';self.assertEqual(target.read_bytes(),self.source.read_bytes())
        self.assertNotEqual(run(block).returncode,0)
        target.unlink();wrong=block.replace(digest,'b'*64)
        self.assertNotEqual(run(wrong).returncode,0)
        self.assertFalse((home/'.local/bin/issue').exists())

    def invoke(self, shell):
        args = ["--noprofile", "--norc"] if shell == "bash" else ["-f"]
        return subprocess.run([shell, *args, "-c", self.block], cwd=self.home,
                              env=dict(os.environ, HOME=str(self.home), PATH="/usr/bin:/bin"),
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)

    def test_common_command_installs_and_overwrites(self):
        for shell in ("bash", "zsh"):
            with self.subTest(shell=shell):
                if not shutil.which(shell):
                    self.skipTest(shell)
                for operation in ("初回", "更新"):
                    if operation == "更新":
                        self.destination.write_bytes(b"old")
                    result = self.invoke(shell)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "🔗 ℹ️ [runner] Issue Runner " + ISSUE.VERSION)
                    self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())
                    self.assertEqual(self.destination.stat().st_mode & 0o777, 0o755)
                    self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])
                self.destination.unlink()
                self.destination.parent.rmdir()

    def test_failed_version_check_can_be_repaired_by_reinstalling(self):
        for shell in ("bash", "zsh"):
            with self.subTest(shell=shell):
                if not shutil.which(shell):
                    self.skipTest(shell)
                self.destination.parent.mkdir(exist_ok=True)
                self.destination.write_bytes(b"old")
                self.source.write_bytes(b"#!/usr/bin/env python3\nif (\n")
                self.assertNotEqual(self.invoke(shell).returncode, 0)
                self.assertEqual(self.destination.read_bytes(), self.source.read_bytes())
                shutil.copy2(SCRIPT, self.source)
                self.assertEqual(self.invoke(shell).returncode, 0)
                self.assertEqual(self.destination.read_bytes(), SCRIPT.read_bytes())


UPDATE_MOCK = r"""
import json,sys,os,select,time
from pathlib import Path
root=Path(os.environ["IR_FIXTURE"])
control=json.loads((root/"control.json").read_text())
if control.get('record_launches'):
 with (root/'calls.jsonl').open('a') as out:
  print(json.dumps(dict(tool=Path(sys.argv[0]).name,args=sys.argv[1:],cwd=str(Path.cwd()))),file=out)
sid="11111111-1111-4111-8111-111111111111"
codex="app-server" in sys.argv
if 'ISSUE_RUNNER_HOOK_CONTEXT' in os.environ:
 with (root/'hook-contexts.jsonl').open('a') as out:print(os.environ['ISSUE_RUNNER_HOOK_CONTEXT'],file=out)
users=[]
def emit(x):
 print(json.dumps(x),flush=True)
def complete():
 if control.get("crash"):sys.exit(7)
 text=control.get("final","更新反映済み\nISSUE_REPORT: "+json.dumps({"schema_version":1,"result":"PASS"}))
 for index in range(control.get("hook_stops",0)):
  if codex:
   emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=dict(type="agentMessage",id="draft-"+str(index),phase="final_answer",text="intermediate draft"))))
   run=dict(id="stop:0:/fixture/hooks.json",eventName="stop",executionMode="sync",scope="turn",status="blocked")
   if not control.get("missing_hook_evidence"):
    emit(dict(method="hook/started",params=dict(threadId=control.get("hook_thread",sid),turnId=control.get("hook_turn","turn-one"),run={**run,"status":"running"})))
    emit(dict(method="hook/completed",params=dict(threadId=control.get("hook_thread",sid),turnId=control.get("hook_turn","turn-one"),run=run)))
   emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=dict(type="hookPrompt",id="prompt-"+str(index),
             fragments=[dict(text="continue native work",hookRunId=run["id"])]))))
  else:
   emit(dict(type="assistant",session_id=sid,uuid="draft-"+str(index),parent_tool_use_id=None,message=dict(role="assistant",content=[dict(type="text",text="intermediate draft")])) )
   emit(dict(type="system",subtype="hook_response",session_id=sid,uuid="hook-event-"+str(index),hook_id="stop-"+str(index),hook_name="Stop",hook_event="Stop",
             stdout='{"decision":"block","reason":"continue native work"}',stderr="",output="native Hook diagnostic",exit_code=0,outcome="success"))
 for notice in control.get("before_result_events",[]):emit(notice)
 if codex:
  for notice in control.get("token_notifications",[]):emit(notice)
  if control.get("async_notice"):
   emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=dict(type="agentMessage",id="async-call",phase="final_answer",delivery="async",text="途中の確認"))))
  emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=dict(type="agentMessage",id="answer",phase="final_answer",text=text))))
  for notice in control.get("after_answer_events",[]):emit(notice)
  if control.get("ambiguous"):
   emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=dict(type="agentMessage",id="other",phase="final_answer",text="候補"))))
  emit(dict(method="turn/completed",params=dict(threadId=sid,turn=None if control.get("bad_turn") else dict(id="turn-one",
            status="failed" if control.get("codex_failed_turn") else "completed",
            error=dict(message="fixture failed turn") if control.get("codex_failed_turn") else None,
            items=control.get("completion_items",[dict(type="agentMessage",id="answer",phase="final_answer",text=text)])))))
 else:
  if control.get("multiple_results") and len(users)>1:
   emit(dict(type="result",subtype="success",is_error=False,session_id=sid,result="途中",
             user_message_uuids=users[:1],queued_turn_count=1,**control.get("interim_usage",{})))
   del users[:1]
  result=dict(type="result",subtype="success",is_error=False,session_id=sid,result=text,
            user_message_uuids=[] if control.get("missing_mapping") and len(users)>1 else
            list(users)+(["22222222-2222-4222-8222-222222222222"] if control.get("synthetic_result") else []))
  if control.get("no_input_references"):result.pop("user_message_uuids")
  if control.get("empty_result_reference"):result["user_message_uuids"]=[]
  if control.get("null_result_reference"):result["user_message_uuids"]=None
  if control.get("malformed_result_reference"):result["user_message_uuids"]=True
  if control.get("error_result"):
   result.update(subtype=control.get("error_result_subtype","error_during_execution"),is_error=True,
                 errors=["fixture provider error"],user_message_uuids=[])
  if control.get("singular_mismatch"):result["user_message_uuid"]="22222222-2222-4222-8222-222222222222"
  result.update(control.get("usage_result",{}))
  if control.get("internal_result_with_refs"):
   emit({**result,"origin":dict(kind="task-notification"),"result":"unrelated internal result"})
  if control.get("native_auto_final"):
   result.update(origin=dict(kind="auto-continuation"),terminal_reason=control.get("native_terminal_reason","completed"),num_turns=1)
   emit(dict(type="assistant",session_id=sid,parent_tool_use_id=None,user_message_uuids=list(users),
             origin=dict(kind="auto-continuation"),message=dict(role="assistant",content=[dict(type="text",text=text)])))
  elif control.get("hook_stops") and not control.get("missing_final_assistant") and not control.get("error_result"):
   emit(dict(type="assistant",session_id=sid,uuid="final-answer",parent_tool_use_id=None,
             message=dict(role="assistant",content=[dict(type="text",text=text)])))
  for notice in control.get("after_final_assistant_events",[]):emit(notice)
  emit(result)
deadline=None
while True:
 wait=max(0,deadline-time.monotonic()) if deadline else None
 ready,_,_=select.select([sys.stdin],[],[],wait)
 if not ready:
  complete()
  break
 raw=b""
 while not raw.endswith(b"\n"):
  part=os.read(0,1)
  if not part:break
  raw+=part
 if not raw:break
 row=json.loads(raw)
 if codex:
  method=row.get("method")
  result={}
  if method=="initialized":continue
  if method in ("thread/start","thread/resume"):
   result=dict(thread=dict(id=sid,turns=[dict(id="prior-turn",status="completed")] if method=="thread/resume" else []),model=control.get("model","fixture-model"))
   result["thread"].update(control.get("thread_settings",{}))
   result.update(control.get("thread_response_settings",{}))
  if method=="turn/start":
   result=dict(turn=dict(id="turn-one"))
   deadline=time.monotonic()+1.8
  if method=="turn/steer":
   result=dict(turnId="turn-one")
   users.append(row["params"]["clientUserMessageId"])
   with (root/"updates.txt").open("a") as f:print(json.dumps(row),file=f)
  if method=="initialize" and control.get("codex_reject"):
   emit(dict(id=row["id"],error=dict(code=-32600,message="fixture RPC denied")))
   continue
  if control.get("startup_notice") == method:
   emit(dict(method="mcpServer/startupStatus/updated",params=dict(threadId=sid,name="fixture",status="starting")))
  response_id=True if control.get("boolean_response_id") else 999999 if control.get("wrong_response_id") else row["id"]
  if method=="turn/steer" and control.get("lost_update_ack"):continue
  if method=="turn/steer" and control.get("reject_update"):
   emit(dict(id=response_id,error=dict(code=-32000,message="fixture steer refused")));continue
  if method=="turn/steer" and control.get("wrong_update_turn"):result["turnId"]="other-turn"
  if method=="thread/resume" and "token_baseline" in control and control.get("baseline_before_response"):
   emit(dict(method="thread/tokenUsage/updated",params=dict(threadId=sid,turnId="prior-turn",tokenUsage=dict(total=control["token_baseline"]))))
  if method in ("thread/start","thread/resume"):
   for extra in control.get("thread_events_before_response",[]):emit(extra)
  emit(dict(id=response_id,result=None if control.get("bad_result") else result))
  if method in ("thread/start","thread/resume"):
   for extra in control.get("thread_events_after_response",[]):emit(extra)
  if method=="thread/resume" and "token_baseline" in control and not control.get("baseline_before_response") and not control.get("late_baseline"):
   emit(dict(method="thread/tokenUsage/updated",params=dict(threadId=sid,turnId="prior-turn",tokenUsage=dict(total=control["token_baseline"]))))
  if method=="turn/start" and control.get("bad_params"):
   emit(dict(method="error",params=None))
  if method=="turn/start" and control.get("bad_item"):
   emit(dict(method="item/completed",params=dict(threadId=sid,turnId="turn-one",item=None)))
  if method=="turn/start" and control.get("request_as_completion"):
   emit(dict(id=999,method="turn/completed",params=dict(threadId=sid,turn=dict(id="turn-one",status="completed",items=[]))))
  if method=="turn/start" and control.get("codex_subagents"):
   child="22222222-2222-4222-8222-222222222222"
   if not control.get("late_child_identity"):
    emit(dict(method="thread/started",params=dict(thread=dict(id=child,source=dict(subAgent=dict(thread_spawn=dict(parent_thread_id=sid,depth=1)))))))
   emit(dict(method="turn/started",params=dict(threadId=child,turn=dict(id="child-turn"))))
   if control.get("late_child_identity"):
    emit(dict(method="thread/started",params=dict(thread=dict(id=child,source=dict(subAgent=dict(thread_spawn=dict(parent_thread_id=sid,depth=1)))))))
   emit(dict(method="item/completed",params=dict(threadId=child,turnId="child-turn",item=dict(type="agentMessage",id="answer",phase="final_answer",text="child private report"))))
   emit(dict(method="turn/completed",params=dict(threadId=child,turn=dict(id="child-turn",status="completed",items=[]))))
   emit(dict(method="mcpServer/startupStatus/updated",params=dict(threadId=None,name="fixture",status="ready")))
   emit(dict(method="warning",params=dict(threadId=None,message="fixture app warning")))
  if method=="turn/start":
   for extra in control.get("codex_events",[]):emit(extra)
   if control.get("child_only"):sys.exit(0)
  if method=="turn/start" and control.get("quota_events"):
   for percent in (40,80,80,90,100):
    emit(dict(method="account/rateLimits/updated",params=dict(rateLimits=dict(limitId="codex",primary=dict(usedPercent=percent,windowDurationMins=300,resetsAt=2000000000),secondary=dict(usedPercent=30,windowDurationMins=10080,resetsAt=2000100000)))))
  if method=="turn/start" and any(control.get(k) for k in ("codex_retry","codex_fatal","codex_wrong_turn_retry")):
   emit(dict(method="error",params=dict(threadId=sid,turnId="other-turn" if control.get("codex_wrong_turn_retry") else "turn-one",
                                       willRetry=not control.get("codex_fatal"),
                                       error=dict(message="fixture reconnecting",additionalDetails="native retry"))))
 else:
  if not users:emit(dict(type="command_lifecycle",session_id=sid))
  if not users:
   for extra in control.get("claude_before_init",[]):emit(extra)
  init_sid="22222222-2222-4222-8222-222222222222" if users and control.get("wrong_init") else sid
  emit(dict(type="system",subtype="init",session_id=init_sid,**control.get("claude_init",{})))
  users.append(row["uuid"])
  if not control.get("lost_ack") and not (control.get("lost_update_ack") and len(users)>1):
   emit(dict(type="user",isReplay=True,uuid=row["uuid"],session_id=sid))
  if control.get("extra_replay"):
   extra=dict(type="user",isReplay=True,isSynthetic=control["extra_replay"]=="synthetic",
             uuid="22222222-2222-4222-8222-222222222222",session_id=sid,parent_tool_use_id=None,
             message=dict(role="user",content="private replay fixture\u200c"))
   if control["extra_replay"]=="native":
    extra.pop("isSynthetic")
    extra["origin"]=dict(kind="task-notification")
   emit(extra)
   if control.get("replay_only"):sys.exit(0)
  for extra in control.get("claude_events",[]):emit(extra)
  if control.get("only_notices"):sys.exit(0)
  if control.get("claude_subagents"):
   for event in control["claude_subagents"]:
    emit({**event,"session_id":"22222222-2222-4222-8222-222222222222","parent_tool_use_id":"toolu_fixture_child","uuid":row["uuid"]})
   if control.get("child_only"):sys.exit(0)
  if control.get("quota_events"):
   for utilization in (.4,.8,.8,.9,1):
    emit(dict(type="rate_limit_event",session_id=sid,rate_limit_info=dict(status="allowed",rateLimitType="five_hour",utilization=utilization,resetsAt=2000000000,
              unifiedWindows=dict(five_hour=dict(utilization=utilization,resetsAt=2000000000),seven_day=dict(utilization=.3,resetsAt=2000100000)))))
  if control.get("foreign_result"):
   emit(dict(type="result",subtype="success",is_error=False,session_id=sid,num_turns=0,
             origin=dict(kind="task-notification"),result="Foreign task report\nISSUE_REPORT: "+json.dumps({"schema_version":1,"result":"PASS"})))
   if control.get("foreign_only"):sys.exit(0)
  if deadline is not None:
   with (root/"updates.txt").open("a") as f:print(json.dumps(row),file=f)
  deadline=time.monotonic()+control.get("completion_delay",1.8)
 (root/"active").write_text("ready")
for extra in control.get("after_final",[]):emit(extra)
# 終端後はstdinのEOFを待つ。追加のモデル要求はない。
sys.stdin.read()
"""


class Updates(Fixture):
    """通知機能の試験だけを、既存の合成環境で実行する。"""

    def start_updates(self, cli, *args):
        (self.base/"active").unlink(missing_ok=True)
        for name in ("codex", "claude"):
            (self.bin / name).write_text(f"#!{sys.executable}\n" + UPDATE_MOCK)
        output = tempfile.TemporaryFile()
        self.addCleanup(output.close)
        extra, descriptors = self.usage_channel_args()
        proc = subprocess.Popen([sys.executable, "-B", str(SCRIPT), *extra, "1", "--cli", cli, *args], cwd=self.root, env=self.env,
                                pass_fds=descriptors,
                                stdout=output, stderr=subprocess.STDOUT)
        def cleanup():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
        self.addCleanup(cleanup)
        deadline=time.monotonic()+5
        while not (self.base/"active").exists() and proc.poll() is None and time.monotonic()<deadline:
            time.sleep(0.02)
        time.sleep(0.1)
        return proc, output

    def finish_updates(self, proc, output):
        proc.wait(timeout=8)
        output.seek(0)
        text = output.read().decode()
        self.assertEqual(proc.returncode, 0, text)
        self.assertIn("GitHub report: posted and verified", text)
        self.assert_runner_prefix(text, "fixture/one#1")
        self.assertNotIn("（追加通知受付）", text)
        self.assertEqual(len(self.posts()), 1)
        return text

    def check_report_readback_retry(self,cli):
        self.control(readback_failures=1,record_launches=True)
        proc,output=self.start_updates(cli)
        text=self.finish_updates(proc,output)
        self.assertIn('Work result: PASS',text)
        self.assertEqual(len(self.launches()),1)
        reads=[row for row in self.calls() if row['tool']=='gh' and row['args'][0]=='api']
        self.assertEqual(len(reads),2);self.assertEqual(reads[0]['args'],reads[1]['args'])

    def test_codex_update_path_creates_no_temporary_directory(self):
        for name in ("codex", "claude"):
            (self.bin / name).write_text(f"#!{sys.executable}\n" + UPDATE_MOCK)
        program=("import sys;from unittest import mock;sys.path.insert(0,"+repr(str(SCRIPT.parent))+");import test_issue as t\n"
                 "with mock.patch.object(t.ISSUE.tempfile,'TemporaryDirectory',side_effect=OSError('unexpected temporary directory')):\n"
                 "    sys.exit(t.ISSUE.main(sys.argv[1:]))")
        result=subprocess.run([sys.executable,"-B","-c",program,"1","--cli","codex"],cwd=self.root,env=self.env,
                              capture_output=True,text=True,timeout=12)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(len(self.posts()),1)

    def test_codex_update_path_readback_recovers_without_another_cli_or_post(self):
        self.check_report_readback_retry('codex')

    def test_claude_update_path_readback_recovers_without_another_cli_or_post(self):
        self.check_report_readback_retry('claude')

    def test_codex_late_conflicting_final_is_refused_at_eof(self):
        for identifier in ("answer","other-answer"):
            with self.subTest(identifier=identifier):
                late=dict(method="item/completed",params=dict(threadId=SID,turnId="turn-one",
                          item=dict(type="agentMessage",id=identifier,phase="final_answer",text="late conflicting final")))
                self.control(after_final=[late])
                proc,output=self.start_updates("codex")
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())

    def test_codex_late_duplicates_and_auxiliary_notices_keep_original(self):
        final="最終応答原文\r\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL"))
        rows=[dict(method="item/completed",params=dict(threadId=SID,turnId="turn-one",item=dict(type="agentMessage",id="answer",phase="final_answer",text=final))),
              dict(method="item/completed",params=dict(threadId=SID,turnId="turn-one",item=dict(type="agentMessage",id="async",delivery="async",phase="final_answer",text="private async report"))),
              dict(method="item/completed",params=dict(threadId=OTHER,turnId="other-turn",item=dict(type="agentMessage",id="answer",phase="final_answer",text="private child report"))),
              dict(method="mcpServer/startupStatus/updated",params=dict(threadId=SID,name="fixture",status="ready"))]
        self.control(final=final,after_final=rows)
        proc,output=self.start_updates("codex")
        text=self.finish_updates(proc,output)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
        self.assertNotIn("private async report",text)
        self.assertNotIn("private child report",text)

    def test_codex_scoped_warnings_and_tool_failures_keep_outcome_separate(self):
        rows=[dict(method="warning",params=dict(threadId=SID,message="fixture scoped warning")),
              dict(method="warning",params=dict(threadId=OTHER,message="private foreign warning")),
              dict(method="configWarning",params=dict(summary="fixture configuration warning",details="fixture configuration details")),
              dict(method="mcpServer/startupStatus/updated",params=dict(threadId=SID,name="fixture",status="failed",error="fixture MCP startup failure")),
              dict(method="item/completed",params=dict(threadId=SID,turnId="turn-one",item=dict(type="mcpToolCall",id="mcp",status="failed",error=dict(message="fixture MCP tool failure"))))]
        self.control(codex_events=rows)
        proc,output=self.start_updates("codex")
        text=self.finish_updates(proc,output)
        for marker in ("fixture scoped warning","fixture configuration warning","fixture configuration details","fixture MCP startup failure","fixture MCP tool failure"):
            self.assertIn(marker,text)
        self.assertNotIn("private foreign warning",text)
        self.assertIn("Work result: PASS",text)
        self.assertNotIn("fixture MCP tool failure",(self.base/"posted.txt").read_text())

    def test_claude_important_notices_never_complete_parent_or_change_report(self):
        rows=[dict(type="system",subtype="informational",level="warning",content="fixture warning",session_id=SID),
              dict(type="system",subtype="session_writes_lost",error_code="ENOSPC",lost=["transcript"],session_id=SID),
              dict(type="system",subtype="worker_shutting_down",reason="host_exit",session_id=SID),
              dict(type="system",subtype="permission_denied",tool_name="Bash",message="fixture denied",session_id=SID)]
        final="当回の原文\r\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL"))
        self.control(final=final,claude_before_init=rows,claude_events=rows,after_final=rows)
        proc,output=self.start_updates("claude")
        text=self.finish_updates(proc,output)
        for marker in ("fixture warning","ENOSPC","host_exit","fixture denied"):
            self.assertIn(marker,text)
        self.assertIn("Work result: PARTIAL",text)
        self.assertNotIn("CLI received the update",text)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
        self.assertNotIn("fixture warning",(self.base/"posted.txt").read_text())

    def test_claude_notices_cannot_replace_receipt_or_final(self):
        notice=dict(type="system",subtype="informational",level="warning",content="fixture warning",session_id=SID)
        for setting in ("lost_ack","only_notices"):
            with self.subTest(setting=setting):
                self.control(claude_events=[notice],**{setting:True})
                proc,output=self.start_updates("claude")
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())

    def test_claude_foreign_failed_result_is_labeled_as_internal(self):
        failed=dict(type="result",session_id=SID,uuid=OTHER,origin=dict(kind="task-notification"),
                    subtype="error_during_execution",is_error=True,errors=["fixture internal failure"],user_message_uuids=[])
        self.control(claude_events=[failed])
        proc,output=self.start_updates("claude")
        text=self.finish_updates(proc,output)
        self.assertIn("Finished: Claude Code internal turn | ❌ Failed",text)
        self.assertNotIn("Finished: Claude Code turn | ❌ Failed",text)
        self.assertIn("fixture internal failure",text)
        self.assertIn("Work result: PASS",text)

    def test_update_both_clis_and_duplicate(self):
        for cli in ("codex", "claude"):
            with self.subTest(cli=cli):
                self.control()
                proc, output = self.start_updates(cli)
                self.control(body="日本語の追加\n次の行\n")
                shown = self.invoke("1", "--notify")
                self.assertIn("Update accepted (CLI receipt unconfirmed)", shown)
                self.assert_runner_prefix(shown, "fixture/one#1")
                self.assertIn("not delivered again", self.invoke("1", "--notify"))
                self.finish_updates(proc, output)
                content=(self.base/"updates.txt").read_text()
                self.assertEqual(len(content.splitlines()),1)
                self.assertIn("日本語の追加", json.dumps(json.loads(content),ensure_ascii=False))
                (self.base/"updates.txt").unlink()
                (self.base/"calls.jsonl").unlink()

    def test_subagent_events_do_not_close_parent_or_replace_its_report(self):
        child = [dict(type="tool_progress",tool_use_id="toolu_bash",tool_name="Bash",elapsed_time_seconds=30),
                 dict(type="user",isReplay=True,message=dict(role="user",content="child private prompt")),
                 dict(type="assistant",message=dict(role="assistant",content=[dict(type="text",text="child private report")])),
                 dict(type="user",message=dict(role="user",content=[dict(type="tool_result",content="child tool output",is_error=False)]))]
        final = "親の原文\r\nISSUE_REPORT: " + json.dumps(dict(schema_version=1,result="PARTIAL"))
        for cli in ("codex","claude"):
            with self.subTest(cli=cli):
                self.control(codex_subagents=True,claude_subagents=child,final=final)
                proc,output = self.start_updates(cli)
                self.control(body="子の作業中も親へ追加指示")
                self.invoke("1","--notify")
                text = self.finish_updates(proc,output)
                self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
                self.assertNotIn("child private",text)
                self.assertNotIn("child private",(self.base/"posted.txt").read_text())
                self.assertIn("Work result: PARTIAL",text)
                (self.base/"calls.jsonl").unlink()

    def test_codex_child_start_can_precede_relationship_notifications(self):
        self.control(codex_subagents=True,late_child_identity=True)
        proc,output=self.start_updates("codex")
        text=self.finish_updates(proc,output)
        self.assertNotIn("child private report",text+(self.base/"posted.txt").read_text())

    def test_quota_events_show_each_threshold_once_and_keep_single_report(self):
        for cli in ("codex","claude"):
            with self.subTest(cli=cli):
                self.control(quota_events=True)
                proc,output = self.start_updates(cli)
                text = self.finish_updates(proc,output)
                for remaining in (60,20,10,0):
                    self.assertEqual(text.count(f"5h / {remaining}% remaining"),1)
                self.assertEqual(text.count("7d / 70% remaining"),1)
                self.assertIn("resets ",text)
                self.assertNotIn("Usage:",(self.base/"posted.txt").read_text())
                (self.base/"calls.jsonl").unlink()

    def test_child_only_reports_and_child_receipts_never_complete_parent(self):
        child = [dict(type="user",isReplay=True,message=dict(role="user",content="child prompt")),
                 dict(type="assistant",message=dict(role="assistant",content=[dict(type="text",text="child answer")]))]
        for cli, missing_ack in (("codex",False),("claude",False),("claude",True)):
            with self.subTest(cli=cli,missing_ack=missing_ack):
                self.control(codex_subagents=True,claude_subagents=child,child_only=not missing_ack,lost_ack=missing_ack)
                proc,output = self.start_updates(cli)
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())

    def test_codex_foreign_completion_cannot_replace_parent_report(self):
        event=dict(method="turn/completed",params=dict(threadId=OTHER,turn=dict(id="child-turn",status="completed",items=[])))
        self.control(codex_events=[event])
        proc,output=self.start_updates("codex")
        self.finish_updates(proc,output)
        self.assertTrue((self.base/"posted.txt").read_text().endswith(json.dumps(REPORT)))

    def test_codex_parentless_completion_never_posts(self):
        event=dict(method="turn/completed",params=dict(threadId=None,turn=dict(id="turn-one",status="completed",items=[])))
        self.control(codex_events=[event])
        proc,output=self.start_updates("codex")
        self.assertEqual(proc.wait(timeout=8),3)
        output.seek(0)
        text=output.read().decode()
        self.assertIn("Invalid Codex notification thread ID",text)
        self.assertIn("method=turn/completed",text)
        self.assertFalse(self.posts())

    def test_codex_parent_turn_start_and_started_item_cannot_cross_turns(self):
        events=(dict(method="turn/started",params=dict(threadId=SID,turn=dict(id="other-turn"))),
                dict(method="item/started",params=dict(threadId=SID,turnId="other-turn",item=dict(type="commandExecution",command="private"))))
        for event in events:
            with self.subTest(method=event["method"]):
                self.control(codex_events=[event])
                proc,output=self.start_updates("codex")
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())

    def test_updates_complete_without_notifications(self):
        for cli in ("codex", "claude"):
            self.control()
            proc, output = self.start_updates(cli)
            self.finish_updates(proc, output)
            (self.base/"calls.jsonl").unlink()

    def test_codex_mcp_startup_before_thread_response_keeps_current_run(self):
        for method in ("initialize","thread/start","thread/resume"):
            with self.subTest(before_response=method):
                self.control(startup_notice=method)
                args=("--resume",SID) if method=="thread/resume" else ()
                proc,output = self.start_updates("codex",*args)
                self.finish_updates(proc,output)
                self.assertEqual(sum(row["args"][-1:]==["repos/fixture/one/issues/comments/300"] for row in self.calls()),1)
                (self.base/"calls.jsonl").unlink()

    def test_codex_retry_notification_keeps_native_turn_running(self):
        self.control(codex_retry=True)
        proc, output = self.start_updates("codex")
        self.control(body="再試行中の追加指示")
        self.invoke("1","--notify")
        text = self.finish_updates(proc, output)
        self.assertIn("fixture reconnecting", text)
        self.assertNotIn("CLI cleanup:", text)

    def test_parent_model_capacity_stops_only_current_native_child_without_post(self):
        for cli, event in (
            ("codex", dict(method="error", params=dict(threadId=SID, turnId="turn-one", willRetry=True,
                error=dict(codexErrorInfo="serverOverloaded", message="Selected model is at capacity. Please try a different model.")))),
            ("claude", dict(type="system", subtype="api_retry", session_id=SID, error="overloaded", error_status=529)),
        ):
            with self.subTest(cli=cli):
                self.control(**{cli + "_events": [event]})
                proc, output = self.start_updates(cli)
                self.assertEqual(proc.wait(timeout=8), 3)
                output.seek(0); text = output.read().decode()
                self.assertIn("Model capacity unavailable", text)
                self.assertIn("no automatic model switch or rerun", text)
                self.assertIn(SID, text)
                self.assertIn("CLI cleanup:", text)
                self.assertIn("GitHub report: not sent", text)
                self.assertFalse(self.posts())

    def test_noncapacity_retry_and_child_capacity_do_not_stop_parent(self):
        for cli, fields in (
            ("codex", dict(codex_events=[dict(method="error", params=dict(threadId=SID, turnId="turn-one", willRetry=True,
                error=dict(codexErrorInfo="rateLimitExceeded", message="fixture retry")))])),
            ("codex", dict(codex_events=[
                dict(method="thread/started",params=dict(thread=dict(id=OTHER,source=dict(subAgent=dict(thread_spawn=dict(parent_thread_id=SID,depth=1)))))),
                dict(method="error",params=dict(threadId=OTHER,turnId="child-turn",willRetry=True,
                    error=dict(codexErrorInfo="serverOverloaded",message="child capacity")))])),
            ("claude", dict(claude_events=[dict(type="system", subtype="api_retry", session_id=SID,
                error="server_error", error_status=503)])),
            ("claude", dict(claude_subagents=[dict(type="assistant", error="server_error",
                message=dict(content=[dict(type="text", text="Selected model is at capacity. Please try a different model.")]))])),
        ):
            with self.subTest(cli=cli, fields=fields):
                self.control(**fields)
                proc, output = self.start_updates(cli)
                text = self.finish_updates(proc, output)
                self.assertNotIn("Model capacity unavailable", text)
                (self.base / "calls.jsonl").unlink()

    def test_codex_fatal_retry_mismatch_failed_turn_and_rpc_errors_never_post(self):
        for setting,reason in (("codex_fatal","Codex error notification"),
                               ("codex_wrong_turn_retry","does not match the active turn"),
                               ("codex_failed_turn","fixture failed turn"),("codex_reject","fixture RPC denied")):
            with self.subTest(setting=setting):
                self.control(**{setting:True})
                proc,output = self.start_updates("codex")
                self.assertEqual(proc.wait(timeout=8),3)
                output.seek(0)
                text = output.read().decode()
                self.assertIn(reason,text)
                self.assertFalse(self.posts())
                if setting=="codex_wrong_turn_retry":
                    self.assertIn("turn_match=False",text)
                    self.assertNotIn("fixture reconnecting",text)
                if setting=="codex_reject":self.assertIn("RPC code -32600",text)

    def test_codex_unknown_boolean_response_and_server_request_ids_are_not_receipts(self):
        for setting in ("wrong_response_id","boolean_response_id","request_as_completion","bad_result","bad_params","bad_item","bad_turn"):
            with self.subTest(setting=setting):
                self.control(**{setting:True})
                proc,output = self.start_updates("codex")
                self.assertEqual(proc.wait(timeout=8),3)
                output.seek(0)
                text = output.read().decode()
                self.assertIn("request_id=",text)
                self.assertNotIn("Traceback",text)
                self.assertFalse(self.posts())

    def test_claude_foreign_result_cannot_replace_initial_input_report(self):
        final = "当回の原文\r\nISSUE_REPORT: " + json.dumps(dict(schema_version=1,result="PARTIAL"))
        self.control(foreign_result=True,final=final)
        proc, output = self.start_updates("claude")
        self.control(body="別由来の結果の後も追加指示")
        self.invoke("1","--notify")
        text = self.finish_updates(proc, output)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
        self.assertNotIn("Foreign task report", (self.base/"posted.txt").read_text())
        self.assertNotIn("Foreign task report", text)

    def test_claude_foreign_only_result_and_conflicting_singular_reference_never_post(self):
        for setting in ("foreign_only","singular_mismatch"):
            with self.subTest(setting=setting):
                self.control(foreign_result=setting=="foreign_only",**{setting:True})
                proc,output = self.start_updates("claude")
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())

    def test_claude_synthetic_replay_is_not_a_runner_receipt(self):
        final = "合成通知後の原文\r\nISSUE_REPORT: " + json.dumps(dict(schema_version=1,result="PARTIAL"))
        self.control(extra_replay="synthetic", final=final)
        proc, output = self.start_updates("claude")
        text = self.finish_updates(proc, output)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
        self.assertIn("Work result: PARTIAL", text)
        self.assertNotIn("private replay fixture", text)
        self.assertNotIn("CLI received the update", text)

    def test_claude_native_replay_preserves_parent_report_and_update_receipt(self):
        final="内部通知後の原文\r\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL"))
        self.control(extra_replay="native",foreign_result=True,final=final)
        proc,output=self.start_updates("claude")
        self.control(body="内部通知後も親へ追加指示")
        self.invoke("1","--notify")
        text=self.finish_updates(proc,output)
        posted=(self.base/"posted.txt").read_bytes()
        self.assertTrue(posted.endswith(final.encode()))
        self.assertIn("Work result: PARTIAL",text)
        self.assertEqual(text.count("CLI received the update (work completion unconfirmed)"),1)
        self.assertEqual(sum(row["args"][-1:]==["repos/fixture/one/issues/comments/300"] for row in self.calls()),1)
        for private in ("private replay fixture","Foreign task report","\u200c"):
            self.assertNotIn(private,text+posted.decode())

    def test_claude_native_replay_cannot_replace_receipt_final_or_result_input(self):
        for setting in ("lost_ack","synthetic_result","replay_only"):
            with self.subTest(setting=setting):
                self.control(extra_replay="native",**{setting:True})
                proc,output=self.start_updates("claude")
                self.assertEqual(proc.wait(timeout=8),3)
                output.seek(0)
                text=output.read().decode()
                self.assertIn("Cannot correlate updates and final response" if setting=="replay_only"
                              else "completion response and receipt UUID mismatch",text)
                self.assertNotIn("Unknown Claude Code receipt UUID",text)
                self.assertNotIn("private replay fixture",text)
                self.assertNotIn("CLI received the update",text)
                self.assertFalse(self.posts())

    def test_claude_unknown_replay_shows_safe_diagnostic_and_cleanup_cause(self):
        self.control(extra_replay="ordinary")
        proc, output = self.start_updates("claude")
        self.assertEqual(proc.wait(timeout=8),3)
        output.seek(0)
        text = output.read().decode()
        self.assertIn("Unknown Claude Code receipt UUID", text)
        self.assertIn("uuid=" + OTHER, text)
        self.assertIn("session_match=True", text)
        self.assertIn("synthetic=false", text)
        self.assertIn("pending=1; acked=1", text)
        self.assertIn("CLI cleanup: Runner requested child termination", text)
        self.assertNotIn("private replay fixture", text)
        self.assertNotIn("\u200c", text)
        self.assertFalse(self.posts())

    def test_claude_synthetic_replay_cannot_replace_ack_or_result_input(self):
        for setting in ("lost_ack", "synthetic_result", "empty_result_reference", "null_result_reference", "malformed_result_reference"):
            with self.subTest(setting=setting):
                self.control(extra_replay="synthetic", **{setting:True})
                proc, output = self.start_updates("claude")
                self.assertEqual(proc.wait(timeout=8),3)
                output.seek(0)
                text = output.read().decode()
                self.assertIn("Invalid Claude Code result input references" if setting in ("malformed_result_reference","empty_result_reference","null_result_reference")
                              else "completion response and receipt UUID mismatch", text)
                self.assertIn("event=result", text)
                self.assertIn("result_inputs=[", text)
                self.assertNotIn("private replay fixture", text)
                self.assertFalse(self.posts())

    def test_claude_initial_result_without_reference_fields_keeps_verified_input(self):
        self.control(extra_replay="synthetic", no_input_references=True)
        proc, output = self.start_updates("claude")
        self.finish_updates(proc, output)
        self.assertTrue((self.base/"posted.txt").read_text().endswith(json.dumps(REPORT)))

    def test_claude_failed_result_preserves_native_error_before_reference_rejection(self):
        for subtype in ("error_during_execution", "success"):
            with self.subTest(subtype=subtype):
                self.control(error_result=True,error_result_subtype=subtype)
                proc, output = self.start_updates("claude")
                self.assertEqual(proc.wait(timeout=8),3)
                output.seek(0)
                text = output.read().decode()
                progress, summary, _ = text.split(ISSUE.SUMMARY_RULE)
                for part in (progress, summary):
                    self.assertIn("fixture provider error", part)
                    self.assertIn(f"subtype={subtype}, is_error=true", part)
                    self.assertNotIn("❌ Failed: success", part)
                self.assertIn("Claude Code reported execution failure", summary)
                self.assertNotIn("receipt UUID mismatch", summary)
                self.assertFalse(self.posts())

    def test_missing_claude_mapping_never_posts(self):
        self.control(missing_mapping=True)
        proc, output = self.start_updates("claude")
        self.control(body="変更", missing_mapping=True)
        self.invoke("1","--notify")
        self.assertEqual(proc.wait(timeout=8),3)
        output.seek(0)
        self.assertIn("result input references",output.read().decode())
        self.assertFalse(self.posts())

    def test_notify_absent_wrong_issue_and_invalid_fetch(self):
        self.invoke("1", "--notify", expected=2)
        self.assertFalse(self.launches())
        proc, output = self.start_updates("codex")
        self.invoke("2", "--notify", expected=2)
        self.control(state="CLOSED")
        self.invoke("1", "--notify", expected=2)
        self.control()
        self.finish_updates(proc, output)

    def test_multiple_updates_preserve_order_and_socket_disappears(self):
        for cli in ("codex", "claude"):
            self.control()
            proc, output = self.start_updates(cli)
            for body in ("第一の追加\n日本語", "第二の追加"):
                self.control(body=body)
                self.invoke("1", "--notify")
            self.finish_updates(proc, output)
            rows=[json.loads(line) for line in (self.base/"updates.txt").read_text().splitlines()]
            self.assertEqual(len(rows),2)
            self.assertIn("第一",json.dumps(rows[0],ensure_ascii=False))
            self.assertIn("第二",json.dumps(rows[1],ensure_ascii=False))
            self.invoke("1", "--notify", expected=2)
            (self.base/"updates.txt").unlink()
            (self.base/"calls.jsonl").unlink()

    def test_socket_exclusivity_and_wrong_execution_are_rejected(self):
        import socket
        self.control()
        proc, output = self.start_updates("codex")
        duplicate = subprocess.run([sys.executable,"-B",str(SCRIPT),"1","--accept-updates"],
                                   cwd=self.root,env=self.env,capture_output=True,timeout=5)
        self.assertEqual(duplicate.returncode,2)
        target=SimpleNamespace(root=str(self.root),repo=REPO)
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(ISSUE.update_address(target,1))
            with connection.makefile("rwb") as stream:
                hello=ISSUE.wire_read(stream)
                ISSUE.wire_send(stream,dict(run=OTHER,root=str(self.root),repo=REPO,number=1,body="誤配送"))
                self.assertEqual(ISSUE.wire_read(stream)["status"],"rejected")
        self.finish_updates(proc,output)

    def test_report_controls_post_unchanged_in_update_mode(self):
        for cli in ("codex","claude"):
            final="報告の前後\u200b\u200c\u202e\x00\x1b[31m\x7f\r\u2028\u2029\nISSUE_REPORT: "+json.dumps(REPORT)
            self.control(final=final)
            proc, output = self.start_updates(cli)
            text=self.finish_updates(proc,output)
            self.assertIn("Report text warning:",text)
            self.assertNotIn("報告の前後",text)
            self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
            (self.base/"calls.jsonl").unlink()

    def test_claude_repeated_init_keeps_session_and_rejects_different_id(self):
        for wrong in (False,True):
            self.control(wrong_init=wrong)
            proc,output=self.start_updates("claude")
            self.control(body="追加",wrong_init=wrong)
            self.invoke("1","--notify")
            if wrong:
                self.assertEqual(proc.wait(timeout=8),3)
                self.assertFalse(self.posts())
            else:
                self.finish_updates(proc,output)
                (self.base/"calls.jsonl").unlink()

    def test_codex_async_notice_and_matching_completion_keep_original(self):
        self.control(async_notice=True,final="原文\r\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL")))
        proc,output=self.start_updates("codex")
        self.control(body="現在の作業への追加",async_notice=True)
        self.invoke("1","--notify")
        self.finish_updates(proc,output)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(
            ("原文\r\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL"))).encode()))

    def test_codex_missing_result_schema_keeps_safe_final_original(self):
        final="安全な報告原文\r\nISSUE_REPORT: {"
        self.control(async_notice=True,final=final)
        proc,output=self.start_updates("codex")
        self.assertEqual(proc.wait(timeout=8),3)
        self.assertEqual(len(self.posts()),1)
        self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
        output.seek(0)
        self.assertIn("Work result: undetermined",output.read().decode())

    def test_claude_multiple_results_only_publish_last(self):
        self.control(multiple_results=True)
        proc,output=self.start_updates("claude")
        self.control(body="追加",multiple_results=True)
        self.invoke("1","--notify")
        self.finish_updates(proc,output)
        body=(self.base/"posted.txt").read_text()
        self.assertNotIn("途中",body)
        self.assertTrue(body.endswith(json.dumps(REPORT)))

    def test_ambiguous_final_lost_ack_and_crash_never_post(self):
        for cli,setting in (("codex","ambiguous"),("codex","crash"),("claude","lost_ack")):
            self.control(**{setting:True})
            proc,output=self.start_updates(cli)
            self.assertEqual(proc.wait(timeout=8),3)
            self.assertFalse(self.posts())
            output.seek(0)
            self.assertNotIn("Report body (full, safety checked",output.read().decode())

    def test_fragmented_ipc_and_truncated_reply(self):
        import socket
        left,right=socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        raw=json.dumps(dict(body="日本語\n複数行"),ensure_ascii=False).encode()+b"\n"
        def writer():
            for byte in raw:
                right.sendall(bytes([byte]))
        import threading
        worker=threading.Thread(target=writer)
        worker.start()
        with left.makefile("rb") as stream:
            self.assertEqual(ISSUE.wire_read(stream)["body"],"日本語\n複数行")
        worker.join()
        with self.assertRaises(ISSUE.Refused):
            ISSUE.wire_read(io.BytesIO(b'{"run":'))

    def test_default_and_native_route_options(self):
        self.assertTrue(ISSUE.parse_args(["1"]).accept_updates)
        self.assertTrue(ISSUE.parse_args(["1","--accept-updates"]).accept_updates)
        self.assertFalse(ISSUE.parse_args(["1","--no-accept-updates"]).accept_updates)
        last=ISSUE.parse_args(["1","--last"])
        self.assertFalse(last.accept_updates)
        self.assertTrue(last.updates_notice)
        with self.assertRaises(ISSUE.Refused):
            ISSUE.parse_args(["1","--accept-updates","--no-accept-updates"])
        with self.assertRaises(ISSUE.Refused):
            ISSUE.parse_args(["1","--color","never"])
        self.assertFalse(ISSUE.parse_args(["1","--no-accept-updates","--color","never"]).accept_updates)

    def test_reversed_fetch_order_rejects_older_notification(self):
        import socket
        self.control()
        proc,output=self.start_updates("codex")
        target=SimpleNamespace(root=str(self.root),repo=REPO)
        with socket.socket(socket.AF_UNIX) as old:
            old.connect(ISSUE.update_address(target,1))
            with old.makefile("rwb") as stream:
                hello=ISSUE.wire_read(stream)
                self.control(body="新しい指示")
                self.invoke("1","--notify")
                ISSUE.wire_send(stream,dict(run=hello["run"],ticket=hello["ticket"],
                                           root=str(self.root),repo=REPO,number=1,body="古い指示"))
                self.assertEqual(ISSUE.wire_read(stream)["status"],"stale")
        self.finish_updates(proc,output)
        self.assertNotIn("古い指示",(self.base/"updates.txt").read_text())

    def test_notification_pins_execution_before_fetch(self):
        import socket
        server=mock.MagicMock()
        server.__enter__.return_value=server
        source=io.BytesIO()
        stream=mock.MagicMock()
        stream.__enter__.return_value=stream
        stream.write.side_effect=lambda raw:len(raw)
        server.makefile.return_value=stream
        hello=dict(run=SID,ticket=1)
        reply=dict(run=SID,status="received")
        calls=[]
        def receive(_stream):
            calls.append("hello" if len(calls)==0 else "reply")
            return hello if len(calls)==1 else reply
        def fetch(*args):
            self.assertEqual(calls,["hello"])
            calls.append("fetch")
            return b"new"
        with mock.patch.object(ISSUE.socket,"socket",return_value=server), \
             mock.patch.object(ISSUE,"check_peer"),mock.patch.object(ISSUE,"wire_read",side_effect=receive), \
             mock.patch.object(ISSUE,"read_issue",side_effect=fetch),redirect_stdout(io.StringIO()):
            ISSUE.notify_update(SimpleNamespace(number=1),SimpleNamespace(root="/tmp",repo=REPO))
        self.assertEqual(calls,["hello","fetch","reply"])

    def test_closed_old_connection_never_reconnects_to_replacement(self):
        import socket,threading
        target=SimpleNamespace(root=str(self.root),repo=REPO)
        listener=socket.socket(socket.AF_UNIX)
        listener.bind(ISSUE.update_address(target,1))
        listener.listen()
        trigger=threading.Event()
        closed=threading.Event()
        def serve():
            connection,_=listener.accept()
            connection.sendall(json.dumps(dict(run=SID,ticket=1)).encode()+b"\n")
            trigger.wait(5)
            connection.close()
            listener.close()
            closed.set()
        worker=threading.Thread(target=serve)
        worker.start()
        def fetch(*args):
            trigger.set()
            self.assertTrue(closed.wait(5))
            return b"old fetched body"
        try:
            with mock.patch.object(ISSUE,"read_issue",side_effect=fetch),redirect_stdout(io.StringIO()) as output:
                result=ISSUE.notify_update(SimpleNamespace(number=1),target)
            self.assertEqual(result,3)
            self.assertIn("receipt unconfirmed",output.getvalue())
        finally:
            trigger.set()
            worker.join(5)
            listener.close()

    def test_identity_and_peer_checks(self):
        a=SimpleNamespace(root="/one",repo="fixture/one")
        b=SimpleNamespace(root="/two",repo="fixture/one")
        self.assertNotEqual(ISSUE.update_address(a,1),ISSUE.update_address(b,1))
        self.assertNotEqual(ISSUE.update_address(a,1),ISSUE.update_address(a,2))
        peer=mock.Mock()
        import struct
        peer.getsockopt.return_value=struct.pack("3i",1,os.getuid()+1,1)
        with self.assertRaises(ISSUE.Refused):ISSUE.check_peer(peer)
        with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(["1","--accept-updates","--last"])


def server_request_row(identifier=1, number=1, **values):
    """サーバ要求の合成値を、実Issueや実資格情報を使わず作る。"""
    row = dict(schema_version=1, request_id=f"00000000-0000-4000-8000-{identifier:012d}",
               issue=f"{REPO}#{number}", action="start", cli="codex", mode="review",
               body_sha256=hashlib.sha256("合成指示".encode()).hexdigest())
    row.update(values)
    return row


def server_comment(row, identifier=1, *, state=False, author=7, created="2026-12-09T00:00:10Z"):
    number = int(row["issue"].rsplit("#", 1)[1])
    return dict(id=identifier, body=(ISSUE.STATE_PREFIX if state else ISSUE.REQUEST_PREFIX) + " " + json.dumps(row,separators=(",",":")),
                issue_url=f"https://api.github.com/repos/{REPO}/issues/{number}", html_url=reference(number, identifier),
                user=dict(id=author, login="tester"), created_at=created, updated_at=created)


class TokenUsage(unittest.TestCase):
    """CLIの利用量フィールドが、計算や補完を受けず保持されることを検証する。"""

    def codex(self, **values):
        return dict(type="turn.completed", usage=dict(input_tokens=100, cached_input_tokens=60,
                                                     output_tokens=20, **values))

    def claude(self, **values):
        return dict(type="result", session_id=SID, modelUsage={"fixture-model": dict(
            inputTokens=40, cacheReadInputTokens=60, cacheCreationInputTokens=10, outputTokens=20, costUSD=0.125)},
            usage=dict(input_tokens=30, output_tokens=10), total_cost_usd=0.125, **values)

    def test_codex_native_values_keep_names_missing_fields_and_extensions(self):
        event = self.codex(provider_extra=dict(values=[None, True, -1, 1.25, "observed"]))
        item = {}
        ISSUE.collect_token_usage(item, "codex", event)
        record = ISSUE.usage_record(item, "codex")
        self.assertEqual(record, dict(cli="codex", records=[dict(event="turn.completed", data=dict(usage=event["usage"]))]))
        self.assertNotIn("cache_write_input_tokens", record["records"][0]["data"]["usage"])
        self.assertNotIn("non_cached_input", json.dumps(record))
        event["usage"]["input_tokens"] = 999
        self.assertEqual(record["records"][0]["data"]["usage"]["input_tokens"], 100)

    def test_claude_counters_and_native_cost_are_copied_without_reclassification(self):
        event = self.claude()
        event["modelUsage"]["fixture-model"].update(thinkingTokens=999, cacheCreationEphemeral5mInputTokens=999,
                                                   future_counter="supplied")
        item = {}
        ISSUE.collect_token_usage(item, "claude", event)
        record = ISSUE.usage_record(item, "claude")
        expected = {key: event[key] for key in ("session_id", "modelUsage", "usage", "total_cost_usd")}
        self.assertEqual(record, dict(cli="claude", records=[dict(event="result", data=expected)]))
        self.assertTrue(ISSUE.valid_usage(record))
        self.assertNotIn("cache_write_tokens", json.dumps(record))

    def test_latest_result_replaces_prior_totals_and_zero_is_not_overridden(self):
        item = {}
        for count in (100, 180, 0):
            event = dict(type="result", modelUsage={"fixture": dict(inputTokens=count, outputTokens=0)})
            ISSUE.collect_token_usage(item, "claude", event)
            self.assertEqual(ISSUE.usage_record(item, "claude")["records"][0]["data"]["modelUsage"]["fixture"]["inputTokens"], count)
            self.assertEqual(len(item["token_usage"]["records"]), 1)

    def test_missing_and_explicit_null_usage_are_not_zero_filled(self):
        item = {}
        ISSUE.collect_token_usage(item, "claude", dict(type="result", usage=None))
        self.assertEqual(item["token_usage"]["records"][0]["data"], dict(usage=None))
        ISSUE.collect_token_usage(item, "claude", dict(type="result"))
        self.assertEqual(item["token_usage"], ISSUE.unavailable_usage("claude"))
        self.assertEqual(ISSUE.usage_record({}, "codex"), dict(cli="codex", records=[]))

    def test_unsafe_or_unrepresentable_metadata_is_hidden_without_disclosing_prior_values(self):
        for value in (SECRET_VALUES[0], "value\x1b", "value\u200b", "\ud800", float("nan"), float("inf")):
            item = dict(launch_started=True)
            ISSUE.collect_token_usage(item, "codex", self.codex())
            ISSUE.collect_token_usage(item, "codex", dict(type="turn.completed", usage=dict(extra=value)))
            self.assertEqual(ISSUE.usage_record(item, "codex"), ISSUE.unavailable_usage("codex"))
            text = "\n".join(ISSUE.token_usage_lines(item))
            self.assertEqual(text, "Tokens: unavailable (unsafe or invalid native metadata)")

    def test_console_summary_preserves_native_values_and_contains_no_control_characters(self):
        item = {}
        ISSUE.collect_token_usage(item, "claude", self.claude())
        before = ISSUE.usage_record(item, "claude")
        text = ISSUE.token_usage_lines(item)[0]
        self.assertEqual(text, "Tokens: Claude Code / CLI cumulative / fixture-model / input 40 / cache read 60 / cache write 10 / output 20")
        self.assertEqual(before, ISSUE.usage_record(item, "claude"))
        self.assertFalse(ISSUE.control_detail(text))

    def test_codex_console_uses_cumulative_counts_without_adding_last_baseline_or_children(self):
        fixture = SubagentUsage()
        item = dict(launch_started=True)
        parent = fixture.usage(SID, "current", 1234567)
        parent["params"]["tokenUsage"]["last"]["inputTokens"] = 8888888
        ISSUE.collect_token_usage(item, "codex", parent, metadata=dict(configured_model="parent-model",
                                  baseline_data=fixture.usage(SID, "previous", 987654)["params"]))
        ISSUE.collect_token_usage(item, "codex", fixture.usage(OTHER, "child", 765432),
                                  metadata=dict(parent_thread_id=SID, requested_model="child-model"))
        before = ISSUE.usage_record(item, "codex")
        lines = ISSUE.token_usage_lines(item)
        self.assertEqual(lines, [
            "Tokens: Codex / thread cumulative / configured parent-model / input 1,234,567 / cached 20 / output 10",
            "Tokens: Codex / subagent cumulative / requested child-model / input 765,432 / cached 20 / output 10"])
        self.assertEqual(ISSUE.usage_record(item, "codex"), before)

    def test_claude_console_keeps_models_separate_and_does_not_calculate_cost(self):
        item = {}
        event = dict(type="result", usage=dict(input_tokens=999999), total_cost_usd=12.345,
                     modelUsage={"model-a":dict(inputTokens=1000, cacheReadInputTokens=2000, outputTokens=50, costUSD=8),
                                 "model-b":dict(inputTokens=200, cacheCreationInputTokens=3000, outputTokens=40, thinkingTokens=20, costUSD=4.345)})
        ISSUE.collect_token_usage(item, "claude", event)
        before = ISSUE.usage_record(item, "claude")
        self.assertEqual(ISSUE.token_usage_lines(item), [
            "Tokens: Claude Code / CLI cumulative / model-a / input 1,000 / cache read 2,000 / output 50",
            "Tokens: Claude Code / CLI cumulative / model-b / input 200 / cache write 3,000 / output 40 / thinking 20"])
        self.assertEqual(ISSUE.usage_record(item, "claude"), before)

    def test_console_does_not_replace_unknown_with_zero_or_print_unknown_structures(self):
        item = {}
        ISSUE.collect_token_usage(item, "claude", dict(type="result", usage=dict(input_tokens=None, output_tokens=0,
                                                                                  future_field=dict(value=98765))))
        self.assertEqual(ISSUE.token_usage_lines(item), ["Tokens: Claude Code / main-agent turn / input unavailable / output 0"])
        self.assertIsNone(ISSUE.usage_record(item, "claude")["records"][0]["data"]["usage"]["input_tokens"])

    def test_native_codex_console_marks_reported_scope_and_keeps_cache_write_value(self):
        item = {}
        event = self.codex(cache_write_input_tokens=2000)
        ISSUE.collect_token_usage(item, "codex", event)
        self.assertEqual(ISSUE.token_usage_lines(item), ["Tokens: Codex / CLI reported / input 100 / cached 60 / cache write 2,000 / output 20"])

    def test_console_uses_native_total_without_deriving_it_from_other_counts(self):
        item = {}
        ISSUE.collect_token_usage(item, "codex", self.codex(total_tokens=54321))
        self.assertEqual(ISSUE.token_usage_lines(item), ["Tokens: Codex / CLI reported / total 54,321 / input 100 / cached 60 / output 20"])

    def test_usage_does_not_change_report_header_or_original(self):
        options = SimpleNamespace(cli="codex", number=1, request_id=None)
        final = "日本語\r\nISSUE_REPORT: " + json.dumps(REPORT)
        item = dict(work_result="PASS", seconds=2, exit_code=0, session_id=SID, final=final, launch_started=True)
        target = SimpleNamespace(repo=REPO)
        before = ISSUE.markdown_comment(options, item, target)
        ISSUE.collect_token_usage(item, "codex", self.codex())
        after = ISSUE.markdown_comment(options, item, target)
        self.assertEqual(before, after)
        self.assertTrue(after.endswith("\n\n" + final))
        self.assertNotIn("- Tokens:", after)

    def test_claude_result_fields_remain_native_and_init_context_is_separate(self):
        event = self.claude(subtype="success", duration_ms=3000, duration_api_ms=0, num_turns=2)
        item = {}
        ISSUE.init_usage(item, SimpleNamespace(cli="claude", model="requested", effort="low"),
                         ["claude", "--input-format", "stream-json"])
        ISSUE.claude_usage_init(item, dict(model="configured", claude_code_version="2.1.346", effort="high"))
        ISSUE.claude_usage_init(item, dict(model="later", claude_code_version="later"))
        ISSUE.collect_token_usage(item, "claude", event)
        row = ISSUE.usage_record(item, "claude")["records"][0]
        self.assertEqual(row, dict(event="result", requested_model="requested", requested_effort="low",
                                  configured_model="configured", claude_code_version="2.1.346", input_format="stream-json",
                                  data={key: event[key] for key in ("session_id", "usage", "modelUsage", "total_cost_usd",
                                                                   "subtype", "duration_ms", "duration_api_ms", "num_turns")}))
        self.assertNotIn("configured_effort", row)
        self.assertNotIn("claude_code_version", row["data"])

    def test_missing_requests_are_omitted_and_observed_null_is_preserved(self):
        item = {}
        ISSUE.init_usage(item, SimpleNamespace(cli="claude", model=None, effort=None),
                         ["claude", "--input-format", "text"])
        ISSUE.claude_usage_init(item, dict(model=None))
        ISSUE.collect_token_usage(item, "claude", dict(type="result", usage={}, duration_ms=None, num_turns=0))
        row = ISSUE.usage_record(item, "claude")["records"][0]
        self.assertEqual(row, dict(event="result", input_format="text", configured_model=None,
                                  data=dict(usage={}, duration_ms=None, num_turns=0)))

    def test_unsafe_context_hides_only_usage_not_the_original_report(self):
        for name in ("requested_model", "requested_effort", "configured_model", "claude_code_version"):
            item = dict(final="original", work_result="PARTIAL", token_metadata={name: SECRET_VALUES[0]})
            ISSUE.collect_token_usage(item, "claude", self.claude())
            self.assertEqual(ISSUE.usage_record(item, "claude"), ISSUE.unavailable_usage("claude"))
            self.assertEqual((item["final"], item["work_result"]), ("original", "PARTIAL"))


class SubagentUsage(unittest.TestCase):
    """子threadの選択と生の通知を、親の終了・報告から独立して照合する。"""

    def usage(self, thread=SID, turn="own-turn", count=100, **extra):
        return dict(method="thread/tokenUsage/updated", params=dict(threadId=thread, turnId=turn,
                    tokenUsage=dict(total=dict(inputTokens=count, cachedInputTokens=20, outputTokens=10),
                                    last=dict(inputTokens=7), **extra)))

    def spawn(self, parent=SID, child=OTHER, turn="own-turn", model="child-model", tool="spawnAgent"):
        return dict(method="item/completed", params=dict(threadId=parent, turnId=turn, item=dict(
                    type="collabAgentToolCall", id=child, senderThreadId=parent, receiverThreadIds=[child],
                    tool=tool, status="completed", model=model, agentsStates={})))

    def observe(self, observer, *events):
        for event in events: observer.observe(event, SID, "own-turn")

    def result(self, observer, *, parent=True):
        item = dict(launch_started=True, final="original report", work_result="PARTIAL")
        if parent: ISSUE.collect_token_usage(item, "codex", self.usage(), metadata=dict(model="shared-model"))
        observer.finish(item)
        return item, ISSUE.usage_record(item, "codex")

    def test_parent_and_child_same_model_remain_separate_without_arithmetic(self):
        observer = ISSUE.CodexUsage()
        latest = self.usage(OTHER, "child-turn", 70)
        self.observe(observer, self.usage(OTHER, "child-turn", 50), self.spawn(model="shared-model"), latest, latest)
        item, row = self.result(observer)
        self.assertEqual(len(row["records"]), 2)
        self.assertEqual([r["data"]["tokenUsage"]["total"]["inputTokens"] for r in row["records"]], [100, 70])
        self.assertEqual([r["model"] for r in row["records"]], ["shared-model", "shared-model"])
        self.assertEqual(row["records"][1]["data"], latest["params"])
        self.assertEqual(row["records"][1]["parent_thread_id"], SID)
        self.assertEqual((item["final"], item["work_result"]), ("original report", "PARTIAL"))

    def test_grandchild_is_adopted_after_lineage_and_foreign_usage_is_excluded(self):
        nested = "33333333-3333-4333-8333-333333333333"
        observer = ISSUE.CodexUsage()
        self.observe(observer, self.spawn(parent=OTHER, child=nested, turn="child-turn", model="nested"), self.usage(nested, "nested-turn", 40))
        _, row = self.result(observer)
        self.assertEqual(len(row["records"]), 1)
        self.observe(observer, self.spawn(), self.usage(OTHER, "child-turn", 50))
        _, row = self.result(observer)
        records = {r["data"]["threadId"]: r for r in row["records"]}
        self.assertEqual(records[nested]["parent_thread_id"], OTHER)
        self.assertEqual(records[nested]["data"]["tokenUsage"]["total"]["inputTokens"], 40)

    def test_wrong_sender_old_root_turn_and_failed_spawn_do_not_bind_child(self):
        for change in ("sender", "turn", "failed"):
            event = self.spawn()
            if change == "sender": event["params"]["item"]["senderThreadId"] = OTHER
            if change == "turn": event["params"]["turnId"] = "previous-turn"
            if change == "failed": event["params"]["item"]["status"] = "failed"
            observer = ISSUE.CodexUsage()
            self.observe(observer, event, self.usage(OTHER, "child-turn", 999999))
            _, row = self.result(observer)
            self.assertEqual(len(row["records"]), 1)
            self.assertNotIn("999999", json.dumps(row))

    def test_model_metadata_is_copied_without_guessing_or_normalizing(self):
        observer = ISSUE.CodexUsage()
        event = self.spawn(); event["params"]["item"].pop("model")
        self.observe(observer, event, self.usage(OTHER, "child-turn", 50))
        _, row = self.result(observer)
        self.assertNotIn("model", row["records"][1])
        self.observe(observer, dict(method="thread/started", params=dict(thread=dict(id=OTHER, model="native-config"))))
        _, row = self.result(observer)
        self.assertEqual(row["records"][1]["model"], "native-config")

    def test_child_requests_and_initial_settings_are_independent_of_parent(self):
        observer = ISSUE.CodexUsage()
        spawn = self.spawn(model="requested-child")
        spawn["params"]["item"]["reasoningEffort"] = "low"
        self.observe(observer, dict(method="thread/started", params=dict(thread=dict(
            id=OTHER, model="configured-child", reasoningEffort="medium"))), spawn, self.usage(OTHER, "child-turn", 50),
            dict(method="thread/started", params=dict(thread=dict(id=OTHER, model="later", reasoningEffort="high"))))
        item = dict(token_metadata=dict(requested_model="parent-request", requested_effort="high",
                                        configured_model="parent-config", configured_effort="high"))
        observer.finish(item)
        row = ISSUE.usage_record(item, "codex")["records"][0]
        self.assertEqual({key: row[key] for key in ("model", "requested_model", "requested_effort",
                                                   "configured_model", "configured_effort", "parent_thread_id")},
                         dict(model="configured-child", requested_model="requested-child", requested_effort="low",
                              configured_model="configured-child", configured_effort="medium", parent_thread_id=SID))
        self.assertNotIn("baseline_data", row)

    def test_child_missing_settings_do_not_inherit_parent_or_spawn_requests(self):
        observer = ISSUE.CodexUsage()
        self.observe(observer, self.spawn(model="requested-only"), self.usage(OTHER, "child-turn", 50))
        item = dict(token_metadata=dict(requested_model="parent", requested_effort="high"))
        observer.finish(item)
        row = ISSUE.usage_record(item, "codex")["records"][0]
        self.assertEqual(row["requested_model"], "requested-only")
        self.assertTrue({"requested_effort", "configured_model", "configured_effort"}.isdisjoint(row))

    def test_resumed_child_cumulative_values_are_not_subtracted_or_suppressed(self):
        observer = ISSUE.CodexUsage()
        native = self.usage(OTHER, "resumed-child-turn", 999999)
        self.observe(observer, self.spawn(tool="resumeAgent"), native)
        _, row = self.result(observer)
        self.assertEqual(row["records"][1]["data"], native["params"])
        self.assertNotIn("scope", row)

    def test_foreign_pending_link_cannot_hide_authenticated_child(self):
        foreign = "33333333-3333-4333-8333-333333333333"
        observer = ISSUE.CodexUsage()
        self.observe(observer, self.spawn(parent=foreign, turn="foreign-turn", model="foreign-model"),
                     self.usage(OTHER, "child-turn", 50), self.spawn())
        _, row = self.result(observer)
        self.assertEqual(len(row["records"]), 2)
        self.assertEqual(row["records"][1]["parent_thread_id"], SID)
        self.assertEqual(row["records"][1]["model"], "child-model")

    def test_missing_child_usage_is_not_fabricated(self):
        observer = ISSUE.CodexUsage(); self.observe(observer, self.spawn())
        _, row = self.result(observer)
        self.assertEqual(len(row["records"]), 1)
        _, row = self.result(observer, parent=False)
        self.assertEqual(row, ISSUE.unavailable_usage("codex"))

    def test_latest_zero_and_last_counters_are_preserved(self):
        observer = ISSUE.CodexUsage()
        event = self.usage(OTHER, "child-turn", 0, future=dict(value=False))
        self.observe(observer, self.spawn(), self.usage(OTHER, "child-turn", 100), event)
        _, row = self.result(observer)
        self.assertEqual(row["records"][1]["data"], event["params"])
        self.assertNotIn("complete", row)

    def test_unsafe_child_usage_hides_metadata_without_changing_work(self):
        observer = ISSUE.CodexUsage()
        self.observe(observer, self.spawn(), self.usage(OTHER, "child-turn", 50, provider=SECRET_VALUES[0]))
        item, row = self.result(observer)
        self.assertEqual(row, ISSUE.unavailable_usage("codex"))
        self.assertEqual(item["work_result"], "PARTIAL")

    def test_metadata_observation_count_is_bounded(self):
        observer = ISSUE.CodexUsage()
        for n in range(300): self.observe(observer, self.usage(f"{n:08x}-1111-4111-8111-111111111111", "other-turn", 1))
        self.assertLessEqual(len(observer.observed), 256)


class ResumedUsage(unittest.TestCase):
    """復元通知の由来を、今回のturnと使用量の演算から分離して確認する。"""

    def bind(self, observer, turns=None, **settings):
        observer.bind(dict(thread=dict(id=SID, turns=turns if turns is not None else [dict(id="prior-turn")]), **settings))

    def test_restored_params_before_or_after_resume_response_are_preserved_without_subtraction(self):
        fixture = SubagentUsage()
        restored = fixture.usage(SID, "prior-turn", 100, future=dict(value=None))
        latest = fixture.usage(SID, "new-turn", 160)
        for before in (True, False):
            with self.subTest(before=before):
                observer = ISSUE.CodexUsage(SID)
                if before: observer.observe(restored, None, None)
                self.bind(observer, model="configured", reasoningEffort=None)
                if not before: observer.observe(restored, SID, None)
                observer.observe(restored, SID, None)
                item = dict(token_metadata=dict(requested_model="requested", requested_effort="high"))
                ISSUE.collect_token_usage(item, "codex", latest, metadata=observer.metadata("new-turn"))
                row = ISSUE.usage_record(item, "codex")["records"][0]
                self.assertEqual(row["data"], latest["params"])
                self.assertEqual(row["baseline_data"], restored["params"])
                self.assertEqual(row["configured_model"], "configured")
                self.assertIsNone(row["configured_effort"])
                self.assertEqual(row["requested_effort"], "high")
                restored["params"]["tokenUsage"]["future"]["value"] = "changed"
                self.assertIsNone(row["baseline_data"]["tokenUsage"]["future"]["value"])
                restored["params"]["tokenUsage"]["future"]["value"] = None

    def test_missing_foreign_unknown_new_and_late_turns_are_not_baselines(self):
        fixture = SubagentUsage()
        for resume, event, active in (
                (None, fixture.usage(SID, "prior-turn"), None),
                (SID, fixture.usage(OTHER, "prior-turn"), None),
                (SID, fixture.usage(SID, "unrelated-turn"), None),
                (SID, fixture.usage(SID, "new-turn"), None),
                (SID, fixture.usage(SID, "prior-turn"), "new-turn"),
                (SID, None, None)):
            with self.subTest(resume=resume, event=event, active=active):
                observer = ISSUE.CodexUsage(resume)
                self.bind(observer)
                if event is not None: observer.observe(event, SID, active)
                self.assertNotIn("baseline_data", observer.metadata("new-turn"))

    def test_multiple_or_conflicting_restored_values_are_not_guessed(self):
        fixture = SubagentUsage()
        for second in (fixture.usage(SID, "older-turn", 50), fixture.usage(SID, "prior-turn", 200)):
            observer = ISSUE.CodexUsage(SID)
            self.bind(observer, [dict(id="older-turn"), dict(id="prior-turn")])
            observer.observe(fixture.usage(SID, "prior-turn", 100), SID, None)
            observer.observe(second, SID, None)
            self.assertNotIn("baseline_data", observer.metadata("new-turn"))

    def test_initial_thread_settings_can_arrive_before_binding_and_are_not_per_request_telemetry(self):
        observer = ISSUE.CodexUsage()
        observer.observe(dict(method="thread/started", params=dict(thread=dict(
            id=SID, model="thread-config", reasoningEffort="low"))), None, None)
        self.bind(observer)
        self.assertEqual(observer.metadata("new-turn"), dict(model="thread-config", configured_model="thread-config",
                                                             configured_effort="low"))
        self.bind(observer, model="response-config", reasoningEffort=None)
        self.assertEqual(observer.metadata("new-turn")["configured_model"], "response-config")
        self.assertIsNone(observer.metadata("new-turn")["configured_effort"])

    def test_unsafe_baseline_is_withheld_without_losing_work_result(self):
        observer = ISSUE.CodexUsage(SID); self.bind(observer)
        observer.observe(SubagentUsage().usage(SID, "prior-turn", 100, private=SECRET_VALUES[0]), SID, None)
        item = dict(final="original", work_result="PARTIAL")
        ISSUE.collect_token_usage(item, "codex", SubagentUsage().usage(SID, "new-turn", 160),
                                  metadata=observer.metadata("new-turn"))
        self.assertEqual(ISSUE.usage_record(item, "codex"), ISSUE.unavailable_usage("codex"))
        self.assertEqual((item["final"], item["work_result"]), ("original", "PARTIAL"))


class TokenUsageExecution(Fixture):
    """両CLIの通常・通知経路で、生の利用量と原報告を照合する。"""
    capture_usage = True
    start_updates = Updates.start_updates
    finish_updates = Updates.finish_updates

    def raw_usage(self, output):
        self.assertNotIn('"records":[', output)
        self.usage_channel.seek(0)
        rows = [json.loads(line) for line in self.usage_channel.read().splitlines()]
        ended = [row for row in rows if row["event"] == "ended"]
        self.assertEqual(len(ended), 1)
        return ended[0]["usage"]

    def test_codex_native_preserves_counters_and_one_exact_post(self):
        native = dict(input_tokens=1000, cached_input_tokens=800, output_tokens=100, reasoning_output_tokens=40)
        self.control(terminal=dict(usage=native))
        output = self.invoke("1", "--model", "fixture-model", "--effort", "high")
        row = self.raw_usage(output)["records"][0]
        self.assertEqual(row["data"], dict(usage=native))
        self.assertEqual((row["requested_model"], row["requested_effort"]), ("fixture-model", "high"))
        self.assertTrue({"configured_model", "configured_effort", "baseline_data"}.isdisjoint(row))
        self.assertNotIn("- Tokens:", (self.base / "posted.txt").read_text())
        self.assertEqual(len(self.posts()), 1)

    def test_claude_native_preserves_model_usage_cost_and_resume_values(self):
        native = {"model-a": dict(inputTokens=10, outputTokens=5, costUSD=0.01), "model-b": dict(inputTokens=20, outputTokens=6)}
        self.control(terminal=dict(modelUsage=native, usage=dict(input_tokens=9), total_cost_usd=0.01))
        output = self.invoke("1", "--cli", "claude", "--resume", SID)
        data = self.raw_usage(output)["records"][0]["data"]
        self.assertEqual(data, dict(session_id=SID, modelUsage=native, usage=dict(input_tokens=9), total_cost_usd=0.01,
                                    subtype="success"))
        self.assertEqual(len(self.posts()), 1)

    def test_codex_native_resume_does_not_subtract(self):
        native = dict(input_tokens=1000, output_tokens=100)
        self.control(terminal=dict(usage=native))
        output = self.invoke("1", "--resume", SID)
        self.assertEqual(self.raw_usage(output)["records"][0]["data"]["usage"], native)

    def test_codex_updates_keep_latest_native_params_and_ignore_foreign_or_old_turns(self):
        fixture = SubagentUsage()
        latest = fixture.usage(SID, "turn-one", 150)
        self.control(token_notifications=[fixture.usage(SID, "turn-one", 100), latest, latest,
                     fixture.usage(OTHER, "turn-one", 999999), fixture.usage(SID, "old-turn", 888888)])
        proc, stream = self.start_updates("codex")
        output = self.finish_updates(proc, stream)
        self.assertEqual(self.raw_usage(output)["records"][0]["data"], latest["params"])
        self.assertNotIn("999999", output); self.assertNotIn("888888", output)

    def test_codex_resume_replay_does_not_change_current_raw_usage(self):
        before = dict(inputTokens=100, cachedInputTokens=50, outputTokens=20)
        latest = SubagentUsage().usage(SID, "turn-one", 160)
        self.control(token_baseline=before, token_notifications=[latest, dict(method="thread/tokenUsage/updated",
                     params=dict(threadId=SID, turnId="prior-turn", tokenUsage=dict(total=before)))])
        proc, stream = self.start_updates("codex", "--resume", SID)
        output = self.finish_updates(proc, stream)
        row = self.raw_usage(output)["records"][0]
        self.assertEqual(row["data"], latest["params"])
        self.assertEqual(row["baseline_data"], dict(threadId=SID, turnId="prior-turn", tokenUsage=dict(total=before)))

    def test_codex_resume_before_response_preserves_requests_configuration_and_baseline(self):
        before = dict(inputTokens=100, outputTokens=20)
        latest = SubagentUsage().usage(SID, "turn-one", 160)
        self.control(token_baseline=before, baseline_before_response=True, model="configured-model",
                     thread_response_settings=dict(reasoningEffort="medium"), token_notifications=[latest],
                     thread_events_before_response=[dict(method="thread/started", params=dict(thread=dict(
                         id=SID, model="thread-model", reasoningEffort="low")))])
        proc, stream = self.start_updates("codex", "--resume", SID, "--model", "requested-model", "--effort", "high")
        output = self.finish_updates(proc, stream)
        row = self.raw_usage(output)["records"][0]
        self.assertEqual((row["requested_model"], row["requested_effort"]), ("requested-model", "high"))
        self.assertEqual((row["configured_model"], row["configured_effort"]), ("configured-model", "medium"))
        self.assertEqual(row["baseline_data"], dict(threadId=SID, turnId="prior-turn", tokenUsage=dict(total=before)))
        self.assertEqual(row["data"], latest["params"])

    def test_codex_missing_restore_does_not_use_first_current_usage_as_baseline(self):
        latest = SubagentUsage().usage(SID, "turn-one", 160)
        self.control(token_notifications=[latest], thread_settings=dict(reasoningEffort=None))
        proc, stream = self.start_updates("codex", "--resume", SID)
        output = self.finish_updates(proc, stream)
        row = self.raw_usage(output)["records"][0]
        self.assertEqual(row["data"], latest["params"])
        self.assertIsNone(row["configured_effort"])
        self.assertNotIn("baseline_data", row)
        self.assertNotIn("requested_effort", row)

    def test_claude_native_keeps_result_fields_and_actual_text_input_format(self):
        fields = dict(duration_ms=3000, duration_api_ms=2500, num_turns=4)
        self.control(claude_init=dict(model="configured-model", claude_code_version="2.1.346", effort="high"),
                     terminal=fields)
        output = self.invoke("1", "--cli", "claude", "--model", "requested-model", "--effort", "low")
        row = self.raw_usage(output)["records"][0]
        self.assertEqual((row["requested_model"], row["requested_effort"]), ("requested-model", "low"))
        self.assertEqual((row["configured_model"], row["claude_code_version"], row["input_format"]),
                         ("configured-model", "2.1.346", "text"))
        self.assertNotIn("configured_effort", row)
        self.assertEqual({key: row["data"][key] for key in fields}, fields)
        self.assertEqual(row["data"]["subtype"], "success")
        self.assertEqual(len(self.posts()), 1)

    def test_claude_updates_keep_init_and_native_result_metadata_without_effort_guess(self):
        native = dict(duration_ms=0, duration_api_ms=0, num_turns=1, usage=dict(input_tokens=0), total_cost_usd=0)
        self.control(claude_init=dict(model="configured-model", claude_code_version="2.1.346"), usage_result=native)
        proc, stream = self.start_updates("claude", "--model", "requested-model", "--effort", "medium")
        output = self.finish_updates(proc, stream)
        row = self.raw_usage(output)["records"][0]
        self.assertEqual((row["input_format"], row["claude_code_version"]), ("stream-json", "2.1.346"))
        self.assertEqual((row["requested_model"], row["requested_effort"], row["configured_model"]),
                         ("requested-model", "medium", "configured-model"))
        self.assertEqual(row["data"], dict(session_id=SID, subtype="success", **native))
        self.assertNotIn("configured_effort", row)

    def test_unsafe_init_metadata_does_not_prevent_original_report_publication(self):
        self.control(claude_init=dict(model=SECRET_VALUES[0]), terminal=dict(usage=dict(input_tokens=10)))
        output = self.invoke("1", "--cli", "claude")
        self.assertIn("Tokens: unavailable", output)
        self.assertNotIn(SECRET_VALUES[0], output)
        self.assertEqual(len(self.posts()), 1)

    def test_claude_updates_preserve_latest_result_without_adding_internal_results(self):
        native = {"fixture": dict(inputTokens=150, outputTokens=20, costUSD=0.02)}
        settings = dict(multiple_results=True, interim_usage=dict(modelUsage={"fixture": dict(inputTokens=100)}),
                        usage_result=dict(modelUsage=native, usage=dict(input_tokens=12), total_cost_usd=0.02),
                        claude_events=[dict(type="result", session_id=SID, uuid=OTHER, origin=dict(kind="task-notification"),
                                            subtype="success", is_error=False, result="internal report", user_message_uuids=[],
                                            modelUsage={"private-child": dict(inputTokens=999999)})])
        self.control(**settings)
        proc, stream = self.start_updates("claude")
        self.control(body="追加指示", **settings); self.invoke("1", "--notify")
        output = self.finish_updates(proc, stream)
        data = self.raw_usage(output)["records"][0]["data"]
        self.assertEqual(data["modelUsage"], native)
        self.assertEqual(data["usage"], dict(input_tokens=12))
        self.assertEqual(data["total_cost_usd"], 0.02)
        self.assertNotIn("999999", output)

    def test_unsafe_usage_does_not_block_successful_report(self):
        self.control(terminal=dict(modelUsage={"password=synthetic-private-value": dict(inputTokens=3)}))
        output = self.invoke("1", "--cli", "claude")
        self.assertIn("Tokens: unavailable", output)
        self.assertNotIn("synthetic-private-value", output)
        self.assertEqual(len(self.posts()), 1)

    def test_reroute_does_not_rewrite_observed_model_or_usage(self):
        latest = SubagentUsage().usage(SID, "turn-one", 100)
        self.control(token_notifications=[latest, dict(method="model/rerouted", params=dict(
            threadId=SID, turnId="turn-one", fromModel="fixture-model", toModel="other-model"))])
        proc, stream = self.start_updates("codex")
        output = self.finish_updates(proc, stream)
        self.assertEqual(self.raw_usage(output)["records"][0]["model"], "fixture-model")
        self.assertEqual(self.raw_usage(output)["records"][0]["data"], latest["params"])

    def test_foreign_native_session_cannot_supply_usage(self):
        self.control(wrong_event_id=True, terminal=dict(modelUsage={"foreign-model": dict(inputTokens=999999)}))
        output = self.invoke("1", "--cli", "claude", expected=3)
        self.assertNotIn("foreign-model", output); self.assertNotIn("999999", output)
        self.assertFalse(self.posts())


class SignedRequest(unittest.TestCase):
    def test_only_exact_single_request_signature_is_accepted(self):
        signature = "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"
        payload = ' {"schema_version":1}'
        self.assertEqual(ISSUE.server_json(ISSUE.REQUEST_PREFIX + payload + signature, ISSUE.REQUEST_PREFIX),
                         {"schema_version": 1})
        for text, prefix in ((ISSUE.REQUEST_PREFIX + payload + signature + signature, ISSUE.REQUEST_PREFIX),
                             (ISSUE.REQUEST_PREFIX + payload + signature + "\n", ISSUE.REQUEST_PREFIX),
                             (ISSUE.REQUEST_PREFIX + payload + "\n\n---\nother", ISSUE.REQUEST_PREFIX),
                             (ISSUE.STATE_PREFIX + payload + signature, ISSUE.STATE_PREFIX)):
            with self.subTest(text=text), self.assertRaises(ValueError):
                ISSUE.server_json(text, prefix)


class ServerContracts(unittest.TestCase):
    def test_server_arguments_and_manual_boundaries(self):
        opts = ISSUE.parse_args(["--server", "--repo", REPO, "--max-running", "2"])
        self.assertEqual((opts.poll_interval, opts.max_running, opts.work_root), (60, 2, None))
        self.assertEqual(opts.idle_timeout,0)
        self.assertIsNone(opts.idle_backoff_after)
        for seconds in (0, 1, 3600):
            self.assertEqual(ISSUE.parse_args(["--server", "--repo", REPO, "--idle-backoff-after", str(seconds)]).idle_backoff_after, seconds)
        for seconds in ("-1", "1.5", "invalid"):
            with self.subTest(backoff=seconds), self.assertRaises(ISSUE.Refused):
                ISSUE.parse_args(["--server", "--repo", REPO, "--idle-backoff-after", seconds])
        with self.assertRaises(ISSUE.Refused): ISSUE.parse_args(["1", "--idle-backoff-after", "0"])
        for seconds in (0,1,1800):
            self.assertEqual(ISSUE.parse_args(["--server","--repo",REPO,"--idle-timeout",str(seconds)]).idle_timeout,seconds)
        for seconds in ("-1","1.5","invalid"):
            with self.subTest(idle_timeout=seconds),self.assertRaises(ISSUE.Refused):
                ISSUE.parse_args(["--server","--repo",REPO,"--idle-timeout",seconds])
        self.assertFalse(hasattr(opts,"requester"))
        for seconds in (30,59,60,120):
            self.assertEqual(ISSUE.parse_args(["--server","--repo",REPO,"--poll-interval",str(seconds)]).poll_interval,seconds)
        for extra in (["--poll-interval", "29"], ["--poll-interval", "0"], ["--poll-interval", "-1"], ["--max-running", "0"], ["--cli", "codex"], ["--mode", "review"],
                      ["--resume", SID], ["--notify"], ["--exclude-issue", "0"], ["--repo", "bad/repo/extra"]):
            with self.subTest(extra=extra), self.assertRaises(ISSUE.Refused):
                ISSUE.parse_args(["--server", "--repo", REPO, *extra])
        for args in (["--server"], ["1", "--poll-interval", "60"], ["1", "--idle-timeout", "0"], ["1", "--request-id", SID]):
            with self.subTest(args=args), self.assertRaises(ISSUE.Refused): ISSUE.parse_args(args)
        opts = ISSUE.parse_args(["1", "--request-id", SID, "--body-sha256", "a" * 64])
        self.assertEqual(opts.request_id, SID)

    def test_request_schema_and_exact_whole_comment(self):
        good = server_request_row()
        text = ISSUE.REQUEST_PREFIX + " " + json.dumps(good,separators=(",",":"))
        self.assertEqual(ISSUE.server_request(text, REPO, 1), good)
        self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+"\n"+json.dumps(good,indent=2),REPO,1),good)
        for edit in (dict(cli="other"), dict(mode="auto"), dict(schema_version=True), dict(body_sha256="A" * 64),
                     dict(issue="other/repo#1"), dict(extra="shell"), dict(action="stop"), dict(request_id="bad"),
                     dict(model="--unsafe"), dict(effort=True), dict(cli=[])):
            with self.subTest(edit=edit), self.assertRaises((ValueError, TypeError)):
                ISSUE.server_request(ISSUE.REQUEST_PREFIX + json.dumps({**good, **edit}), REPO, 1)
        for key in ("mode", "body_sha256", "request_id"):
            bad = dict(good); del bad[key]
            with self.assertRaises(ValueError): ISSUE.server_request(ISSUE.REQUEST_PREFIX + json.dumps(bad), REPO, 1)
        for bad in ("explanation\n" + text, text + "\nextra", "```\n" + text + "\n```",
                    text[:-1] + ', "action":"start"}', text.replace('"schema_version":1', '"schema_version":NaN')):
            with self.assertRaises((ValueError, TypeError)): ISSUE.server_request(bad, REPO, 1)

    def test_resume_and_notify_fields_do_not_change_permissions(self):
        resume = server_request_row(action="resume", session_id=SID)
        self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX + json.dumps(resume), REPO, 1)["session_id"], SID)
        notify = server_request_row(action="notify", target_request_id=SID)
        del notify["cli"]; del notify["mode"]
        self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX + json.dumps(notify), REPO, 1)["target_request_id"], SID)
        for key, value in (("cli", "claude"), ("mode", "implement"), ("model", "haiku"), ("effort", "low"), ("session_id", SID)):
            with self.assertRaises(ValueError):
                ISSUE.server_request(ISSUE.REQUEST_PREFIX + json.dumps({**notify, key: value}), REPO, 1)

    def test_exclusive_issues_validate_start_resume_and_prepared_records(self):
        for action in ("start","resume"):
            for values in ([],[18,129],[1,2,2]):
                with self.subTest(action=action,values=values):
                    req=server_request_row(action=action,exclusive_with=values)
                    if action=="resume":req["session_id"]=SID
                    self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(req),REPO,1),req)
                    prepared={k:req[k] for k in ("schema_version","request_id","issue","action","body_sha256","exclusive_with")}
                    prepared["state"]="prepared"
                    index=ISSUE.ServerIndex(REPO,7);index.state(prepared)
                    self.assertEqual(index.prepared[req["request_id"]]["exclusive_with"],values)
        for values in (None,18,"18",{},[True],[0],[-1],[100000000],["18"],[18.0]):
            with self.subTest(values=values):
                req=server_request_row(exclusive_with=values)
                with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(req),REPO,1)
                prepared={k:req[k] for k in ("schema_version","request_id","issue","action","body_sha256","exclusive_with")}
                prepared["state"]="prepared"
                with self.assertRaises(ValueError):ISSUE.ServerIndex(REPO,7).state(prepared)
        req=server_request_row(action="notify",target_request_id=SID,exclusive_with=[])
        del req["cli"];del req["mode"]
        with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(req),REPO,1)
        req["state"]="prepared"
        with self.assertRaises(ValueError):ISSUE.ServerIndex(REPO,7).state(req)

    def test_exclusive_conflicts_are_symmetric_and_repo_scoped(self):
        first=server_request_row(1,148,exclusive_with=[18,129])
        for other,expected in ((server_request_row(2,18),True),(server_request_row(3,129),True),
                               (server_request_row(4,148),True),(server_request_row(5,77),False),
                               (server_request_row(6,18,issue="other/repo#18"),False)):
            with self.subTest(other=other["issue"]):
                self.assertEqual(ISSUE.exclusive_conflict(first,other),expected)
                self.assertEqual(ISSUE.exclusive_conflict(other,first),expected)
        self.assertFalse(ISSUE.exclusive_conflict(server_request_row(2,18),server_request_row(3,129)))

    def test_unknown_exclusion_is_retained_until_confirmed_termination(self):
        for ending in (dict(state="finished",runner_exit=0),dict(state="finished",runner_exit=3),dict(state="resolved")):
            index=ISSUE.ServerIndex(REPO,7)
            req=server_request_row(1,148,exclusive_with=[18,129])
            prepared={k:req[k] for k in ("schema_version","request_id","issue","action","body_sha256","exclusive_with")}
            prepared["state"]="prepared";index.state(prepared)
            self.assertTrue(index.blocked(server_request_row(2,18)))
            self.assertTrue(index.blocked(server_request_row(3,129)))
            self.assertTrue(index.blocked(server_request_row(4,77,exclusive_with=[148])))
            self.assertFalse(index.blocked(server_request_row(5,99)))
            with self.assertRaises(ValueError):index.state({**prepared,"exclusive_with":[]})
            index.state(dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],**ending))
            self.assertFalse(index.blocked(server_request_row(2,18)))
            self.assertIn(req["request_id"],index.requests)
        index=ISSUE.ServerIndex(REPO,7)
        index.state(dict(schema_version=1,request_id=SID,issue=f"{REPO}#18",state="prepared",action="notify",body_sha256="a"*64,target_request_id=OTHER))
        self.assertFalse(index.blocked(server_request_row(2,18,exclusive_with=[129])))

    def test_index_old_and_new_requests_duplicate_edit_and_author(self):
        index = ISSUE.ServerIndex(REPO, 7)
        old = server_comment(server_request_row(1), 1, created="2026-12-08T00:00:00Z")
        fresh = server_comment(server_request_row(2), 2)
        own = server_comment(server_request_row(3), 3, author=9)
        foreign = server_comment(server_request_row(4), 4, author=8)
        edited = server_comment(server_request_row(5), 5); edited["updated_at"] = "2026-12-09T00:00:11Z"
        duplicate = server_comment(server_request_row(2), 6)
        with redirect_stdout(io.StringIO()):
            result = index.ingest([old, fresh, own, foreign, edited, duplicate])
            self.assertEqual([r["request_id"] for r in result], [server_request_row(n)["request_id"] for n in (1,2)])
            self.assertEqual(index.ingest([fresh]), [])

    def test_unknown_blocks_new_id_until_explicit_resolution(self):
        index = ISSUE.ServerIndex(REPO, 7)
        req = server_request_row()
        prepared = {k: req[k] for k in ("schema_version", "request_id", "issue", "action", "body_sha256")}
        prepared["state"] = "prepared"
        index.state(prepared)
        self.assertTrue(index.blocked(server_request_row(number=1))); self.assertFalse(index.blocked(server_request_row(number=2)))
        index.state(dict(schema_version=1, request_id=req["request_id"], issue=req["issue"], state="resolved"))
        self.assertFalse(index.blocked(server_request_row(number=1))); self.assertIn(req["request_id"], index.requests)
        with self.assertRaises(ValueError): index.state({**prepared, "body_sha256": "b" * 64})

    def test_record_identity_types_and_conflicts(self):
        index = ISSUE.ServerIndex(REPO, 7)
        req = server_request_row()
        record = dict(schema_version=1, request_id=req["request_id"], issue=req["issue"], state="finished", runner_exit=0)
        with self.assertRaises(ValueError): index.state(record)
        index.state(dict(schema_version=1, request_id=req["request_id"], issue=req["issue"], state="prepared", action="start", body_sha256=req["body_sha256"]))
        for bad in ({**record, "runner_exit": True}, {**record, "issue": f"{REPO}#2"}, {**record, "extra": "x"}):
            with self.assertRaises(ValueError): index.state(bad)
        index.state(record); self.assertFalse(index.blocked(server_request_row(number=1)))
        row = server_comment(req)
        for edit in (dict(id=True), dict(issue_url="https://api.github.com/repos/other/repo/issues/1"),
                     dict(user=dict(id=True)), dict(html_url=reference(2)), dict(created_at="bad")):
            with self.assertRaises((ISSUE.Refused, ValueError)): ISSUE.comment_identity({**row, **edit}, REPO)

    def test_api_paging_and_incomplete_page_never_returns_partial(self):
        api = ISSUE.ServerAPI(ISSUE.Workspace(REPO, "/tmp", False))
        page = [server_comment(server_request_row())]
        headers = dict(date="Wed, 09 Dec 2026 00:00:00 GMT", link=f'<https://api.github.com/repos/{REPO}/issues/comments?page=2>; rel="next"')
        with mock.patch.object(api, "request", side_effect=[(page, headers), ISSUE.Refused("page failed")]):
            with self.assertRaises(ISSUE.Refused): api.comments()
        with mock.patch.object(api, "request", side_effect=[(page, headers), ([], dict(date=headers["date"]))]) as get:
            rows, stamp = api.comments("2026-12-08T00:00:00Z")
            self.assertEqual(rows, page); self.assertGreater(stamp, 0); self.assertEqual(get.call_count, 2)
        for link in ('<https://evil.invalid/comments?page=2>; rel="next"', '<https://api.github.com/user>; rel="next"'):
            with mock.patch.object(api, "request", return_value=(page, {**headers, "link": link})):
                with self.assertRaises(ISSUE.Refused): api.comments()

    def test_api_numeric_repository_pages_use_verified_named_destination(self):
        page=[server_comment(server_request_row())]
        for since in (None,"2026-12-08T00:00:00Z"):
            with self.subTest(since=since):
                api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
                suffix="&since=2026-12-08T00%3A00%3A00Z" if since else ""
                query="per_page=100&sort=created&direction=asc"+suffix
                headers=dict(date="Wed, 09 Dec 2026 00:00:00 GMT")
                next_header=lambda n:{**headers,"link":f'<https://api.github.com/repositories/42/issues/comments?{query}&page={n}>; rel="next"'}
                responses=[(page,next_header(2)),(dict(id=42,full_name=REPO),{}),([],next_header(3)),([],headers)]
                with mock.patch.object(api,"request",side_effect=responses) as get:
                    rows,stamp=api.comments(since)
                self.assertEqual(rows,page);self.assertGreater(stamp,0)
                self.assertEqual([c.args[0] for c in get.call_args_list],
                                 [f"/repos/{REPO}/issues/comments?{query}",f"/repos/{REPO}",
                                  f"/repos/{REPO}/issues/comments?{query}&page=2",
                                  f"/repos/{REPO}/issues/comments?{query}&page=3"])

    def test_numeric_pagination_rejects_wrong_or_unverified_destinations(self):
        page=[server_comment(server_request_row())]
        header=dict(date="Wed, 09 Dec 2026 00:00:00 GMT")
        good=dict(id=42,full_name=REPO)
        cases=[("https://api.github.com/repositories/43/issues/comments?page=2",good),
               ("https://api.github.com/repositories/42/issues/comments?page=2",dict(id=True,full_name=REPO)),
               ("https://api.github.com/repositories/42/issues/comments?page=2",dict(id=0,full_name=REPO)),
               ("https://api.github.com/repositories/42/issues/comments?page=2",dict(id=42,full_name="other/repo")),
               ("https://api.github.com/repositories/42/issues/comments?page=2",dict(id=42,full_name=None)),
               ("https://api.github.com/repositories/42/issues/comments?page=2",[]),
               ("https://api.github.com/repositories/42/issues/comments?page=2",ISSUE.Refused("metadata unavailable")),
               ("https://evil.invalid/repositories/42/issues/comments?page=2",good),
               ("http://api.github.com/repositories/42/issues/comments?page=2",good),
               ("https://api.github.com/repositories/42/issues?page=2",good),
               ("https://api.github.com/repositories/42/issues/comments?page=2#fragment",good)]
        for link,identity in cases:
            with self.subTest(link=link,identity=identity):
                api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
                second=identity if isinstance(identity,Exception) else (identity,{})
                with mock.patch.object(api,"request",side_effect=[(page,{**header,"link":f'<{link}>; rel="next"'}),second]) as get:
                    with self.assertRaises(ISSUE.Refused):api.comments()
                    self.assertLessEqual(get.call_count,2)

    def test_numeric_pagination_failure_and_alias_loop_never_return_partial(self):
        first=[server_comment(server_request_row())]
        header=dict(date="Wed, 09 Dec 2026 00:00:00 GMT")
        first_query="per_page=100&sort=created&direction=asc"
        first_link=f'<https://api.github.com/repositories/42/issues/comments?{first_query}&page=2>; rel="next"'
        for last in (ISSUE.Refused("page two unavailable"),
                     ([],{**header,"link":f'<https://api.github.com/repositories/42/issues/comments?{first_query}>; rel="next"'})):
            api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
            with mock.patch.object(api,"request",side_effect=[(first,{**header,"link":first_link}),(dict(id=42,full_name=REPO),{}),last]) as get:
                with self.assertRaises(ISSUE.Refused):api.comments()
                self.assertEqual(get.call_count,3)

    def test_api_rate_limits_transport_and_exact_json_bytes(self):
        api = ISSUE.ServerAPI(ISSUE.Workspace(REPO, "/tmp", False))
        response = subprocess.CompletedProcess([], 1, b'HTTP/2 429 Too Many Requests\r\nRetry-After: 120\r\n\r\n{}', b'HTTP 429')
        with mock.patch.object(ISSUE, "gh", return_value=response) as call, mock.patch.object(ISSUE.time, "monotonic", return_value=100):
            with self.assertRaises(ISSUE.Refused): api.request("/user")
            self.assertGreaterEqual(api.retry_at, 220)
            with self.assertRaises(ISSUE.Refused): api.request("/user")
            self.assertEqual(call.call_count, 1)
        api.retry_at = 0
        payload = json.dumps(dict(body="first\r\nnext\u200b"), ensure_ascii=False).encode()
        response = subprocess.CompletedProcess([], 0, b'HTTP/2 200 OK\r\nDate: Wed, 09 Dec 2026 00:00:00 GMT\r\n\r\n' + payload, b'')
        with mock.patch.object(ISSUE, "gh", return_value=response):
            self.assertEqual(api.request("/user")[0]["body"], "first\r\nnext\u200b")
        api.retry_at = 0
        with mock.patch.object(ISSUE, "gh", side_effect=subprocess.TimeoutExpired("gh", 40, stderr=b"secret fragment")):
            with self.assertRaises(ISSUE.Refused) as error: api.request("/user")
            self.assertNotIn("secret fragment", str(error.exception))

    def test_state_comments_are_single_line_and_read_back_exactly(self):
        req=server_request_row()
        common=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"])
        records=[dict(common,state="prepared",action="start",body_sha256=req["body_sha256"]),
                 dict(common,state="finished",runner_exit=0)]
        for record in records:
            with self.subTest(state=record["state"]):
                api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False));posted=[];reads=[]
                def reply(path,*,body=None):
                    if body is not None:
                        self.assertEqual(path,f"/repos/{REPO}/issues/1/comments")
                        posted.append(body)
                    else:
                        self.assertEqual(path,f"/repos/{REPO}/issues/comments/300")
                        reads.append(path)
                    row=server_comment(record,300,state=True);row["body"]=posted[0]
                    return row,{}
                with mock.patch.object(api,"request",side_effect=reply):api.record(record)
                expected=ISSUE.STATE_PREFIX+" "+json.dumps(record,ensure_ascii=False,separators=(",",":"))
                self.assertEqual(posted,[expected]);self.assertEqual(len(reads),1)
                self.assertNotIn("\n",posted[0]);self.assertNotIn("\r",posted[0])
                self.assertEqual(ISSUE.server_json(posted[0],ISSUE.STATE_PREFIX),record)

    def test_write_readback_failure_is_not_reposted(self):
        target=ISSUE.Workspace(REPO,"/tmp",False);api=ISSUE.ServerAPI(target)
        req=server_request_row()
        record=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],state="prepared",action="start",body_sha256=req["body_sha256"])
        with mock.patch.object(api,"request",return_value=(dict(id=300,html_url=reference(identifier=300)),{})) as post, \
             mock.patch.object(ISSUE,"read_posted_comment",side_effect=ISSUE.Refused("readback failed")) as read:
            with self.assertRaises(ISSUE.Refused):api.record(record)
            self.assertEqual(post.call_count,1);self.assertEqual(read.call_count,1)
            self.assertGreater(api.retry_at,time.monotonic())

    def test_polling_rejects_missing_dates_invalid_pages_and_repeated_links(self):
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
        for page,headers in (([],{}),({},dict(date="Wed, 09 Dec 2026 00:00:00 GMT")),
                             ([True],dict(date="Wed, 09 Dec 2026 00:00:00 GMT"))):
            with mock.patch.object(api,"request",return_value=(page,headers)):
                with self.assertRaises(ISSUE.Refused):api.comments()
        path=f"https://api.github.com/repos/{REPO}/issues/comments?per_page=100&sort=created&direction=asc"
        with mock.patch.object(api,"request",return_value=([],dict(date="Wed, 09 Dec 2026 00:00:00 GMT",link=f'<{path}>; rel="next"'))):
            with self.assertRaises(ISSUE.Refused):api.comments()

    def test_edited_or_invalid_trusted_state_fails_closed(self):
        index=ISSUE.ServerIndex(REPO,7);req=server_request_row()
        record=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],state="prepared",action="start",body_sha256=req["body_sha256"])
        row=server_comment(record,state=True);row["updated_at"]="2026-12-09T00:00:11Z"
        with self.assertRaises(ISSUE.Refused):index.ingest([row])
        row=server_comment({**record,"state":"unsupported"},identifier=2,state=True)
        with self.assertRaises(ISSUE.Refused):index.ingest([row])

    def test_child_command_metadata_does_not_change_manual_report(self):
        target=ISSUE.Workspace(REPO,"/tmp",False)
        item=dict(exit_code=0,work_result="PARTIAL",seconds=1,final="unchanged",session_id=SID)
        manual=ISSUE.parse_args(["1"])
        body=ISSUE.markdown_comment(manual,item,target)
        self.assertNotIn("Runner request:",body)
        managed=ISSUE.parse_args(["1","--request-id",OTHER,"--body-sha256","a"*64])
        other=ISSUE.markdown_comment(managed,item,target)
        self.assertEqual(other.replace("- Runner request: "+OTHER+"\n",""),body)
        self.assertTrue(other.endswith("unchanged"))

    def test_api_wait_pumps_only_output_and_propagates_failure(self):
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False));api.pump=mock.Mock()
        def success():time.sleep(.06);return 123
        self.assertEqual(api.call(success),123);self.assertGreater(api.pump.call_count,0)
        def failure():time.sleep(.02);raise ISSUE.Refused("fixture unavailable")
        with self.assertRaises(ISSUE.Refused):api.call(failure)
        api.cancelled=lambda:True
        with mock.patch.object(api,"request") as get:
            with self.assertRaises(ISSUE.Refused):api.comments()
            get.assert_not_called()


SERVER_GH_MOCK = r'''
import json,os,sys,fcntl
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
p=Path(os.environ["IR_FIXTURE"])
args=sys.argv[1:]
with (p/"server-lock").open("a") as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 data=json.loads((p/"server-data.json").read_text())
 with (p/"calls.jsonl").open("a") as out:print(json.dumps(dict(tool="gh",args=args,cwd=str(Path.cwd()))),file=out)
 def save():
  (p/"server-data.json").write_text(json.dumps(data))
 def comment(number,body):
  identifier=data.get("next_id",1000);data["next_id"]=identifier+1
  row=dict(id=identifier,body=body,user=dict(id=data.get("user_id",7),login="tester"),
           issue_url=f"https://api.github.com/repos/fixture/one/issues/{number}",
           html_url=f"https://github.com/fixture/one/issues/{number}#issuecomment-{identifier}",
           created_at="2026-12-09T00:00:20Z",updated_at="2026-12-09T00:00:20Z")
  data["comments"].append(row);save();return row
 if args[:2]==["issue","view"]:
  number=int(args[2]);body=data.get("bodies",{}).get(str(number),"合成指示")
  print(json.dumps(dict(number=number,body=body,state="OPEN",url=f"https://github.com/fixture/one/issues/{number}")));sys.exit(0)
 if args[:2]==["issue","comment"]:
  number=int(args[2]);raw=sys.stdin.buffer.read();body=raw.decode()
  (p/f"original-{number}.txt").write_bytes(raw)
  row=comment(number,body)
  if data.get("report_lost"):sys.exit(1)
  print(row["html_url"]);sys.exit(0)
 assert args[0]=="api"
 include="--include" in args
 endpoint=next(a for a in args if a.startswith(("/repos/","/user","repos/")))
 parsed=urlsplit(endpoint);path=parsed.path.lstrip("/")
 post="POST" in args
 headers={"Date":"Wed, 09 Dec 2026 00:00:00 GMT"}
 status=200
 if path=="user":value=dict(id=data.get("user_id",7),login="tester")
 elif path=="repos/fixture/one":value=dict(id=42,full_name="fixture/one")
 elif path=="repos/fixture/one/issues/comments":
  if data.get("fail_comment_fetch") and parse_qs(parsed.query).get("since"):
   print("HTTP/2 500 Internal Server Error\r\nRetry-After: 60\r\n\r\n{}");sys.exit(1)
  value=data["comments"]
  if data.get("advance_comment_clock"):
   from datetime import datetime,timedelta,timezone
   from email.utils import format_datetime
   scan=data.get("comment_scans",0)+1;data["comment_scans"]=scan;save()
   headers["Date"]=format_datetime(datetime(2026,12,9,tzinfo=timezone.utc)+timedelta(seconds=(scan-1)*20),usegmt=True)
   since=parse_qs(parsed.query).get("since",[""])[0]
   value=[r for r in value if r["updated_at"]>since and scan>=data.get("visible_after_scan",{}).get(str(r["id"]),0)]
  if data.get("paged_comments"):
   query=parse_qs(parsed.query);page=int(query.get("page",["1"])[0]);value=value[page-1:page]
   if page<len(data["comments"]):
    query["page"]=[str(page+1)]
    headers["Link"]='<https://api.github.com/repositories/42/issues/comments?'+urlencode(query,doseq=True)+'>; rel="next"'
 elif path.startswith("repos/fixture/one/issues/comments/"):
  identifier=int(path.rsplit("/",1)[1]);value=next(r for r in data["comments"] if r["id"]==identifier)
  if data.get("bad_prepared_readback") and value["body"].startswith("ISSUE_RUNNER_STATE:") and json.loads(value["body"].partition(":")[2]).get("state")=="prepared":
   value={**value,"body":value["body"]+"wrong"}
 elif path.startswith("repos/fixture/one/issues/"):
  number=int(path.split("/")[4])
  if not post and path.endswith("/comments"):
   value=[r for r in data["comments"] if r["issue_url"].endswith("/"+str(number))]
  elif post:
   value=comment(number,json.load(sys.stdin)["body"]);status=201
   if data.get("lost_control") and value["body"].startswith("ISSUE_RUNNER_STATE:") and json.loads(value["body"].partition(":")[2]).get("state") in ("updated","cancelled","receipt"):
    print("HTTP/2 503 Unavailable\r\nRetry-After: 60\r\n\r\n{}")
    sys.exit(1)
   if data.get("lost_prepared") and value["body"].startswith("ISSUE_RUNNER_STATE:") and json.loads(value["body"].partition(":")[2]).get("state")=="prepared":
    print("HTTP/2 503 Unavailable\r\nRetry-After: 60\r\n\r\n{}")
    sys.exit(1)
  else:
   value=dict(number=number,state=data.get("states",{}).get(str(number),"open"),html_url=f"https://github.com/fixture/one/issues/{number}")
   if number in data.get("prs",[]):value["pull_request"]={}
 else:sys.exit(90)
 if include:
  print(f"HTTP/2 {status} OK\r")
  for k,v in headers.items():print(k+": "+v+"\r")
  print("\r")
 print(json.dumps(value))
'''


class ServerDisplay(unittest.TestCase):
    class Terminal(io.StringIO):
        def isatty(self): return True
        def fileno(self): return 99

    def console(self):
        stream=self.Terminal()
        with mock.patch.dict(os.environ,dict(TERM_PROGRAM="vscode",TERM="xterm-256color",TMUX="",STY="")):
            console=ISSUE.ServerConsole(stream)
        return console,stream

    def run_idle_timeout(self,console,columns=100):
        """端末以外の外部I/Oを合成し、実際のサーバ終了処理を通す。"""
        options=ISSUE.parse_args(['--server','--repo',REPO,'--idle-timeout','1'])
        api=mock.Mock(retry_at=0)
        api.request.return_value=({'id':7},{})
        api.comments.return_value=([],1797500000)
        with redirect_stdout(console.stream), \
             mock.patch.object(ISSUE,'workspace',return_value=ISSUE.Workspace(REPO,'/tmp',False)), \
             mock.patch.object(ISSUE.socket,'socket'), \
             mock.patch.object(ISSUE,'ServerAPI',return_value=api), \
             mock.patch.object(ISSUE,'ServerConsole',return_value=console), \
             mock.patch.object(ISSUE.signal,'signal'), \
             mock.patch.object(ISSUE.IssueServer,'idle_expired',return_value=True), \
             mock.patch.object(ISSUE.IssueServer,'collect'), \
             mock.patch.object(ISSUE.os,'get_terminal_size',return_value=os.terminal_size((columns,10))):
            return ISSUE.run_server(options)

    def test_idle_timeout_leaves_final_row_once_after_terminal_restoration(self):
        console,stream=self.console()
        with mock.patch.object(ISSUE.os,'get_terminal_size',return_value=os.terminal_size((100,10))):
            console.event(168,'Started','2026-12-18 23:59',1)
            console.event(168,'Ended PARTIAL','2026-12-19 00:01',2)
            console.set_idle(True)
            expected=console.line(100)
            self.assertEqual(self.run_idle_timeout(console),0)
        raw=stream.getvalue()
        self.assertEqual(raw.count('Final events: '),1)
        self.assertIn('Final events: '+expected,raw)
        self.assertIn('12/19 00:01 #168 Ended PARTIAL -> Idle',raw)
        self.assertGreater(raw.index('Final events: '),raw.rfind('\x1b[r'))
        self.assertGreater(raw.index('Final events: '),raw.index('Finished: server'))
        self.assertFalse(console.active)

    def test_final_row_write_failure_does_not_change_timeout_exit(self):
        console,stream=self.console();write=stream.write
        def output(text):
            if 'Final events:' in text:raise OSError('synthetic console failure')
            return write(text)
        with mock.patch.object(stream,'write',side_effect=output):
            self.assertEqual(self.run_idle_timeout(console),0)
        self.assertFalse(console.active)
        self.assertIn('Finished: server',stream.getvalue())

    def test_fixed_row_keeps_normal_logs_and_uses_bottom_margin(self):
        console,stream=self.console()
        with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((80,10))):
            console.event(1,"Started","01:00",1)
            console.write("日本語のログ\n\x1b[31merror\x1b[0m\n")
            before=stream.getvalue();console.resize();self.assertEqual(stream.getvalue(),before)
            console.event(2,"Started","01:01",2)
            console.restore()
        value=stream.getvalue()
        self.assertIn("\x1b[1;9r",value);self.assertIn("\x1b[10;1H",value)
        self.assertIn("日本語のログ\n\x1b[31merror\x1b[0m\n",value)
        self.assertIn("01:00 #1 Started -> 01:01 #2 Started",value)
        self.assertIn("\x1b[r",value);self.assertIn("\x1b[0m",value)
        self.assertNotIn("\x1b[?1049",value);self.assertNotIn("\x1b[3J",value)

    def test_event_width_uses_whole_ascii_events_and_bounded_memory(self):
        console,stream=self.console();console.enabled=False
        for n in range(100):console.event(n,"Started","01:00",n+1)
        self.assertEqual(len(console.events),64)
        value=console.line(40)
        self.assertLessEqual(len(value),39);self.assertTrue(value.endswith("01:00 #99 Started"))
        self.assertNotIn("01:00 #98 Start",value.replace("01:00 #98 Started",""))
        console.event(3,"Started","00:00",1)
        self.assertTrue(console.line(40).endswith("01:00 #99 Started"))
        self.assertEqual(console.line(2),"")

    def test_idle_suffix_is_current_state_and_keeps_whole_events(self):
        console,stream=self.console()
        with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((80,10))):
            console.event(108,"Ended PARTIAL","20:54",1)
            console.set_idle(True)
            self.assertEqual(console.line(80),"20:54 #108 Ended PARTIAL -> Idle")
            before=stream.getvalue();console.set_idle(True)
            self.assertEqual(stream.getvalue(),before)
            self.assertEqual(console.line(25),"Idle")
            self.assertEqual(len(console.events),1)
            console.set_idle(False)
            self.assertEqual(console.line(80),"20:54 #108 Ended PARTIAL")
            console.restore()

    def test_blocked_suffix_is_current_state_and_keeps_events_on_resize(self):
        console,stream=self.console()
        with mock.patch.object(ISSUE.os,'get_terminal_size',return_value=os.terminal_size((80,10))) as size:
            console.event(263,'Skipped','19:07',1)
            console.set_idle(False,blocked=True)
            self.assertEqual(console.line(80),'19:07 #263 Skipped -> Blocked')
            before=stream.getvalue();console.set_idle(False,blocked=True)
            self.assertEqual(stream.getvalue(),before)
            self.assertEqual(console.line(8),'Blocked');self.assertEqual(console.line(7),'')
            self.assertEqual(len(console.events),1)
            console.write('normal log\n');size.return_value=os.terminal_size((100,12));console.resize()
            self.assertTrue(console.line(100).endswith(' -> Blocked'))
            console.set_idle(False);self.assertEqual(console.line(100),'19:07 #263 Skipped')
            console.set_idle(True);self.assertEqual(console.line(100),'19:07 #263 Skipped -> Idle')
            console.restore()
        self.assertIn('normal log\n',stream.getvalue());self.assertIn('\x1b[r',stream.getvalue())

    def test_remaining_runner_waiting_control_notification_and_unknown_prevent_idle(self):
        index=ISSUE.ServerIndex(REPO,7)
        server=ISSUE.IssueServer(SimpleNamespace(),ISSUE.Workspace(REPO,"/tmp",False),None,index)
        self.addCleanup(server.selector.close)
        console,_=self.console();console.enabled=False;server.console=console
        console.event(108,"Ended PARTIAL","20:54",1)
        server.running[SID]=dict(request=server_request_row(number=72))
        server.pump_output()
        self.assertNotIn("Idle",console.line(100))
        server.running.clear()
        for field,value in (("waiting",ISSUE.deque([server_request_row()])),("pending_control",dict(row={},command=server_request_row())),
                            ("notifications",{SID:dict()}),("pending_ends",{SID:dict()}),("dispatching",True),("stopping",True)):
            previous=getattr(server,field);setattr(server,field,value)
            server.refresh_status();self.assertFalse(console.no_pending_work,field)
            setattr(server,field,previous)
        index.state(dict(schema_version=1,request_id=SID,issue=f"{REPO}#72",state="prepared",action="start",body_sha256="a"*64))
        server.refresh_status();self.assertFalse(console.no_pending_work)
        index.state(dict(schema_version=1,request_id=SID,issue=f"{REPO}#72",state="resolved"))
        server.refresh_status();self.assertTrue(console.no_pending_work)
        server.waiting.append(server_request_row());server.pump_output()
        self.assertFalse(console.no_pending_work)

    def test_idle_follows_last_runner_and_confirmed_end_record_not_work_pass(self):
        index=ISSUE.ServerIndex(REPO,7);api=mock.Mock(retry_at=0)
        server=ISSUE.IssueServer(SimpleNamespace(),ISSUE.Workspace(REPO,"/tmp",False),api,index)
        self.addCleanup(server.selector.close)
        console,_=self.console();console.enabled=False;server.console=console
        request=server_request_row(number=72)
        index.state(dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="prepared",action="start",body_sha256=request["body_sha256"]))
        proc=mock.Mock();proc.poll.return_value=0;proc.stdout.closed=True
        row=dict(event="ended",at=2,time="21:00",work="PARTIAL",cli="PASS",posting="SUCCESS",launched=True,valid=True,exit=0)
        server.running[request["request_id"]]=dict(request=request,proc=proc,channel=SimpleNamespace(closed=True),end=row,event_invalid=False)
        def record(_row, **_fields):
            server.refresh_status();self.assertFalse(console.no_pending_work)
        api.record.side_effect=record
        server.collect(0);server.refresh_status()
        self.assertEqual(console.line(100),"21:00 #72 Ended PARTIAL -> Idle")
        self.assertEqual(row["work"],"PARTIAL")

    def test_idle_stays_hidden_after_failed_end_record_and_during_admission(self):
        index=ISSUE.ServerIndex(REPO,7);api=mock.Mock(retry_at=0)
        options=SimpleNamespace(max_running=1,exclude_issue=[],poll_interval=30)
        server=ISSUE.IssueServer(options,ISSUE.Workspace(REPO,"/tmp",False),api,index)
        self.addCleanup(server.selector.close)
        console,_=self.console();console.enabled=False;server.console=console
        request=server_request_row();server.waiting.append(request)
        def eligible(_request):
            self.assertEqual(list(server.waiting),[])
            server.pump_output();self.assertFalse(console.no_pending_work)
            return True
        api.record.side_effect=ISSUE.Refused("state receipt lost")
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"eligible",side_effect=eligible),mock.patch.object(ISSUE.subprocess,"Popen") as launch:
            server.dispatch()
        launch.assert_not_called();server.refresh_status()
        self.assertFalse(server.dispatching)
        self.assertFalse(console.no_pending_work)

    def queue_server(self,count=0):
        server=ExecutionEndRecords.server(self,count)
        server.options.max_running=2;server.options.exclude_issue=[]
        server.options.queue_policy='ready-fifo';server.options.idle_timeout=30
        stream=io.StringIO();server.console=ISSUE.ServerConsole(stream)
        return server,stream

    def test_blocked_waits_do_not_start_idle_timeout_or_emit_extra_logs(self):
        for states in (('WAITING',),('BLOCKED',),('EXCLUSIVE',),('USAGE',),('WAITING','BLOCKED','USAGE')):
            with self.subTest(states=states):
                server,stream=self.queue_server()
                for n,state in enumerate(states,1):
                    request=server_request_row(n,n);server.waiting.append(request)
                    server.waiting_states[request['request_id']]=(state,'synthetic_wait')
                with redirect_stdout(stream),mock.patch.object(ISSUE.time,'monotonic',return_value=100) as clock:
                    server.refresh_status();before=stream.getvalue();clock.return_value=1000;server.refresh_status()
                    self.assertEqual(stream.getvalue(),before)
                    self.assertEqual(server.console.line(80),'Blocked')
                    self.assertFalse(server.is_idle());self.assertFalse(server.idle_expired())
                    self.assertIsNone(server.idle_since);self.assertEqual(server.poll_delay(),30)
                    server.waiting.clear();server.refresh_status()
                    self.assertEqual(server.console.line(80),'Idle');self.assertEqual(server.idle_since,1000)
                self.assertEqual(len(server.console.events),0)
                self.assertNotIn('\x1b',stream.getvalue());self.assertNotIn('Confirming',stream.getvalue())

    def test_blocked_stays_hidden_for_running_admission_management_and_confirmation(self):
        server,stream=self.queue_server();request=server_request_row()
        server.waiting.append(request);rid=request['request_id'];server.waiting_states[rid]=('BLOCKED','dependency_terminal_evidence')
        with redirect_stdout(stream):
            server.refresh_status();self.assertEqual(server.console.line(80),'Blocked')
            for field,value in (('running',{SID:dict()}),('dispatching',True),('stopping',True),
                                ('pending_control',dict(command=management_request(2,request))),
                                ('notifications',{SID:dict()}),('pending_ends',{SID:dict()})):
                previous=getattr(server,field);setattr(server,field,value)
                server.refresh_status();self.assertEqual(server.console.line(80),'',field)
                setattr(server,field,previous);server.refresh_status()
                self.assertEqual(server.console.line(80),'Blocked')
            for action in ('update','cancel','stop','release','notify'):
                server.waiting.append(management_request(2,request,action=action))
                server.refresh_status();self.assertEqual(server.console.line(80),'',action)
                server.waiting.pop()
            server.waiting_states[rid]=('READY','verified');server.refresh_status()
            self.assertEqual(server.console.line(80),'')
            del server.waiting_states[rid];server.refresh_status();self.assertEqual(server.console.line(80),'')
            server.waiting_states[rid]=('BLOCKED','dependency_terminal_evidence')
            unknown=server_request_row(3,3)
            server.index.state(dict(schema_version=1,request_id=unknown['request_id'],issue=unknown['issue'],state='prepared',
                                    action='start',body_sha256=unknown['body_sha256']))
            server.refresh_status();self.assertEqual(server.console.line(80),'')
            server.index.state(dict(schema_version=1,request_id=unknown['request_id'],issue=unknown['issue'],state='resolved'))
            server.refresh_status();self.assertEqual(server.console.line(80),'Blocked')
        self.assertIsNone(server.idle_since);self.assertNotIn('Confirming',server.console.line(80))

    def test_blocked_disappears_during_dispatch_and_returns_for_deferred_waits(self):
        server,stream=self.queue_server();request=server_request_row();server.waiting.append(request)
        server.waiting_states[request['request_id']]=('WAITING','dependency_pending')
        def dependency(_request):
            server.pump_output();self.assertEqual(server.console.line(80),'')
            server.console.write('native progress\n')
            return 'WAITING','dependency_pending'
        with redirect_stdout(stream),mock.patch.object(server,'dependency_state',side_effect=dependency), \
             mock.patch.object(ISSUE.subprocess,'Popen') as launch:
            server.refresh_status();self.assertEqual(server.console.line(80),'Blocked')
            server.dispatch();server.pump_output()
            self.assertEqual(server.console.line(80),'Blocked')
        launch.assert_not_called();self.assertEqual(list(server.waiting),[request])
        self.assertIn('native progress\n',stream.getvalue());self.assertEqual(stream.getvalue().count('Queue:'),1)

    def test_queue_waits_for_classification_without_reporting_false_blocked(self):
        server,stream=self.queue_server();request=server_request_row()
        server.waiting.append(request)
        with redirect_stdout(stream):
            server.refresh_status()
            self.assertIsNone(server.console.queue_signature)
            self.assertFalse(server.console.no_pending_work)
            server.waiting_state(request,'WAITING','dependency_pending')
            server.pump_output();server.pump_output()
        self.assertEqual(server.queue_counts()['dependency'],1)
        self.assertEqual(stream.getvalue().count('Queue:'),1)
        self.assertNotIn('blocked 1',stream.getvalue())
        self.assertIsNone(server.idle_since)

    def test_queue_preserves_deferred_counts_and_live_events_during_dispatch(self):
        server,stream=self.queue_server(1)
        requests=[server_request_row(n,n,**({'exclusive_with':[1]} if n==3 else {'cli':'claude'} if n==5 else {})) for n in range(2,7)]
        server.waiting.extend(requests)
        states=(('WAITING','dependency_pending'),('EXCLUSIVE','execution_wait'),('BLOCKED','instruction_revision_mismatch'),
                ('USAGE','usage_reset_pending'),('READY','verified'))
        server.waiting_states.update({r['request_id']:state for r,state in zip(requests,states)})
        server.usage_holds[SID]=dict(cli='claude')
        worker=next(iter(server.running.values()));worker['buffer']=b''
        def dependency(request):
            return ('WAITING','dependency_pending') if request is requests[0] else ('BLOCKED','instruction_revision_mismatch') if request is requests[2] else ('READY','verified')
        def eligible(request):
            self.assertIs(request,requests[-1]);self.assertEqual(list(server.waiting),[])
            server.pump_output()
            self.assertEqual(server.console.queue_signature,initial)
            self.assertFalse(server.console.no_pending_work)
            server.relay(worker,b'synthetic native progress\n')
            server.event(worker['request'],'Notify ACK')
            return False
        with redirect_stdout(stream):
            server.refresh_status();initial=server.console.queue_signature
            with mock.patch.object(server,'dependency_state',side_effect=dependency),mock.patch.object(server,'refresh_usage_holds'), \
                 mock.patch.object(server,'eligible',side_effect=eligible),mock.patch.object(ISSUE.subprocess,'Popen') as launch:
                server.dispatch()
            server.pump_output();server.pump_output()
        launch.assert_not_called()
        self.assertEqual(list(server.waiting),requests[:-1])
        self.assertEqual(server.queue_counts(),dict(running='1/2',ready=0,dependency=1,exclusive=1,blocked=1,usage=1,unconfirmed=0))
        self.assertEqual(stream.getvalue().count('Queue:'),2)
        self.assertNotIn('dependency 0',stream.getvalue())
        self.assertIn('synthetic native progress',stream.getvalue())
        self.assertIn('#1 Notify ACK',server.console.line(160))
        self.assertNotIn('Idle',server.console.line(160))

    def test_queue_publishes_unconfirmed_preparation_only_after_dispatch(self):
        server,stream=self.queue_server();request=server_request_row()
        server.waiting.append(request);server.waiting_states[request['request_id']]=('READY','verified')
        def record(row,**fields):
            self.assertEqual(row['state'],'prepared')
            server.pump_output()
            self.assertEqual(server.console.queue_signature,initial)
            self.assertFalse(server.console.no_pending_work)
            raise ISSUE.Refused('synthetic readback lost')
        with redirect_stdout(stream):
            server.refresh_status();initial=server.console.queue_signature
            with mock.patch.object(server,'eligible',return_value=True),mock.patch.object(server.api,'record',side_effect=record) as post, \
                 mock.patch.object(ISSUE.subprocess,'Popen') as launch:
                server.dispatch()
            server.pump_output();server.pump_output()
        post.assert_called_once();launch.assert_not_called()
        self.assertEqual(stream.getvalue().count('Queue:'),2)
        self.assertEqual(server.queue_counts()['unconfirmed'],1)
        self.assertFalse(server.is_idle());self.assertIsNone(server.idle_since)

    def test_fixed_events_show_issue_and_time_without_request_uuid(self):
        console,_=self.console();console.enabled=False
        server=ISSUE.IssueServer(SimpleNamespace(),ISSUE.Workspace(REPO,"/tmp",False),None,None)
        self.addCleanup(server.selector.close);server.console=console
        for number in (148,149):
            request=server_request_row(number,number);original=dict(request)
            worker=dict(request=request,event_buffer=b"",started=False,end=None,event_invalid=False)
            row=dict(event="started",time="18:12",at=number)
            server.display_events(worker,json.dumps(row).encode()+b"\n")
            self.assertEqual(worker["request"],original)
        self.assertEqual(console.line(80),"18:12 #148 Started -> 18:12 #149 Started")
        console.event(148,"Ended PARTIAL","18:20",150)
        self.assertIn("18:20 #148 Ended PARTIAL",console.line(80))
        self.assertNotIn("@",console.line(80))

    def test_fixed_event_date_appears_only_at_day_changes_and_survives_redraw(self):
        console, _ = self.console(); console.enabled = False
        console.event(1, "Started", "2026-12-15 23:58", 1)
        console.event(1, "Ended PASS", "2026-12-16 00:01", 2)
        console.event(2, "Started", "2026-12-16 00:02", 3)
        expected = "23:58 #1 Started -> 12/16 00:01 #1 Ended PASS -> 00:02 #2 Started"
        self.assertEqual(console.line(100), expected)
        with mock.patch.object(ISSUE, "console_time", return_value="2027-01-01 12:00:00 JST"):
            self.assertEqual(console.line(100), expected)
            self.assertEqual(console.line(24), "00:02 #2 Started")
        console.event(2, "Ended PASS", "2027-01-01 00:03", 4)
        self.assertIn("01/01 00:03 #2 Ended PASS", console.line(150))

    def test_delayed_fixed_event_keeps_date_boundary_in_monotonic_order(self):
        console, _ = self.console(); console.enabled = False
        console.event(2, "Started", "2026-12-16 00:02", 3)
        console.event(1, "Started", "2026-12-15 23:59", 1)
        console.event(1, "Ended PASS", "2026-12-16 00:01", 2)
        self.assertEqual(console.line(120),
                         "23:59 #1 Started -> 12/16 00:01 #1 Ended PASS -> 00:02 #2 Started")

    def test_fixed_event_day_boundary_is_preserved_when_memory_discards_old_events(self):
        console, _ = self.console(); console.enabled = False
        console.event(1, "Started", "2026-12-15 23:59", 1)
        for number in range(2, 66):
            console.event(number, "Started", "2026-12-16 00:00", number)
        self.assertEqual(len(console.events), 64)
        self.assertTrue(console.line(10000).startswith("12/16 00:00 #2 Started"))
        console.event(66, "Started", "2026-12-16 00:01", 66)
        self.assertTrue(console.line(10000).startswith("00:00 #3 Started"))

    def test_child_fixed_events_keep_validated_occurrence_dates(self):
        server = ISSUE.IssueServer(SimpleNamespace(), ISSUE.Workspace(REPO, "/tmp", False), None, None)
        self.addCleanup(server.selector.close)
        console, _ = self.console(); console.enabled = False; server.console = console
        for number, stamp in ((1, "2026-12-31 23:59"), (2, "2027-01-01 00:01")):
            worker = dict(request=server_request_row(number, number), event_buffer=b"", started=False, end=None, event_invalid=False)
            row = dict(event="started", time=stamp, at=number)
            server.display_events(worker, json.dumps(row).encode() + b"\n")
            self.assertFalse(worker["event_invalid"])
        self.assertEqual(console.line(100), "23:59 #1 Started -> 01/01 00:01 #2 Started")
        worker = dict(request=server_request_row(), event_buffer=b"", started=False, end=None, event_invalid=False)
        server.display_events(worker, json.dumps(dict(event="started", time="2026-02-30 00:01", at=3)).encode() + b"\n")
        self.assertTrue(worker["event_invalid"])
        self.assertEqual(len(console.events), 2)

    def test_resize_keeps_fixed_row_and_recovers_from_small_terminal(self):
        console,stream=self.console()
        for columns,lines,active in ((80,10,True),(100,12,True),(64,8,True),(40,3,False),(100,12,True)):
            with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((columns,lines))):
                console.event(1,"Started","01:00",1)
                self.assertEqual(console.active,active)
                console.write("normal\n")
        console.restore()
        self.assertIn("\x1b[1;11r",stream.getvalue());self.assertIn("normal\n",stream.getvalue())
        self.assertNotIn("disabled after terminal resize",stream.getvalue())

    def test_partial_output_defers_control_updates_until_newline(self):
        console,stream=self.console()
        with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((80,10))):
            console.event(1,"Started","01:00",1)
            console.write("partial 日本語 e\u0301 🙂")
        before=stream.getvalue()
        with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((64,8))):
            console.event(1,"Ended PARTIAL","01:01",2);console.resize()
            self.assertEqual(stream.getvalue(),before)
            console.write(" finished\n")
            self.assertEqual(console.size,os.terminal_size((64,8)))
            self.assertTrue(console.active)
            self.assertIn("partial 日本語 e\u0301 🙂 finished\n",stream.getvalue())
            console.write("last partial")
            console.restore()
        self.assertIn("last partial\n\x1b[J",stream.getvalue())
        self.assertFalse(console.active)

    def test_known_multiplexer_and_byobu_backends_are_detected(self):
        base=dict(TERM_PROGRAM="",TERM="screen-256color",TMUX="",STY="",BYOBU_BACKEND="")
        cases=[dict(TERM_PROGRAM="tmux",TMUX="/tmp/fixture,123,0"),
               dict(TMUX="/tmp/fixture,123,0",TERM="tmux-256color"),
               dict(TMUX="/tmp/fixture,123,0",BYOBU_BACKEND="tmux"),
               dict(STY="123.fixture",TERM="screen"),
               dict(STY="123.fixture",BYOBU_BACKEND="screen"),
               dict(TERM_PROGRAM="tmux",TERM="screen.xterm-256color")]
        for case in cases:
            with self.subTest(case=case),mock.patch.dict(os.environ,{**base,**case}):
                self.assertTrue(ISSUE.ServerConsole(self.Terminal()).enabled)

    def test_byobu_config_alone_does_not_enable_fixed_output(self):
        base=dict(TERM_PROGRAM="",TERM="screen-256color",TMUX="",STY="",BYOBU_BACKEND="tmux")
        for extra in ({},{"BYOBU_BACKEND":"screen"},{"TERM":"dumb","TMUX":"session"}):
            with mock.patch.dict(os.environ,{**base,**extra}):
                self.assertFalse(ISSUE.ServerConsole(self.Terminal()).enabled)

    def test_unknown_terminal_and_unverified_multiplexer_fallback(self):
        for env in (dict(TERM_PROGRAM="unknown",TERM="xterm"),dict(TERM_PROGRAM="vscode",TERM="dumb"),
                    dict(TERM_PROGRAM="vscode",TERM="xterm",TMUX="session")):
            with mock.patch.dict(os.environ,env):
                console=ISSUE.ServerConsole(self.Terminal());self.assertFalse(console.enabled)
        with mock.patch.dict(os.environ,dict(TERM_PROGRAM="vscode",TERM="xterm",TMUX="",STY="")):
            console=ISSUE.ServerConsole(io.StringIO());console.event(1,"Started","00:00",1);console.write("plain\n")
            self.assertEqual(console.stream.getvalue(),"plain\n")

    def test_terminal_control_failure_does_not_block_normal_output(self):
        class Broken(self.Terminal):
            def write(self,text):
                if "\x1b" in text:raise OSError("control unavailable")
                return super().write(text)
        console,_=self.console();console.stream=Broken()
        with mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((80,10))):
            console.event(1,"Started","00:00",1);console.restore();console.write("normal\n")
        self.assertFalse(console.enabled);self.assertEqual(console.stream.getvalue(),"normal\n")

    def test_stop_handler_defers_display_with_an_api_wait_thread(self):
        import threading
        console,stream=self.console()
        server=ISSUE.IssueServer(SimpleNamespace(),ISSUE.Workspace(REPO,"/tmp",False),None,None)
        self.addCleanup(server.selector.close);server.console=console
        original=stream.write;pending=True
        ready=threading.Event();done=threading.Event()
        def worker():ready.set();done.wait()
        thread=threading.Thread(target=worker);thread.start();ready.wait()
        def write(text):
            nonlocal pending
            if pending:
                pending=False
                os.kill(os.getpid(),signal.SIGTERM)
                time.sleep(.03)
            return original(text)
        previous=signal.signal(signal.SIGTERM,server.stop)
        try:
            with redirect_stdout(console),mock.patch.object(stream,"write",side_effect=write), \
                 mock.patch.object(ISSUE.os,"get_terminal_size",return_value=os.terminal_size((80,10))):
                console.event(1,"Started","01:00",1)
                self.assertTrue(server.stopping)
                self.assertNotIn("Stopping:",stream.getvalue())
                server.pump_output();server.pump_output()
                self.assertEqual(stream.getvalue().count("Stopping:"),1)
                console.restore()
        finally:
            signal.signal(signal.SIGTERM,previous);done.set();thread.join()
        self.assertFalse(console.active)

    def test_display_pipe_fragmentation_validation_and_no_duplicate_start(self):
        opts=SimpleNamespace();target=ISSUE.Workspace(REPO,"/tmp",False)
        server=ISSUE.IssueServer(opts,target,None,None);self.addCleanup(server.selector.close)
        server.console=mock.Mock()
        worker=dict(request=server_request_row(),event_buffer=b"",started=False,end=None,event_invalid=False)
        row=dict(event="started",time="01:00",at=1);raw=json.dumps(row).encode()+b"\n"
        server.display_events(worker,raw[:4]);server.display_events(worker,raw[4:]);server.display_events(worker,raw)
        self.assertEqual(server.console.event.call_count,1)
        self.assertEqual(server.console.event.call_args.args,(1,"Started","01:00",1))
        self.assertEqual(server.console.event.call_args.kwargs,{})
        for bad in (dict(row,time="\x1b[31m"),dict(row,extra="private"),dict(row,at=True)):
            server.display_events(worker,json.dumps(bad).encode()+b"\n")
        self.assertTrue(worker["event_invalid"]);self.assertEqual(server.console.event.call_count,1)

    def test_usage_limit_end_is_structured_and_keeps_legacy_end_frames_readable(self):
        target = ISSUE.Workspace(REPO,"/tmp",False)
        server = ISSUE.IssueServer(SimpleNamespace(), target, None, None)
        self.addCleanup(server.selector.close)
        read, write = os.pipe(); self.addCleanup(os.close, read)
        item = dict(work_result=ISSUE.UNKNOWN, posting="NOT_POSTED", launch_started=True,
                    execution_result="FAIL", cli_failure_kind="USAGE_LIMIT")
        ISSUE.server_display_event(SimpleNamespace(server_event_fd=write, cli="claude"), "ended", item, 3)
        raw = os.read(read, 65536)
        worker = dict(request=server_request_row(cli="claude"), event_buffer=b"", started=True, end=None, event_invalid=False)
        server.display_events(worker, raw)
        self.assertFalse(worker["event_invalid"])
        self.assertEqual(worker["end"]["cli"], "USAGE_LIMIT")
        self.assertEqual(worker["end"]["exit"], 3)
        legacy = json.loads(raw); legacy["cli"] = "FAIL"
        worker.update(end=None, event_buffer=b"")
        server.display_events(worker, json.dumps(legacy).encode()+b"\n")
        self.assertFalse(worker["event_invalid"])
        self.assertEqual(worker["end"]["cli"], "FAIL")

    def test_end_display_distinguishes_work_cli_and_publication(self):
        target=ISSUE.Workspace(REPO,"/tmp",False)
        cases=[("PASS","PASS","SUCCESS",True,True,0,"Ended PASS"),
               ("PARTIAL","PASS","SUCCESS",True,True,0,"Ended PARTIAL"),
               ("FAIL","PASS","SUCCESS",True,True,0,"Ended FAIL"),
               ("PASS","PASS",ISSUE.UNKNOWN,True,True,3,"Ended PASS:REPORT_ERR"),
               (None,"FAIL","NOT_POSTED",True,True,3,"Ended UNKNOWN:CLI_ERR"),
               (None,"USAGE_LIMIT","NOT_POSTED",True,True,3,"Ended UNKNOWN:USAGE_LIMIT"),
               (ISSUE.UNKNOWN,"PASS","SUCCESS",True,False,3,"Ended UNKNOWN:INVALID_REPORT"),
               (None,"FAIL","NOT_POSTED",False,True,2,"Ended NOT_STARTED")]
        for work,cli,posting,launched,valid,code,expected in cases:
            with self.subTest(expected=expected):
                server=ISSUE.IssueServer(SimpleNamespace(),target,None,None)
                self.addCleanup(server.selector.close);server.console=mock.Mock()
                row=dict(event="ended",at=1,time="01:00",work=work,cli=cli,posting=posting,launched=launched,valid=valid,exit=code)
                proc=mock.Mock();proc.poll.return_value=code;proc.stdout.closed=True
                server.running[SID]=dict(proc=proc,request=server_request_row(),channel=SimpleNamespace(closed=True),end=row,event_invalid=False)
                with mock.patch.object(server.selector,"select",return_value=[]),mock.patch.object(server,"record"):
                    server.collect(0)
                self.assertEqual(server.console.event.call_args.args[1],expected)
                self.assertEqual(server.console.event.call_args.args,(1,expected,"01:00",1))
                self.assertEqual(server.console.event.call_args.kwargs,{})
                self.assertEqual(server.running,{})

    def test_pty_emits_scrolling_region_and_restores_without_alternate_screen(self):
        import termios
        master,slave=os.openpty()
        self.addCleanup(os.close,master);self.addCleanup(os.close,slave)
        fcntl.ioctl(slave,termios.TIOCSWINSZ,__import__('struct').pack("HHHH",8,80,0,0))
        stream=os.fdopen(os.dup(slave),"w",buffering=1);self.addCleanup(stream.close)
        with mock.patch.dict(os.environ,dict(TERM_PROGRAM="vscode",TERM="xterm",TMUX="",STY="")):
            console=ISSUE.ServerConsole(stream);console.event(1,"Started","01:00",1);console.write("log\n")
            console.set_idle(False,blocked=True);console.restore()
        os.set_blocking(master,False);data=b"";deadline=time.monotonic()+1
        while time.monotonic()<deadline:
            try:data+=os.read(master,8192)
            except BlockingIOError:
                if b"\x1b[r" in data:break
                time.sleep(.005)
        self.assertIn(b"\x1b[1;7r",data);self.assertIn(b"log\r\n",data);self.assertIn(b"\x1b[r",data);self.assertIn(b"\x1b[0m",data)
        self.assertIn(b"01:00 #1 Started -> Blocked",data)
        self.assertNotIn(b"\x1b[?1049",data)

    def test_display_metadata_contains_no_arbitrary_values_and_broken_pipe_is_ignored(self):
        read,write=os.pipe()
        options=SimpleNamespace(server_event_fd=write)
        item=dict(work_result=SECRET_VALUES[0],posting="private payload",execution_result="PASS",launch_started=True)
        ISSUE.server_display_event(options,"ended",item,3)
        raw=os.read(read,4096);os.close(read)
        self.assertNotIn(SECRET_VALUES[0].encode(),raw);self.assertNotIn(b"private payload",raw)
        self.assertEqual(json.loads(raw)["work"],ISSUE.UNKNOWN)
        read,write=os.pipe();os.close(read)
        ISSUE.server_display_event(SimpleNamespace(server_event_fd=write),"ended",item,3)

    def test_event_order_uses_monotonic_clock_even_if_wall_clock_moves_back(self):
        read,write=os.pipe()
        with mock.patch.object(ISSUE.time,"monotonic_ns",side_effect=[10,20]), \
             mock.patch.object(ISSUE.time,"time_ns",side_effect=[200,100]):
            options=SimpleNamespace(server_event_fd=write)
            ISSUE.server_display_event(options,"started")
            ISSUE.server_display_event(options,"ended",dict(work_result="PASS",posting="SUCCESS",execution_result="PASS",launch_started=True),0)
        rows=[json.loads(line) for line in os.read(read,4096).splitlines()];os.close(read)
        self.assertEqual([r["at"] for r in rows],[10,20])

    def test_tmux_emulated_scrollback_preserves_earliest_log(self):
        self.check_tmux_history(False)

    def test_byobu_tmux_backend_preserves_status_and_history(self):
        self.check_tmux_history(True)

    def check_tmux_history(self, byobu):
        if not shutil.which("tmux"):self.skipTest("optional tmux emulator unavailable")
        import shlex
        with tempfile.TemporaryDirectory(prefix="issue-terminal-test-") as folder:
            root=Path(folder);socket=str(root/"socket");script=root/"screen.py"
            script.write_text("import sys,time,json,os;sys.path.insert(0,"+repr(str(SCRIPT.parent))+");import test_issue as t\n"
                              "from pathlib import Path\n"
                              "c=t.ISSUE.ServerConsole(sys.stdout);assert c.enabled;c.event(1,'Started','01:00',1)\n"
                              "for i in range(50): c.write('HISTORY-'+str(i)+'\\n')\n"
                              "c.event(2,'Started','01:01',2);c.event(1,'Ended PARTIAL','01:20',3)\n"
                              "c.write('PARTIAL-日本語-e\\u0301-🙂');c.flush()\n"
                              "Path("+repr(str(root/"ready"))+").write_text(json.dumps(dict(enabled=c.enabled,backend=os.environ.get('BYOBU_BACKEND',''))))\n"
                              "initial=c.size\n"
                              "while not Path("+repr(str(root/"stop"))+").exists():\n"
                              " if os.get_terminal_size()!=c.size and c.line_open:c.write('-PARTIAL-END\\n')\n"
                              " c.resize()\n"
                              " if c.size!=initial:\n"
                              "  initial=c.size;c.write('AFTER-RESIZE-'+str(c.size.columns)+','+str(c.size.lines)+' 日本語 e\\u0301 🙂'+('x'*160)+'\\n');c.flush()\n"
                              "  Path("+repr(str(root/"resized"))+").write_text(str(c.size.columns)+','+str(c.size.lines))\n"
                              " time.sleep(.03)\n"
                              "c.restore();print('SHELL-READY',flush=True)\n"
                              "Path("+repr(str(root/"restored"))+").touch();time.sleep(15)\n")
            command=["tmux","-S",socket,"-f","/dev/null"]
            env=dict(os.environ)
            for key in ("TMUX","STY","BYOBU_BACKEND"):env.pop(key,None)
            if byobu:env["BYOBU_BACKEND"]="tmux"
            try:
                result=subprocess.run([*command,"new-session","-d","-s","isolated","-x","80","-y","10",
                                       shlex.join([sys.executable,"-B",str(script)])],capture_output=True,timeout=5,env=env)
                self.assertEqual(result.returncode,0,result.stderr)
                # byobu相当の二段ステータスを隔離サーバだけに設定し、既存セッションへ接続しない。
                if byobu:
                    subprocess.run([*command,"set-option","-g","status","2"],check=True,capture_output=True,timeout=5)
                deadline=time.monotonic()+5
                while not (root/"ready").exists() and time.monotonic()<deadline:time.sleep(.03)
                self.assertTrue((root/"ready").exists())
                probe=json.loads((root/"ready").read_text());self.assertTrue(probe["enabled"])
                if byobu:self.assertEqual(probe["backend"],"tmux")
                history=subprocess.run([*command,"capture-pane","-p","-S","-1000","-t","isolated"],capture_output=True,text=True,timeout=5)
                self.assertEqual(history.returncode,0,history.stderr)
                for number in range(50):self.assertIn(f"HISTORY-{number}\n",history.stdout)
                self.assertIn("01:00 #1 Started -> 01:01 #2 Started -> 01:20 #1 Ended PARTIAL",history.stdout)
                for columns,rows in ((100,14),(64,14),(64,8),(139,32),(153,27),(153,33),(80,10),(40,3),(100,14)):
                    subprocess.run([*command,"resize-window","-t","isolated","-x",str(columns),"-y",str(rows)],check=True,capture_output=True,timeout=5)
                    deadline=time.monotonic()+5
                    expected=subprocess.run([*command,"display-message","-p","-t","isolated","#{pane_width},#{pane_height}"],check=True,capture_output=True,text=True,timeout=5).stdout.strip()
                    while time.monotonic()<deadline:
                        if (root/"resized").exists() and (root/"resized").read_text()==expected:break
                        time.sleep(.03)
                    self.assertEqual((root/"resized").read_text(),expected)
                    resized=subprocess.run([*command,"capture-pane","-p","-S","-1000","-t","isolated"],capture_output=True,text=True,timeout=5)
                    with self.subTest(columns=columns,rows=rows):
                        height=int(expected.split(",")[1]);active=columns>=64 and height>=4
                        self.assertEqual(resized.stdout.count("01:20 #1 Ended PARTIAL"),int(active))
                        self.assertNotIn("disabled after terminal resize",resized.stdout)
                        for number in range(50):self.assertIn(f"HISTORY-{number}\n",resized.stdout)
                        pane=subprocess.run([*command,"capture-pane","-p","-t","isolated"],capture_output=True,text=True,timeout=5)
                        if active:self.assertIn("01:20 #1 Ended PARTIAL",pane.stdout.splitlines()[-1])
                        self.assertIn("AFTER-RESIZE-"+expected,resized.stdout)
                        self.assertIn("PARTIAL-日本語-e\u0301-🙂-PARTIAL-END",resized.stdout)
                (root/"stop").touch()
                deadline=time.monotonic()+5
                while not (root/"restored").exists() and time.monotonic()<deadline:time.sleep(.03)
                self.assertTrue((root/"restored").exists())
                history=subprocess.run([*command,"capture-pane","-p","-S","-1000","-t","isolated"],capture_output=True,text=True,timeout=5)
                self.assertIn("HISTORY-0\n",history.stdout);self.assertIn("SHELL-READY",history.stdout)
                if byobu:
                    status=subprocess.run([*command,"show-option","-gv","status"],capture_output=True,text=True,timeout=5)
                    self.assertEqual(status.stdout.strip(),"2")
            finally:
                subprocess.run([*command,"kill-server"],capture_output=True,timeout=5)

    def test_screen_native_scrollback_and_restore_when_available(self):
        if not shutil.which("screen"):self.skipTest("GNU Screen is not installed; native acceptance pending")
        with tempfile.TemporaryDirectory(prefix="issue-screen-test-") as folder:
            root=Path(folder);sockets=root/"sockets";sockets.mkdir(mode=0o700)
            script=root/"display.py"
            script.write_text("import sys,time;sys.path.insert(0,"+repr(str(SCRIPT.parent))+");import test_issue as t\n"
                              "from pathlib import Path\n"
                              "c=t.ISSUE.ServerConsole(sys.stdout);assert c.enabled;c.event(1,'Started','01:00',1)\n"
                              "for i in range(80):c.write('SCREEN-HISTORY-'+str(i)+'\\n')\n"
                              "c.event(1,'Ended PARTIAL','01:20',2)\n"
                              "Path("+repr(str(root/"ready"))+").touch()\n"
                              "while not Path("+repr(str(root/"stop"))+").exists():time.sleep(.03)\n"
                              "c.restore();print('SHELL-READY',flush=True)\n"
                              "Path("+repr(str(root/"restored"))+").touch();time.sleep(15)\n")
            env=dict(os.environ,HOME=str(root),SCREENDIR=str(sockets),SCREENRC="/dev/null",SYSSCREENRC="/dev/null",TERM="xterm")
            for key in ("TMUX","STY"):env.pop(key,None)
            command=["screen","-S","isolated"]
            try:
                result=subprocess.run(["screen","-c","/dev/null","-h","1000","-DmS","isolated",sys.executable,"-B",str(script)],
                                      env=env,capture_output=True,timeout=5)
                self.assertEqual(result.returncode,0,result.stderr)
                deadline=time.monotonic()+5
                while not (root/"ready").exists() and time.monotonic()<deadline:time.sleep(.03)
                self.assertTrue((root/"ready").exists())
                capture=root/"capture"
                subprocess.run([*command,"-X","hardcopy","-h",str(capture)],env=env,check=True,capture_output=True,timeout=5)
                self.assertIn("SCREEN-HISTORY-0",capture.read_text())
                self.assertIn("01:20 #1 Ended PARTIAL",capture.read_text())
                (root/"stop").touch();deadline=time.monotonic()+5
                while not (root/"restored").exists() and time.monotonic()<deadline:time.sleep(.03)
                self.assertTrue((root/"restored").exists())
            finally:
                subprocess.run([*command,"-X","quit"],env=env,capture_output=True,timeout=5)


def management_request(identifier, target, *, action="update", **fields):
    row = dict(schema_version=1, request_id=server_request_row(identifier)["request_id"],
               issue=target["issue"], action=action, target_request_id=target["request_id"])
    if action == "update":
        row.update(body_sha256=target["body_sha256"], exclusive_with=[])
    row.update(fields)
    return row


class RequestPriority(unittest.TestCase):
    """優先度の入力検査、評価順、待機列の格納順、旧要求との互換を保証する。"""

    def server(self, requests, *, policy="ready-fifo", slots=0):
        index=ISSUE.ServerIndex(REPO,7)
        waiting=index.ingest([server_comment(r,n) for n,r in enumerate(requests,1)])
        server=ISSUE.IssueServer(SimpleNamespace(poll_interval=30,exclude_issue=[],max_running=slots,queue_policy=policy),
                                 ISSUE.Workspace(REPO,"/tmp",False),mock.Mock(retry_at=0),index)
        server.waiting.extend(waiting);server.console=mock.Mock()
        self.addCleanup(server.selector.close)
        return server

    def evaluated(self, server):
        order=[]
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"controls"),mock.patch.object(
                server,"waiting_state",side_effect=lambda request,*_:order.append(request["request_id"])):
            server.dispatch()
        return order

    def test_values_are_limited_to_start_and_resume(self):
        for value in ("high","medium","low"):
            row=server_request_row(priority=value)
            self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1),row)
        for value in (None,"High","urgent",1,True,[],{}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(server_request_row(priority=value)),REPO,1)
        for action in ("update","cancel","stop","release","notify"):
            fields=dict(body_sha256="a"*64) if action=="notify" else {}
            row=management_request(2,server_request_row(),action=action,priority="high",**fields)
            with self.subTest(action=action),self.assertRaises(ValueError):
                ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1)

    def test_evaluation_follows_priority_then_arrival_and_keeps_queue_order(self):
        requests=[server_request_row(1,1,priority="low"),server_request_row(2,2),
                  server_request_row(3,3,priority="high"),server_request_row(4,4,priority="medium"),
                  server_request_row(5,5,priority="high")]
        for policy in ("fifo","ready-fifo"):
            with self.subTest(policy=policy):
                server=self.server(requests,policy=policy)
                self.assertEqual(self.evaluated(server),[requests[i]["request_id"] for i in (2,4,1,3,0)])
                self.assertEqual(list(server.waiting),requests)

    def test_requests_without_priority_keep_fifo_order(self):
        requests=[server_request_row(n,n) for n in range(1,5)]
        server=self.server(requests)
        self.assertEqual(self.evaluated(server),[r["request_id"] for r in requests])
        self.assertEqual(list(server.waiting),requests)

    def test_high_exclusion_wait_blocks_conflicting_lower_priority(self):
        requests=[server_request_row(1,2,priority="low"),server_request_row(2,3),
                  server_request_row(3,1,priority="high",exclusive_with=[2])]
        server=self.server(requests,slots=3)
        server.running["active"]=dict(request=server_request_row(9,1))
        started=[]
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"controls"),mock.patch.object(
                server,"eligible",side_effect=lambda request:started.append(request["request_id"]) or False):
            server.dispatch()
        self.assertEqual(started,[requests[1]["request_id"]])
        self.assertEqual(server.waiting_states[requests[0]["request_id"]][0],"EXCLUSIVE")

    def test_update_inherits_priority_and_restart_restores_it(self):
        first=server_request_row(1,priority="high");second=server_request_row(2,2)
        update=management_request(3,first)
        effective=ISSUE.replacement_request(first,update)
        self.assertEqual(effective["priority"],"high")
        self.assertNotIn("priority",ISSUE.updated_control_row(update,first,"updated"))
        rows=[server_comment(first,1),server_comment(second,2),server_comment(update,3),
              server_comment({**update,"state":"updated"},4,state=True)]
        self.assertEqual(ISSUE.ServerIndex(REPO,7).bootstrap(rows),[effective,second])

    def test_prepared_state_does_not_accept_priority(self):
        request=server_request_row(priority="high")
        row=dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="prepared",
                 action="start",body_sha256=request["body_sha256"],priority="high")
        with self.assertRaises(ISSUE.Refused):
            ISSUE.ServerIndex(REPO,7).ingest([server_comment(request,1),server_comment(row,2,state=True)])


class SecretOutputFormats(unittest.TestCase):
    """合成値で、表示と投稿を止める形式と、照合に使う識別子を通すことを保証する。"""

    VALUE = "Zq7" + "m2Kd9" * 6

    def test_environment_and_config_formats_are_hidden_and_not_published(self):
        v = self.VALUE
        cases = {
            "compose": f"    environment:\n      CONTROL_TOKEN: {v}\n      published: \"8000\"\n",
            "env": f"HOME=/root\nOPENAI_API_KEY={v}\n",
            "json": json.dumps({"Env": [f"CONTROL_TOKEN={v}"]}),
            "name-value": json.dumps({"name": "CONTROL_TOKEN", "value": v}),
            "space": f"CONTROL_TOKEN {v}",
            "tab": f"OPENAI_API_KEY\t{v}\n",
            "table": f"| CONTROL_TOKEN | {v} |",
            "app-pass": f"GMAIL_APP_PASS={v}",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                out = io.StringIO()
                with redirect_stdout(out):
                    ISSUE.emit("Finished: Codex command", text, issue=f"{REPO}#1")
                self.assertNotIn(v, out.getvalue())
                with self.assertRaises(ISSUE.ReportError):
                    ISSUE.publication_bytes(text)

    def test_identifiers_names_and_references_stay_visible(self):
        sha = "a1" * 32
        for text in ("必要な項目はCONTROL_TOKENとOPENAI_API_KEYです", "CONTROL_TOKEN=${CONTROL_TOKEN}",
                     f"body_sha256 {sha}", f"CONTROL_TOKEN_SHA256 {sha}", "| OPENAI_API_KEY | 設定済み |",
                     "CONTROL_TOKEN configuration_reference_only", "MAX_TOKEN 123456789012345678901234",
                     json.dumps({"name": "CONTROL_TOKEN", "value": "${CONTROL_TOKEN}"}),
                     json.dumps({"request_id": SID, "body_sha256": sha}),
                     'ISSUE_REPORT: {"schema_version":1,"result":"PASS"}'):
            with self.subTest(text=text):
                self.assertFalse(ISSUE.has_secret(text))


class StartupFetch(unittest.TestCase):
    """起動時の同時取得の欠落・重複の防止、失敗時の拒否、過去の拒否の集計を保証する。"""

    def gh(self, pages, *, failures=None, last=None):
        self.requested=[];self.active=self.peak=0;lock=threading.Lock()
        base=f"https://api.github.com/repos/{REPO}/issues/comments?per_page=100&sort=created&direction=asc&page="
        def call(*args,timeout=40,data=None):
            page=int(parse_qs(urlsplit(args[-1]).query).get("page",["1"])[0])
            with lock:
                self.requested.append(page);self.active+=1;self.peak=max(self.peak,self.active)
            time.sleep(0.01)
            with lock:self.active-=1
            if failures and page in failures:
                return subprocess.CompletedProcess(args,1,failures[page],b"")
            links=[]
            if page<pages:links.append(f'<{base}{page+1}>; rel="next"')
            if page<(last or pages):links.append(f'<{base}{last or pages}>; rel="last"')
            head="HTTP/2 200 OK\r\nDate: Wed, 09 Dec 2026 00:00:00 GMT\r\n"+("Link: "+", ".join(links)+"\r\n" if links else "")
            row=server_comment(server_request_row(page,page),page)
            return subprocess.CompletedProcess(args,0,(head+"\r\n"+json.dumps([row])).encode(),b"")
        return mock.patch.object(ISSUE,"gh",side_effect=call)

    def api(self):
        return ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))

    def pool(self, workers):
        pool=concurrent.futures.ThreadPoolExecutor(workers)
        self.addCleanup(pool.shutdown,cancel_futures=True)
        return pool

    def test_every_page_is_read_once_in_order_with_bounded_concurrency(self):
        for pages,workers,peak in ((11,4,4),(11,None,1),(1,4,1),(2,4,1)):
            with self.subTest(pages=pages,workers=workers),self.gh(pages):
                api=self.api();rows,_=api.comments(pool=self.pool(workers) if workers else None)
                self.assertEqual(api.prefetched,{})
                self.assertEqual([row["id"] for row in rows],list(range(1,pages+1)))
                self.assertEqual(sorted(self.requested),list(range(1,pages+1)))
                self.assertLessEqual(self.peak,peak)

    def test_pages_added_during_the_scan_are_followed(self):
        with self.gh(9,last=6):
            rows,_=self.api().comments(pool=self.pool(4))
        self.assertEqual([row["id"] for row in rows],list(range(1,10)))
        self.assertEqual(sorted(self.requested),list(range(1,10)))

    def test_failure_returns_no_partial_result_and_keeps_backoff(self):
        limited=(b"HTTP/2 403 Forbidden\r\nx-ratelimit-remaining: 0\r\nx-ratelimit-reset: "
                 +str(int(time.time())+600).encode()+b"\r\n\r\n{}")
        for body,workers in ((b"HTTP/2 500 Internal Server Error\r\n\r\n{}",1),(limited,1),(limited,4)):
            api=self.api()
            with self.subTest(body=body[:12],workers=workers),self.gh(12,failures={3:body}):
                pool=self.pool(workers)
                with self.assertRaises(ISSUE.Refused):api.comments(pool=pool)
                pool.shutdown()
                if workers==1:self.assertEqual(self.requested,[1,2,3])
                self.assertGreater(api.retry_at,time.monotonic())
        self.assertGreater(api.retry_at,time.monotonic()+500)

    def test_stop_during_the_scan_sends_no_further_pages(self):
        api=self.api();api.cancelled=lambda:len(self.requested)>=3;pool=self.pool(1)
        with self.gh(40),self.assertRaises(ISSUE.Refused):api.comments(pool=pool)
        pool.shutdown()
        self.assertEqual(self.requested,[1,2,3])

    def test_prefetched_response_is_used_once_and_never_for_a_write(self):
        api=self.api();replies=iter((b"1",b"2",b"3"))
        def call(*args,timeout=40,data=None):
            return subprocess.CompletedProcess(args,0,b"HTTP/2 200 OK\r\n\r\n"+next(replies),b"")
        with mock.patch.object(ISSUE,"gh",side_effect=call) as get:
            pool=self.pool(1);api.prefetch(pool,["/user"]);pool.shutdown()
            self.assertEqual(api.request("/user",body="text")[0],2)
            self.assertEqual([api.request("/user")[0] for _ in range(2)],[1,3])
        self.assertEqual(get.call_count,3)

    def test_history_rejections_are_summarized_and_new_ones_stay_individual(self):
        bad=server_request_row(2,2);update=management_request(3,server_request_row(1,1))
        del bad["mode"];del update["exclusive_with"]
        index=ISSUE.ServerIndex(REPO,7);out=io.StringIO()
        with redirect_stdout(out):
            index.bootstrap([server_comment(server_request_row(1,1),1),server_comment(bad,2),server_comment(update,3)])
        lines=out.getvalue().splitlines()
        self.assertEqual(len(lines),1)
        for part in ("2 invalid","#1x1","#2x1","missing exclusive_with: 1","missing mode: 1"):
            self.assertIn(part,lines[0])
        out=io.StringIO()
        with redirect_stdout(out):
            index.ingest([server_comment(dict(update,request_id=server_request_row(4)["request_id"]),4)])
            index.ingest([dict(server_comment(server_request_row(5,5),5),updated_at="2026-12-09T00:00:11Z"),
                          server_comment(server_request_row(1,1),6),
                          server_comment(dict(server_request_row(7,7),depends_on=[dict(issue=8,request_id=server_request_row(8)["request_id"],
                              instruction_revision="a"*64,results=["PASS"])]),7)])
        for part in ("(comment 4); missing exclusive_with","(comment 5); edited after posting",
                     "(comment 6); duplicate request_id","(comment 7); unknown dependency"):
            self.assertIn(part,out.getvalue())

    def test_recent_history_rejections_name_the_newest_five_comments(self):
        def rows(count,created):
            return [server_comment({k:v for k,v in server_request_row(n,n).items() if k!="mode"},n,created=created) for n in range(1,count+1)]
        now=datetime.fromisoformat("2026-12-10T00:00:10+00:00").timestamp()
        for count,created,expected in ((1,"2026-12-09T00:00:09Z",None),(1,"2026-12-09T00:00:10Z","; last 24h: #1 (comment 1)"),
                (5,"2026-12-09T12:00:00Z","; last 24h: "+", ".join(f"#{n} (comment {n})" for n in range(5,0,-1))),
                (7,"2026-12-09T12:00:00Z","; last 24h: "+", ".join(f"#{n} (comment {n})" for n in range(7,2,-1))+" and 2 more")):
            out=io.StringIO()
            with self.subTest(count=count,created=created),redirect_stdout(out),mock.patch.object(ISSUE.time,"time",return_value=now):
                ISSUE.ServerIndex(REPO,7).bootstrap(rows(count,created))
            line,=out.getvalue().splitlines()
            if expected is None:self.assertNotIn("last 24h",line)
            else:self.assertTrue(line.endswith(expected),line)

    def test_startup_verifies_each_management_state_against_every_record(self):
        original=server_request_row(1,1);update=management_request(2,original)
        rows=[server_comment(original,1),server_comment(update,2)]
        index=ISSUE.ServerIndex(REPO,7);index.bootstrap(rows)
        state=server_comment(ISSUE.updated_control_row(update,original,"updated"),3,state=True)
        self.assertEqual([r["request_id"] for r in ISSUE.ServerIndex(REPO,7).bootstrap(rows+[state])],[update["request_id"]])
        with self.assertRaises(ISSUE.Refused):
            ISSUE.ServerIndex(REPO,7).bootstrap(rows+[state,dict(state,id=4,html_url=state["html_url"].replace("-3","-4"))])


class PendingControls(unittest.TestCase):
    def server(self, requests):
        index=ISSUE.ServerIndex(REPO,7)
        waiting=index.ingest([server_comment(r,n) for n,r in enumerate(requests,1)])
        api=mock.Mock(retry_at=0)
        api.record.return_value=None
        server=ISSUE.IssueServer(SimpleNamespace(poll_interval=30,exclude_issue=[]),ISSUE.Workspace(REPO,"/tmp",False),api,index)
        server.waiting.extend(waiting);server.console=mock.Mock()
        self.addCleanup(server.selector.close)
        return server

    def control(self, server):
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"eligible",return_value=True):
            server.controls()

    def test_control_fields_are_exact_and_defaults_remove_explicit_values(self):
        original=server_request_row(action="resume",session_id=SID,cli="claude",model="old",effort="high",exclusive_with=[2])
        update=management_request(2,original)
        for row in (update,management_request(3,original,action="cancel")):
            self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1),row)
        replacement=ISSUE.replacement_request(original,update)
        self.assertEqual(replacement["action"],"resume");self.assertEqual(replacement["session_id"],SID)
        self.assertEqual(replacement["cli"],"claude");self.assertNotIn("model",replacement);self.assertNotIn("effort",replacement)
        self.assertEqual(replacement["exclusive_with"],[]);self.assertNotIn("target_request_id",replacement)
        bad=[{**update,"model":None},{**update,"effort":None},{**update,"exclusive_with":None},
             {**update,"cli":"codex"},{**update,"session_id":SID},{**update,"mode":"implement"},
             {**update,"issue":"other/repo#1"},{**update,"target_request_id":update["request_id"]},
             {k:v for k,v in update.items() if k!="exclusive_with"},
             {**management_request(3,original,action="cancel"),"body_sha256":"a"*64}]
        for row in bad:
            with self.subTest(row=row),self.assertRaises((ValueError,TypeError)):
                ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1)

    def test_same_poll_chained_update_cancel_preserves_fifo_and_retires_ids(self):
        first=server_request_row();second=server_request_row(2,2)
        update=management_request(3,first,model="fixture",effort="low",exclusive_with=[18])
        newer=management_request(4,{**first,"request_id":update["request_id"]})
        cancel=management_request(5,{**first,"request_id":newer["request_id"]},action="cancel")
        server=self.server([first,second,update,newer,cancel]);self.control(server)
        self.assertEqual(list(server.waiting),[second]);self.assertEqual(server.api.record.call_count,3)
        self.assertTrue({first["request_id"],update["request_id"],newer["request_id"],cancel["request_id"]}<=server.index.ended)
        self.assertEqual([c.args[1] for c in server.console.event.call_args_list],["Updated","Updated","Cancelled"])
        for rid in (first["request_id"],update["request_id"],newer["request_id"],cancel["request_id"]):
            row=dict(schema_version=1,request_id=rid,issue=first["issue"],state="prepared",action="start",body_sha256=first["body_sha256"])
            with self.assertRaises(ValueError):server.index.state(row)

    def test_update_keeps_slot_and_immutable_values(self):
        first=server_request_row(action="resume",session_id=SID,cli="claude",model="old",effort="high")
        second=server_request_row(2,2);update=management_request(3,first,body_sha256="b"*64,model="new",effort="low")
        server=self.server([first,second,update]);self.control(server)
        changed=server.waiting[0]
        self.assertEqual(changed,ISSUE.replacement_request(first,update));self.assertEqual(server.waiting[1],second)
        self.assertEqual(changed["session_id"],SID);self.assertEqual(changed["mode"],first["mode"])
        server.index.state(dict(schema_version=1,request_id=changed["request_id"],issue=changed["issue"],state="prepared",action="resume",body_sha256=changed["body_sha256"],exclusive_with=[]))

    def test_nonpending_old_cancelled_wrong_issue_and_future_targets_are_rejected(self):
        first=server_request_row();cancel=management_request(2,first,action="cancel")
        late=management_request(3,first);wrong=management_request(5,server_request_row(4,4),issue=f"{REPO}#1")
        future=management_request(6,server_request_row(7,7))
        server=self.server([first,cancel,late,server_request_row(4,4),wrong,future,server_request_row(7,7)])
        self.control(server)
        self.assertEqual([r["request_id"] for r in server.waiting],[server_request_row(4)["request_id"],server_request_row(7)["request_id"]])
        rows=[c.args[0] for c in server.api.record.call_args_list]
        self.assertEqual([r["state"] for r in rows],["cancelled","rejected","rejected","rejected"])
        self.assertEqual([r.get("reason") for r in rows[1:]],["target_not_pending","target_issue_mismatch","target_not_pending"])

    def test_prepared_finished_and_running_targets_never_change(self):
        for ended in (False,True):
            first=server_request_row();update=management_request(2,first)
            server=self.server([first,update])
            prepared=dict(schema_version=1,request_id=first["request_id"],issue=first["issue"],state="prepared",action="start",body_sha256=first["body_sha256"])
            server.index.state(prepared)
            if ended:server.index.state(dict(schema_version=1,request_id=first["request_id"],issue=first["issue"],state="finished",runner_exit=0))
            self.control(server)
            self.assertEqual(server.api.record.call_args.args[0]["reason"],"target_not_pending")
            self.assertEqual(server.waiting[0],first)
        server=self.server([update]);server.running[first["request_id"]]=dict(request=first)
        self.control(server);self.assertEqual(server.api.record.call_args.args[0]["reason"],"target_not_pending")

    def test_unknown_write_holds_all_control_targets_without_reposting(self):
        first=server_request_row();second=server_request_row(2,2)
        update=management_request(3,first);cancel=management_request(4,second,action="cancel")
        server=self.server([first,second,update,cancel]);server.api.record.side_effect=ISSUE.Refused("lost receipt")
        self.control(server)
        self.assertEqual(list(server.waiting),[first,second,cancel]);self.assertIsNotNone(server.pending_control)
        server.pending_control["check_at"]=0;server.api.comments.return_value=([],0)
        self.control(server);self.assertEqual(server.api.record.call_count,1)
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"eligible",return_value=True),mock.patch.object(ISSUE.subprocess,"Popen") as start:
            server.options.max_running=2;server.dispatch();start.assert_not_called()
        self.assertEqual(list(server.waiting),[first,second,cancel])
        row=server.pending_control["row"];record=server_comment(row,99,state=True)
        for bad in ({**record,"body":record["body"]+" "}, {**record,"user":dict(id=8)},
                    {**record,"updated_at":"2026-12-09T00:00:11Z"},
                    {**record,"body":record["body"].replace('"updated"','"cancelled"')}):
            with redirect_stdout(io.StringIO()):server.reconcile_control([bad])
            self.assertIsNotNone(server.pending_control)
        with redirect_stdout(io.StringIO()):server.reconcile_control([record,{**record,"id":100}])
        self.assertIsNotNone(server.pending_control)
        server.api.record.side_effect=None
        with redirect_stdout(io.StringIO()):server.reconcile_control([record,record])
        self.assertIsNone(server.pending_control);self.assertEqual(server.waiting[0]["request_id"],update["request_id"])
        self.control(server);self.assertEqual(len(server.waiting),1);self.assertEqual(server.api.record.call_count,2)

    def test_control_readback_observation_is_idempotent_and_conflicts_fail_closed(self):
        first=server_request_row();update=management_request(2,first)
        server=self.server([first,update]);server.api.record.side_effect=ISSUE.Refused("readback mismatch")
        self.control(server);row=server.pending_control["row"];comment=server_comment(row,50,state=True)
        with redirect_stdout(io.StringIO()):server.reconcile_control([comment])
        self.assertEqual(server.index.ingest([comment]),[])
        self.assertEqual(server.waiting[0]["request_id"],update["request_id"])
        with self.assertRaises(ValueError):server.index.state({**row,"body_sha256":"b"*64})
        with redirect_stdout(io.StringIO()):server.reconcile_control([comment])
        self.assertEqual(server.console.event.call_count,2)

    def test_bootstrap_consumes_replaced_cancelled_ids_without_replaying_them(self):
        first=server_request_row();update=management_request(2,first);cancel=management_request(3,{**first,"request_id":update["request_id"]},action="cancel")
        rows=[server_comment(first,1),server_comment(update,2),server_comment({**update,"state":"updated"},3,state=True),
              server_comment(cancel,4),server_comment({**cancel,"state":"cancelled"},5,state=True)]
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[])
        self.assertTrue({first["request_id"],update["request_id"],cancel["request_id"]}<=index.ended)
        with redirect_stdout(io.StringIO()):self.assertEqual(index.ingest([server_comment(first,10)]),[])
        self.assertIsNone(index.blocked(server_request_row(4)))

    def test_index_scan_failure_does_not_consume_preceding_request(self):
        first=server_request_row();index=ISSUE.ServerIndex(REPO,7)
        invalid=server_comment(dict(schema_version=1,request_id=SID,issue=f"{REPO}#1",state="unknown"),2,state=True)
        with self.assertRaises(ISSUE.Refused):index.ingest([server_comment(first,1),invalid])
        self.assertEqual(index.seen,set());self.assertEqual(index.requests,set())
        self.assertEqual(index.ingest([server_comment(first,1)]),[first])

    def test_stop_during_confirmed_control_never_restores_waiting(self):
        first=server_request_row();update=management_request(2,first);server=self.server([first,update])
        server.api.record.side_effect=lambda row:server.stop()
        self.control(server)
        self.assertEqual(list(server.waiting),[]);self.assertIn(first["request_id"],server.index.ended)
        self.assertIsNone(server.pending_control)

    def test_target_issue_paging_checks_rows_and_numeric_links(self):
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False));head=dict(date="Wed, 09 Dec 2026 00:00:00 GMT")
        row=server_comment(server_request_row())
        with mock.patch.object(api,"request",side_effect=[([row],{**head,"link":'<https://api.github.com/repositories/42/issues/1/comments?page=2>; rel="next"'}),
                                                       (dict(id=42,full_name=REPO),{}),([],head)]) as get:
            self.assertEqual(api.comments(number=1)[0],[row]);self.assertIn("/issues/1/comments?",get.call_args.args[0])
        for page,headers in (([server_comment(server_request_row(number=2))],head),
                             ([row],{**head,"link":'<https://api.github.com/repositories/42/issues/2/comments?page=2>; rel="next"'})):
            with mock.patch.object(api,"request",return_value=(page,headers)),self.assertRaises(ISSUE.Refused):api.comments(number=1)

    def test_notify_fixed_events_are_separate_receipt_levels_and_validated(self):
        server=self.server([])
        worker=dict(request=server_request_row(number=108),event_buffer=b"",started=True,end=None,event_invalid=False)
        for n,event in enumerate(("notify_received","notify_ack","notify_duplicate","notify_rejected","notify_stale","notify_unknown"),1):
            row=dict(event=event,time="12:01",at=n);raw=json.dumps(row).encode()+b"\n"
            server.display_events(worker,raw[:5]);server.display_events(worker,raw[5:])
        self.assertEqual([c.args[1] for c in server.console.event.call_args_list],
                         ["Notify ACCEPTED","Notify ACK","Notify DUPLICATE","Notify REJECTED","Notify STALE","Notify UNKNOWN"])
        self.assertTrue(all(c.args[0]==108 for c in server.console.event.call_args_list))
        self.assertFalse(worker["event_invalid"])
        server.display_events(worker,b'{"event":"notify_private","at":1,"time":"12:01"}\n')
        self.assertTrue(worker["event_invalid"]);self.assertEqual(server.console.event.call_count,6)


class ServerBacklog(unittest.TestCase):
    def test_bootstrap_restores_unprepared_start_and_resume_before_boundary(self):
        index=ISSUE.ServerIndex(REPO,7)
        requests=[server_request_row(1,185),server_request_row(2,62,action="resume",session_id=SID)]
        rows=[server_comment(r,i,created="2026-12-08T00:00:00Z") for i,r in enumerate(requests,1)]
        self.assertEqual(index.bootstrap(rows),requests)
        self.assertEqual(index.ingest(rows),[])

    def test_bootstrap_restores_effective_update_at_original_fifo_position(self):
        first=server_request_row(1);second=server_request_row(2,2)
        update=management_request(3,first,model="fixture-model",exclusive_with=[])
        effective=ISSUE.replacement_request(first,update)
        follow=management_request(4,effective,effort="low")
        rows=[server_comment(first,1),server_comment(second,2),server_comment(update,3),
              server_comment({**update,"state":"updated"},4,state=True),server_comment(follow,5)]
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[effective,second,follow])
        rows.append(server_comment({**follow,"state":"updated"},6,state=True))
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[ISSUE.replacement_request(effective,follow),second])

    def test_bootstrap_keeps_unknown_and_terminal_requests_out_of_queue(self):
        requests=[server_request_row(n,n) for n in range(1,4)]
        rows=[server_comment(r,n) for n,r in enumerate(requests,1)]
        for n,r in enumerate(requests[:2],4):
            rows.append(server_comment(dict(schema_version=1,request_id=r["request_id"],issue=r["issue"],state="prepared",
                action="start",body_sha256=r["body_sha256"]),n,state=True))
        rows.append(server_comment(dict(schema_version=1,request_id=requests[0]["request_id"],issue=requests[0]["issue"],
            state="finished",runner_exit=0),6,state=True))
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[requests[2]])
        self.assertTrue(index.blocked(server_request_row(5,2)))

    def test_bootstrap_replays_pending_controls_before_launch_and_rejects_unverified_state(self):
        first=server_request_row();cancel=management_request(2,first,action="cancel")
        rows=[server_comment(first,1),server_comment(cancel,2)]
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[first,cancel])
        rows.append(server_comment({**cancel,"state":"cancelled"},3,state=True))
        self.assertEqual(ISSUE.ServerIndex(REPO,7).bootstrap(rows),[])
        rows.append(server_comment({**cancel,"state":"cancelled"},4,state=True))
        index=ISSUE.ServerIndex(REPO,7)
        with self.assertRaises(ISSUE.Refused):index.bootstrap(rows)
        self.assertEqual(index.requests,set())

    def test_bootstrap_never_resends_received_notification_or_adopts_its_old_run(self):
        target=server_request_row()
        notice=server_request_row(2,action="notify",target_request_id=target["request_id"])
        del notice["cli"];del notice["mode"]
        prepared={**target,"state":"prepared"}
        for key in ("cli","mode"):prepared.pop(key)
        notify_prepared={**notice,"state":"prepared"}
        finished=dict(schema_version=1,request_id=notice["request_id"],issue=notice["issue"],state="finished",notification="received")
        rows=[server_comment(target,1),server_comment(prepared,2,state=True),server_comment(notice,3),
              server_comment(notify_prepared,4,state=True),server_comment(finished,5,state=True)]
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap(rows),[])
        self.assertTrue(index.blocked(server_request_row(3)))

    def test_bootstrap_failure_is_atomic_and_edited_or_foreign_requests_are_not_restored(self):
        request=server_request_row()
        rows=[server_comment(request,1),server_comment(server_request_row(2),2,author=8),
              {**server_comment(server_request_row(3),3),"updated_at":"2026-12-09T00:00:11Z"}]
        index=ISSUE.ServerIndex(REPO,7)
        with redirect_stdout(io.StringIO()):self.assertEqual(index.bootstrap(rows),[request])
        index=ISSUE.ServerIndex(REPO,7)
        rows.append(server_comment(dict(schema_version=1,request_id=SID,issue=f"{REPO}#1",state="invalid"),4,state=True))
        with redirect_stdout(io.StringIO()),self.assertRaises(ISSUE.Refused):index.bootstrap(rows)
        self.assertEqual(index.seen,set())


class ServerIdle(unittest.TestCase):
    server = PendingControls.server

    def idle_server(self, timeout=1800, interval=60):
        server=self.server([])
        server.options.idle_timeout=timeout;server.options.poll_interval=interval
        server.idle_poll_interval=interval
        return server

    def test_explicit_backoff_without_timeout_and_reset(self):
        server=self.idle_server(timeout=0);server.options.idle_backoff_after=3600
        with mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
            server.refresh_status();clock.return_value=3699
            self.assertEqual(server.poll_delay(),60)
            clock.return_value=3700
            self.assertEqual([server.poll_delay() for _ in range(4)],[120,240,300,300])
            self.assertFalse(server.idle_expired())
            server.waiting.append(server_request_row());server.refresh_status()
            self.assertEqual(server.poll_delay(),60)
            server.waiting.clear();server.refresh_status()
            self.assertEqual(server.poll_delay(),60)
            server.options.idle_backoff_after=0
            self.assertEqual(server.poll_delay(),120)

    def test_idle_time_uses_monotonic_clock_and_does_not_reset_on_refresh(self):
        server=self.idle_server(timeout=10)
        with mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
            server.refresh_status();self.assertEqual(server.idle_since,100)
            clock.return_value=109
            with mock.patch.object(ISSUE.time,"time",return_value=-100000):server.refresh_status()
            self.assertEqual(server.idle_since,100);self.assertFalse(server.idle_expired())
            clock.return_value=110;self.assertTrue(server.idle_expired())
        server=self.idle_server(timeout=0)
        server.refresh_status();self.assertIsNone(server.idle_since)
        self.assertFalse(server.idle_expired());self.assertEqual(server.poll_delay(),60)

    def test_idle_polling_keeps_first_half_then_doubles_and_resets_after_activity(self):
        for base,expected in ((60,[120,240,300,300]),(30,[60,120,240,300]),(600,[600,600,600,600])):
            with self.subTest(base=base),mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
                server=self.idle_server(interval=base)
                server.refresh_status()
                self.assertEqual(server.poll_delay(),base)
                clock.return_value=999.9
                self.assertEqual(server.poll_delay(),base)
                clock.return_value=1000
                self.assertEqual([server.poll_delay() for _ in range(4)],expected)
                server.waiting.append(server_request_row());server.refresh_status()
                self.assertEqual(server.poll_delay(),base)
                server.waiting.clear();server.refresh_status()
                self.assertEqual(server.idle_poll_interval,base)
                self.assertEqual(server.poll_delay(),base)

    def test_idle_polling_matches_adopted_one_and_two_hour_schedules(self):
        for timeout,tail,count in (
            (3600,[30,32,36,41,46,51,56,60],38),
            (7200,[60,62,66,71,76,81,86,91,96,101,106,111,116,120],74),
        ):
            with self.subTest(timeout=timeout),mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
                server=self.idle_server(timeout=timeout)
                server.refresh_status();elapsed=0;delay=60;scans=[0]
                while elapsed<timeout:
                    elapsed=min(elapsed+delay,timeout);clock.return_value=100+elapsed
                    scans.append(elapsed)
                    if elapsed<timeout:
                        self.assertFalse(server.idle_expired());delay=server.poll_delay()
                self.assertEqual([t for t in scans if t<timeout//2],list(range(0,timeout//2,60)))
                self.assertEqual([t//60 for t in scans if t>=timeout//2],tail)
                self.assertEqual(len(scans),count)
                self.assertTrue(server.idle_expired())

    def test_busy_and_unknown_reset_idle_even_without_a_tty(self):
        server=self.idle_server(timeout=10);server.console=None
        with mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
            for field,value in (("waiting",ISSUE.deque([server_request_row()])),("running",{SID:dict()}),
                                ("pending_control",dict(row={})),("notifications",{SID:dict()}),
                                ("pending_ends",{SID:dict()}),("dispatching",True),("stopping",True)):
                server.refresh_status();self.assertIsNotNone(server.idle_since)
                previous=getattr(server,field);setattr(server,field,value)
                clock.return_value+=20;server.refresh_status()
                self.assertIsNone(server.idle_since,field);self.assertFalse(server.idle_expired())
                setattr(server,field,previous)
            request=server_request_row()
            server.index.state(dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="prepared",
                                    action="start",body_sha256=request["body_sha256"]))
            server.refresh_status();self.assertIsNone(server.idle_since)
            server.index.state(dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="resolved"))
            server.refresh_status();self.assertEqual(server.idle_since,clock.return_value)

    def test_github_backoff_discards_elapsed_idle_and_restarts_at_base_interval(self):
        server=self.idle_server(timeout=10)
        with mock.patch.object(ISSUE.time,"monotonic",return_value=100) as clock:
            server.refresh_status();self.assertEqual(server.poll_delay(),60)
            clock.return_value=105;self.assertEqual(server.poll_delay(),120)
            server.api.retry_at=200;clock.return_value=110;server.refresh_status()
            self.assertIsNone(server.idle_since);self.assertEqual(server.idle_poll_interval,60)
            clock.return_value=201;server.refresh_status()
            self.assertEqual(server.idle_since,201);self.assertFalse(server.idle_expired())
            clock.return_value=211;self.assertTrue(server.idle_expired())

    def test_idle_stop_reason_uses_existing_shutdown_and_is_displayed_once(self):
        server=self.idle_server();reason="Stopping: idle timeout reached (1800s)"
        server.stop(reason=reason)
        with redirect_stdout(io.StringIO()) as output:
            server.show_stop();server.show_stop()
        self.assertTrue(server.stopping);self.assertEqual(server.stop_requests,1)
        self.assertEqual(output.getvalue().count(reason),1)


class ExecutionEndRecords(unittest.TestCase):
    def server(self, count=1):
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
        index=ISSUE.ServerIndex(REPO,7)
        server=ISSUE.IssueServer(SimpleNamespace(poll_interval=30),api.target,api,index)
        self.addCleanup(server.selector.close)
        for number in range(1,count+1):
            request=server_request_row(number,number)
            index.state(dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="prepared",
                             action="start",body_sha256=request["body_sha256"]))
            proc=mock.Mock();proc.poll.return_value=0;proc.stdout.closed=True
            server.running[request["request_id"]]=dict(request=request,proc=proc,channel=SimpleNamespace(closed=True),
                                                       end=None,event_invalid=False)
        return server

    def collect(self, server):
        with redirect_stdout(io.StringIO()) as output,mock.patch.object(server,"pump_output"):
            server.collect(0)
        return output.getvalue()

    def test_backoff_preserves_unsent_second_end_and_never_reposts_first_unknown(self):
        server=self.server(2);calls=[]
        def record(row,*,progress):
            calls.append(row);progress["phase"]="post"
            if len(calls)==1:
                server.api.retry_at=time.monotonic()+60
                raise ISSUE.Refused("GitHub HTTP 500")
        with mock.patch.object(server.api,"record",side_effect=record),mock.patch.object(server.api,"comments",return_value=([],0)):
            text=self.collect(server)
            self.assertEqual(len(calls),1)
            first,second=list(server.pending_ends)
            self.assertTrue(server.pending_ends[first]["attempted"])
            self.assertFalse(server.pending_ends[second]["attempted"])
            self.assertIn("not sent",text)
            self.assertIn("phase=post",text)
            self.assertIn("runner_exit=0",text)
            server.api.retry_at=0;server.pending_ends[first]["check_at"]=0
            self.collect(server)
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[1]["request_id"],second)
            self.assertIn(second,server.index.ended)
            self.assertNotIn(first,server.index.ended)
            server.pending_ends[first]["check_at"]=0
            self.collect(server)
            self.assertEqual(len(calls),2)
            self.assertEqual(set(server.pending_ends),{first})

    def test_unknown_post_and_failed_readback_reconcile_exact_state_once(self):
        for phase in ("post","readback"):
            with self.subTest(phase=phase):
                server=self.server();rid=next(iter(server.running));saved=[]
                def record(row,*,progress):
                    saved.append(row);progress["phase"]=phase
                    raise ISSUE.Refused("response lost")
                with mock.patch.object(server.api,"record",side_effect=record) as post:
                    self.assertIn("phase="+phase,self.collect(server))
                    rows=[server_comment(saved[0],state=True)]
                    with mock.patch.object(server.api,"comments",return_value=(rows,0)) as get:
                        server.pending_ends[rid]["check_at"]=0
                        self.collect(server);self.collect(server)
                    self.assertEqual(get.call_count,1)
                    self.assertEqual(post.call_count,1)
                self.assertEqual(server.pending_ends,{})
                self.assertIn(rid,server.index.ended)
                self.assertFalse(server.running)

    def test_conflicting_unverified_and_duplicate_end_never_release_unknown(self):
        server=self.server()
        with mock.patch.object(server.api,"record",side_effect=ISSUE.Refused("lost")):self.collect(server)
        rid=next(iter(server.pending_ends));row=server.pending_ends[rid]["row"]
        good=server_comment(row,state=True)
        for rows in (
            [server_comment({**row,"runner_exit":3},state=True)],
            [{**good,"updated_at":"2026-12-09T00:00:11Z"}],
            [good,server_comment(row,2,state=True)],
            [server_comment({**row,"issue":f"{REPO}#2"},state=True)],
        ):
            with self.subTest(rows=rows):
                with self.assertRaises(ISSUE.Refused):server.validate_end_records(rows)
                server.pending_ends[rid]["check_at"]=0
                with mock.patch.object(server.api,"comments",return_value=(rows,0)):self.collect(server)
                self.assertNotIn(rid,server.index.ended)
                self.assertIn(rid,server.pending_ends)
        for rows in ([server_comment(row,state=True,author=8)],
                     [server_comment({**row,"request_id":OTHER},state=True)]):
            server.validate_end_records(rows)
            server.pending_ends[rid]["check_at"]=0
            with mock.patch.object(server.api,"comments",return_value=(rows,0)):self.collect(server)
            self.assertNotIn(rid,server.index.ended)
        server.validate_end_records([good]);server.index.state(row);self.collect(server)
        self.assertFalse(server.pending_ends)

    def test_stopping_can_flush_unsent_end_without_restarting_worker(self):
        server=self.server();server.api.retry_at=time.monotonic()+60
        self.collect(server);rid=next(iter(server.pending_ends))
        server.stop(signal.SIGINT,None)
        self.assertFalse(server.pending_ends[rid]["attempted"])
        server.api.retry_at=0
        with mock.patch.object(server.api,"record") as post,mock.patch.object(ISSUE.subprocess,"Popen") as launch:
            self.collect(server)
            post.assert_called_once();launch.assert_not_called()
        self.assertIn(rid,server.index.ended)
        self.assertFalse(server.pending_ends)

    def test_api_diagnostic_distinguishes_post_from_readback(self):
        server=self.server();request=next(iter(server.running.values()))["request"]
        row=dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="finished",runner_exit=0)
        progress={}
        with mock.patch.object(server.api,"request",side_effect=ISSUE.Refused("lost")):
            with self.assertRaises(ISSUE.Refused):server.api.record(row,progress=progress)
        self.assertEqual(progress["phase"],"post")
        receipt=server_comment(row,123,state=True)
        with mock.patch.object(server.api,"request",side_effect=[(receipt,{}),ISSUE.Refused("readback lost")]):
            with self.assertRaises(ISSUE.Refused):server.api.record(row,progress=progress)
        self.assertEqual(progress["phase"],"readback")


class UsageState(unittest.TestCase):
    """使用量原値の受渡し・読戻しと、終端判定の独立性を検証する。"""
    server = ExecutionEndRecords.server
    collect = ExecutionEndRecords.collect

    def usage(self, cli="codex"):
        item = dict(launch_started=True)
        fixture = TokenUsage()
        ISSUE.collect_token_usage(item, cli, fixture.codex() if cli == "codex" else fixture.claude())
        return ISSUE.usage_record(item, cli)

    def test_common_envelope_preserves_both_native_formats(self):
        for cli in ("codex", "claude"):
            row = self.usage(cli)
            self.assertTrue(ISSUE.valid_usage(row))
            self.assertEqual(set(row), {"cli", "records"})
            self.assertEqual(row["cli"], cli)
            self.assertEqual(set(row["records"][0]), {"event", "data"})
            if cli == "codex":
                self.assertEqual(row["records"][0]["data"]["usage"]["input_tokens"], 100)
            else:
                self.assertEqual(row["records"][0]["data"]["modelUsage"]["fixture-model"]["costUSD"], 0.125)
        self.assertEqual(ISSUE.usage_record({}, "codex"), dict(cli="codex", records=[]))

    def test_optional_context_and_baseline_round_trip_through_child_event_and_state(self):
        server = self.server(); rid, worker = next(iter(server.running.items()))
        fixture = SubagentUsage()
        item = dict(token_metadata=dict(requested_model="requested", requested_effort="high"))
        ISSUE.collect_token_usage(item, "codex", fixture.usage(SID, "new-turn", 160), metadata=dict(
            model="configured", configured_model="configured", configured_effort=None,
            baseline_data=fixture.usage(SID, "prior-turn", 100)["params"]))
        usage = ISSUE.usage_record(item, "codex")
        worker.update(event_buffer=b"", started=True)
        event = dict(event="ended", at=1, time="2026-12-15 12:00", work="PARTIAL", cli="PASS",
                     posting="SUCCESS", launched=True, valid=True, exit=0, usage=usage)
        server.display_events(worker, json.dumps(event).encode() + b"\n")
        self.assertFalse(worker["event_invalid"])
        self.assertEqual(worker["end"]["usage"], usage)
        saved = []
        with mock.patch.object(server.api, "record", side_effect=lambda row, **kw: saved.append(row)):
            self.collect(server)
        self.assertEqual(saved[0]["schema_version"], 1)
        self.assertEqual(saved[0]["usage"], usage)
        self.assertIn(rid, server.index.ended)

    def test_baseline_on_another_thread_same_turn_or_wrong_route_is_invalid(self):
        fixture = SubagentUsage()
        for thread, turn in ((OTHER, "prior-turn"), (SID, "own-turn")):
            item = {}
            ISSUE.collect_token_usage(item, "codex", fixture.usage(),
                                      metadata=dict(baseline_data=fixture.usage(thread, turn)["params"]))
            self.assertEqual(ISSUE.usage_record(item, "codex"), ISSUE.unavailable_usage("codex"))
        native = self.usage()
        native["records"][0]["baseline_data"] = fixture.usage(SID, "prior-turn")["params"]
        self.assertFalse(ISSUE.valid_usage(native))

    def test_finished_history_is_terminal_even_without_recognized_usage(self):
        for usage in (None, self.usage(), {"scope": "run", "models": []}, {"unsupported": True}):
            server = self.server(); rid = next(iter(server.running))
            request = server.running[rid]["request"]
            row = dict(schema_version=1, request_id=rid, issue=request["issue"], state="finished", runner_exit=0)
            if usage is not None: row["usage"] = usage
            server.index.state(row)
            self.assertIn(rid, server.index.ended)
            with self.assertRaises(ValueError): server.index.state({**server.index.prepared[rid], "usage": self.usage()})

    def test_invalid_or_unsafe_metadata_is_rejected_before_posting(self):
        for value in (SECRET_VALUES[0], "value\x1b", float("nan")):
            row = self.usage(); row["records"][0]["data"]["usage"]["input_tokens"] = value
            self.assertFalse(ISSUE.valid_usage(row))
            api = ISSUE.ServerAPI(ISSUE.Workspace(REPO, "/tmp", False))
            with mock.patch.object(api, "request") as request, self.assertRaises(ISSUE.Refused):
                api.record(dict(issue=REPO+"#1", usage=row))
            request.assert_not_called()
        row = self.usage(); row["records"] *= 2
        self.assertFalse(ISSUE.valid_usage(row))
        self.assertFalse(ISSUE.valid_usage({**self.usage(), "scope": "run"}))

    def test_raw_counter_types_are_not_validated_as_computed_totals(self):
        row = self.usage()
        row["records"][0]["data"]["usage"].update(input_tokens=-1, output_tokens=True, future_tokens=2**80, extra=None)
        self.assertTrue(ISSUE.valid_usage(row))

    def test_invalid_or_foreign_child_usage_does_not_invalidate_confirmed_end(self):
        for value in ({"private": SECRET_VALUES[0]}, self.usage("claude")):
            server = self.server(); rid, worker = next(iter(server.running.items()))
            worker.update(event_buffer=b"", started=True)
            row = dict(event="ended", at=1, time="2026-12-15 12:00", work="PASS", cli="PASS",
                       posting="SUCCESS", launched=True, valid=True, exit=0, usage=value)
            server.display_events(worker, json.dumps(row).encode() + b"\n")
            self.assertFalse(worker["event_invalid"])
            self.assertEqual(worker["end"]["usage"], ISSUE.unavailable_usage("codex"))
            saved = []
            with mock.patch.object(server.api, "record", side_effect=lambda record, **kw: saved.append(record)):
                self.collect(server)
            self.assertEqual(saved[0]["runner_exit"], 0)
            self.assertEqual(saved[0]["usage"], ISSUE.unavailable_usage("codex"))
            self.assertIn(rid, server.index.ended)

    def test_unknown_post_is_reconciled_without_reposting_or_changing_raw_values(self):
        server = self.server(); rid, worker = next(iter(server.running.items()))
        worker["end"] = dict(exit=0, usage=self.usage())
        saved = []
        def lost(row, *, progress):
            saved.append(row); progress["phase"] = "post"
            raise ISSUE.Refused("response lost")
        with mock.patch.object(server.api, "record", side_effect=lost) as post:
            self.collect(server); expected = saved[0]
            wrong = json.loads(json.dumps(expected)); wrong["usage"]["records"][0]["data"]["usage"]["output_tokens"] += 1
            with mock.patch.object(server.api, "comments", return_value=([server_comment(wrong, state=True)], 0)):
                server.pending_ends[rid]["check_at"] = 0; self.collect(server)
            self.assertIn(rid, server.pending_ends)
            with mock.patch.object(server.api, "comments", return_value=([server_comment(expected, state=True)], 0)):
                server.pending_ends[rid]["check_at"] = 0; self.collect(server)
            self.assertEqual(post.call_count, 1)
        self.assertNotIn(rid, server.pending_ends)
        self.assertEqual(expected["usage"], worker["end"]["usage"])

    def test_documented_examples_match_native_records(self):
        text = SCRIPT.with_name("README.md").read_text().split("### 9.6 ", 1)[1].split("\n### 9.7 ", 1)[0]
        examples = re.findall(r"```json\n(.*?)\n```", text, re.S)
        self.assertGreaterEqual(len(examples), 3)
        for raw in examples: self.assertTrue(ISSUE.valid_usage(json.loads(raw)), raw)
        state = json.loads(re.search(r"ISSUE_RUNNER_STATE: (\{[^\n]+\})", text)[1])
        self.assertEqual(state["schema_version"], 1)
        self.assertTrue(ISSUE.valid_usage(state["usage"]))
        for key in ("cli", "records", "event", "data", "model", "parent_thread_id", "tokenUsage", "modelUsage", "total_cost_usd",
                    "requested_model", "requested_effort", "configured_model", "configured_effort", "baseline_data",
                    "claude_code_version", "input_format", "subtype", "duration_ms", "duration_api_ms", "num_turns"):
            self.assertIn("`"+key+"`", text)

    def test_partial_pipe_writes_preserve_exact_raw_json(self):
        read, write = os.pipe(); self.addCleanup(os.close, read)
        item = dict(work_result="PASS", posting="SUCCESS", execution_result="PASS", launch_started=True)
        ISSUE.collect_token_usage(item, "codex", TokenUsage().codex())
        real_write = os.write
        with mock.patch.object(ISSUE.os, "write", side_effect=lambda fd, data: real_write(fd, data[:17])):
            ISSUE.server_display_event(SimpleNamespace(server_event_fd=write, cli="codex"), "ended", item, 0)
        row = json.loads(os.read(read, 4096))
        self.assertEqual(row["usage"], ISSUE.usage_record(item, "codex")); self.assertEqual(row["exit"], 0)

    def test_oversized_metadata_does_not_truncate_native_values_or_lose_exit(self):
        read, write = os.pipe(); self.addCleanup(os.close, read)
        event = TokenUsage().codex(extension="x" * 70000)
        item = dict(work_result="PASS", posting="SUCCESS", execution_result="PASS", launch_started=True)
        ISSUE.collect_token_usage(item, "codex", event)
        self.assertEqual(item["token_usage"]["records"][0]["data"]["usage"], event["usage"])
        ISSUE.server_display_event(SimpleNamespace(server_event_fd=write, cli="codex"), "ended", item, 0)
        row = json.loads(os.read(read, 4096))
        self.assertEqual(row["usage"], ISSUE.unavailable_usage("codex")); self.assertEqual(row["exit"], 0)


class NotificationReceipts(unittest.TestCase):
    server = PendingControls.server
    control = PendingControls.control
    def receipt_server(self):
        initial=server_request_row(1,108)
        notice=server_request_row(2,108,action="notify",target_request_id=initial["request_id"])
        del notice["cli"];del notice["mode"]
        server=self.server([initial,notice]);server.waiting.clear()
        prepared=dict(schema_version=1,request_id=notice["request_id"],issue=notice["issue"],state="prepared",
                      action="notify",target_request_id=initial["request_id"],body_sha256=notice["body_sha256"])
        server.index.state(prepared)
        server.notifications[notice["request_id"]]=dict(request=notice,observed=set(),final=None,
            row=dict(schema_version=1,request_id=notice["request_id"],issue=notice["issue"],state="finished",notification="received"))
        worker=dict(request=initial,event_buffer=b"",started=True,end=None,event_invalid=False)
        return server,notice,worker

    def receipt(self, notice, event="ack", **fields):
        return dict(event="notify_"+event,at=1,time="12:00",request_id=notice["request_id"],target_request_id=notice["target_request_id"],
                    body_sha256=notice["body_sha256"],message_id=SID,**fields)

    def record(self, server):
        with redirect_stdout(io.StringIO()):server.notification_records()

    def test_ack_is_native_evidence_and_one_final_state(self):
        server,notice,worker=self.receipt_server()
        self.record(server)
        self.assertEqual(server.index.notification_states[notice["request_id"]]["notification"],"received")
        self.assertEqual(server.index.receipts,{})
        row=self.receipt(notice)
        raw=json.dumps(row).encode()+b"\n"
        server.display_events(worker,raw);server.display_events(worker,raw)
        self.record(server);self.record(server)
        self.assertEqual(server.api.record.call_count,2)
        self.assertEqual(server.index.receipts[notice["request_id"]]["notification"],"ack")
        self.assertEqual(server.index.receipts[notice["request_id"]]["message_id"],SID)
        self.assertEqual(server.notifications,{})
        self.assertEqual([c.args[1] for c in server.console.event.call_args_list],["Notify ACK"])
        # 終端後の同一受領再配送は追加STATEにしない。
        server.display_events(worker,raw);self.record(server);self.assertEqual(server.api.record.call_count,2)

    def test_wrong_execution_request_sha_and_message_never_acknowledge(self):
        for edit in (dict(request_id=OTHER),dict(target_request_id=OTHER),dict(body_sha256="b"*64),dict(message_id="private")):
            server,notice,worker=self.receipt_server();row={**self.receipt(notice),**edit}
            server.display_events(worker,json.dumps(row).encode()+b"\n");self.record(server)
            self.assertEqual(server.index.receipts,{})
            self.assertTrue(worker["event_invalid"])
        server,notice,worker=self.receipt_server()
        server.display_events(worker,json.dumps(self.receipt(notice,"received")).encode()+b"\n")
        server.display_events(worker,json.dumps({**self.receipt(notice),"message_id":OTHER}).encode()+b"\n")
        self.assertIsNone(server.notifications[notice["request_id"]]["final"])

    def test_reordered_received_does_not_downgrade_ack_and_rejected_is_distinct(self):
        for final in ("ack","rejected"):
            server,notice,worker=self.receipt_server()
            for event in (final,"received",final):server.display_events(worker,json.dumps(self.receipt(notice,event)).encode()+b"\n")
            self.record(server);self.record(server)
            self.assertEqual(server.index.receipts[notice["request_id"]]["notification"],final)
            self.assertEqual(server.api.record.call_count,2)

    def test_missing_ack_after_process_and_channel_end_becomes_unknown(self):
        server,notice,worker=self.receipt_server();self.record(server)
        proc=mock.Mock();proc.poll.return_value=0;proc.stdout.closed=True
        worker.update(proc=proc,channel=SimpleNamespace(closed=True));server.running[notice["target_request_id"]]=worker
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"pump_output"),mock.patch.object(server,"record"):
            server.collect(0)
        self.record(server)
        self.assertEqual(server.index.receipts[notice["request_id"]]["notification"],"unknown")
        self.assertNotIn("message_id",server.index.receipts[notice["request_id"]])

    def test_ack_is_retained_when_cli_fails_after_receipt(self):
        server,notice,worker=self.receipt_server()
        server.display_events(worker,json.dumps(self.receipt(notice)).encode()+b"\n")
        proc=mock.Mock();proc.poll.return_value=143;proc.stdout.closed=True
        worker.update(proc=proc,channel=SimpleNamespace(closed=True));server.running[notice["target_request_id"]]=worker
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"pump_output"),mock.patch.object(server,"record"):server.collect(0)
        self.record(server);self.record(server)
        self.assertEqual(server.index.receipts[notice["request_id"]]["notification"],"ack")

    def test_lost_receipt_state_is_queried_never_reposted(self):
        server,notice,worker=self.receipt_server();self.record(server)
        server.display_events(worker,json.dumps(self.receipt(notice)).encode()+b"\n")
        server.api.record.side_effect=ISSUE.Refused("lost response")
        self.record(server);entry=server.notifications[notice["request_id"]];row=entry["row"]
        self.assertEqual(server.index.receipts,{})
        entry["check_at"]=0;server.api.comments.return_value=([],0);self.record(server)
        self.assertEqual(server.api.record.call_count,2);self.assertEqual(server.index.receipts,{})
        entry["check_at"]=0;server.api.comments.return_value=([server_comment(row,100,state=True)],0);self.record(server)
        self.assertEqual(server.api.record.call_count,2);self.assertEqual(server.index.receipts[notice["request_id"]],row)

    def test_old_received_records_do_not_become_ack_or_hold_exclusions(self):
        server,notice,worker=self.receipt_server();self.record(server)
        index=ISSUE.ServerIndex(REPO,7)
        for row in (server.index.prepared[notice["request_id"]],server.index.notification_states[notice["request_id"]]):index.state(row)
        self.assertEqual(index.receipts,{})
        self.assertFalse(index.blocked(server_request_row(3,108)))
        receipt={**self.receipt(notice),"state":"receipt","notification":"ack","issue":notice["issue"],"schema_version":1}
        for key in ("event","at","time"):receipt.pop(key)
        index.state(receipt);index.state(receipt)
        for edit in (dict(notification="unknown"),dict(target_request_id=OTHER),dict(body_sha256="c"*64)):
            with self.assertRaises(ValueError):index.state({**receipt,**edit})
        with self.assertRaises(ValueError):index.state({**server.index.notification_states[notice["request_id"]],"notification":"ack"})

    def test_prepared_uuid_cannot_be_retired_by_rejected_control(self):
        first=server_request_row();server=self.server([first]);rid=first["request_id"]
        server.index.state(dict(schema_version=1,request_id=rid,issue=first["issue"],state="prepared",action="start",body_sha256=first["body_sha256"]))
        row=management_request(1,server_request_row(2),action="cancel")
        with self.assertRaises(ValueError):server.index.state({**row,"state":"rejected","reason":"target_not_pending"})
        self.assertNotIn(rid,server.index.ended)

    def test_updated_prepared_must_match_confirmed_sha_and_exclusions(self):
        first=server_request_row();update=management_request(2,first,body_sha256="b"*64,exclusive_with=[2])
        server=self.server([first,update]);self.control(server)
        row=dict(schema_version=1,request_id=update["request_id"],issue=first["issue"],state="prepared",action="start",body_sha256="b"*64,exclusive_with=[2])
        for edit in (dict(body_sha256="c"*64),dict(exclusive_with=[])):
            with self.assertRaises(ValueError):server.index.state({**row,**edit})
        server.index.state(row)

    def test_stop_while_validating_control_never_posts_or_indexes_cleared_queue(self):
        first=server_request_row();update=management_request(2,first);server=self.server([first,update])
        with redirect_stdout(io.StringIO()),mock.patch.object(server,"eligible",side_effect=lambda r:server.stop()):server.controls()
        server.api.record.assert_not_called();self.assertEqual(list(server.waiting),[])

    def test_multiple_notifications_bind_individual_input_uuids(self):
        server,notice,worker=self.receipt_server()
        second={**notice,"request_id":OTHER,"body_sha256":"b"*64}
        prepared={**server.index.prepared[notice["request_id"]],"request_id":OTHER,"body_sha256":"b"*64}
        server.index.state(prepared)
        server.notifications[OTHER]=dict(request=second,observed=set(),final=None,
            row=dict(schema_version=1,request_id=OTHER,issue=second["issue"],state="finished",notification="received"))
        server.display_events(worker,json.dumps(self.receipt(notice,"received")).encode()+b"\n")
        # 別通知に同じ入力UUIDを誤帰属させない。
        server.display_events(worker,json.dumps(self.receipt(second)).encode()+b"\n")
        self.assertIsNone(server.notifications[OTHER]["final"])
        valid={**self.receipt(second),"message_id":OTHER}
        server.display_events(worker,json.dumps(valid).encode()+b"\n")
        self.record(server)
        self.assertEqual(server.index.receipts[OTHER]["message_id"],OTHER)
        self.assertNotIn(notice["request_id"],server.index.receipts)
        server.display_events(worker,json.dumps(self.receipt(notice)).encode()+b"\n");self.record(server)
        self.assertEqual(server.index.receipts[notice["request_id"]]["message_id"],SID)

    def test_history_rejects_input_uuid_reuse_across_notifications(self):
        server,notice,worker=self.receipt_server()
        server.display_events(worker,json.dumps(self.receipt(notice)).encode()+b"\n");self.record(server)
        second={**server.index.prepared[notice["request_id"]],"request_id":OTHER,"body_sha256":"b"*64}
        server.index.state(second)
        server.index.state(dict(schema_version=1,request_id=OTHER,issue=second["issue"],state="finished",notification="received"))
        bad={**server.index.receipts[notice["request_id"]],"request_id":OTHER,"body_sha256":"b"*64}
        with self.assertRaises(ValueError):server.index.state(bad)
        self.assertNotIn(OTHER,server.index.receipts)

    def test_management_conflicting_states_never_resolve_unknown(self):
        first=server_request_row();update=management_request(2,first);server=self.server([first,update])
        server.api.record.side_effect=ISSUE.Refused("lost")
        self.control(server);row=server.pending_control["row"]
        good=server_comment(row,100,state=True)
        conflict=server_comment({**row,"state":"rejected","reason":"target_not_pending"},101,state=True)
        with redirect_stdout(io.StringIO()):server.reconcile_control([good,conflict])
        self.assertIsNotNone(server.pending_control);self.assertEqual(server.waiting[0],first)

    def test_poll_observation_does_not_discard_target_before_full_reconciliation(self):
        first=server_request_row();update=management_request(2,first);server=self.server([first,update])
        server.api.record.side_effect=ISSUE.Refused("lost")
        self.control(server);row=server.pending_control["row"];comment=server_comment(row,100,state=True)
        server.index.ingest([comment])
        self.assertIn(first["request_id"],server.index.ended)
        server.options.max_running=1
        with redirect_stdout(io.StringIO()),mock.patch.object(ISSUE.subprocess,"Popen") as launch:server.dispatch()
        launch.assert_not_called();self.assertEqual(server.waiting[0],first)
        with redirect_stdout(io.StringIO()):server.reconcile_control([comment])
        self.assertEqual(server.waiting[0]["request_id"],update["request_id"])

    def test_final_receipt_lost_readback_or_page_failure_never_reposts(self):
        server,notice,worker=self.receipt_server();self.record(server)
        server.display_events(worker,json.dumps(self.receipt(notice)).encode()+b"\n")
        server.api.record.side_effect=ISSUE.Refused("readback mismatch");self.record(server)
        entry=server.notifications[notice["request_id"]];row=entry["row"]
        entry["check_at"]=0;server.api.comments.side_effect=ISSUE.Refused("partial page");self.record(server)
        self.assertEqual(server.index.receipts,{})
        server.api.comments.side_effect=None
        duplicate=[server_comment(row,100,state=True),server_comment(row,101,state=True)]
        entry["check_at"]=0;server.api.comments.return_value=(duplicate,0);self.record(server)
        self.assertEqual(server.index.receipts,{})
        self.assertEqual(server.api.record.call_count,2)



class Servers(Fixture):
    def test_priority_orders_queued_launches_and_stays_out_of_state(self):
        self.control()
        requests=[server_request_row(1,1,priority="low"),server_request_row(2,2),server_request_row(3,3,priority="high")]
        for request in requests:self.submit(request)
        proc,stream=self.start_server("--max-running","1")
        self.wait_for(lambda:len(self.states("finished"))==3)
        self.stop_server(proc,stream)
        self.assertEqual([row["request_id"] for row in self.states("prepared")],
                         [requests[i]["request_id"] for i in (2,1,0)])
        self.assertFalse(any("priority" in row for row in self.states("prepared")+self.states("finished")))

    def test_hooks_mixed_workers_keep_independent_flags_and_state(self):
        self.control(hook_stops=2)
        proc,stream=self.start_server("--max-running","2")
        requests=[server_request_row(1,1,hooks=False,action="resume",session_id=SID),
                  server_request_row(2,2,cli="claude",hooks=True),server_request_row(3,3)]
        for request in requests:self.submit(request)
        self.wait_for(lambda:len(self.states("finished"))==3)
        self.stop_server(proc,stream)
        for request in requests:
            rid=request["request_id"]
            prepared=next(row for row in self.states("prepared") if row["request_id"]==rid)
            finished=next(row for row in self.states("finished") if row["request_id"]==rid)
            self.assertEqual(finished["runner_exit"],0)
            if "hooks" in request:
                self.assertIs(prepared["hooks"],request["hooks"])
                self.assertEqual((finished["hooks"],finished["hooks_effective"]),(request["hooks"],None))
                self.assertNotIn("hooks_override_applied",finished)
            else:self.assertNotIn("hooks",prepared);self.assertNotIn("hooks",finished)
        self.assertEqual(len(self.launches()),3)
        self.assertFalse((self.home/".codex/config.toml").exists())
        self.assertFalse((self.home/".claude/settings.json").exists())

    def test_policy_mixed_parallel_requests_keep_context_and_state_separate(self):
        self.control()
        server,out=self.start_server('--max-running','2')
        policy=HookPolicyContracts().policy()
        requests=[server_request_row(1,1,hooks=True,hook_policy=policy),
                  server_request_row(2,2,cli='claude',hooks=True,hook_policy={**policy,'profile':'documentation-check','max_continuations':0}),
                  server_request_row(3,1,hooks=False,action='resume',session_id=SID)]
        for request in requests:self.submit(request)
        self.wait_for(lambda:len(self.states('finished'))==3)
        self.stop_server(server,out)
        contexts=[json.loads(line) for line in (self.base/'hook-contexts.jsonl').read_text().splitlines()]
        self.assertEqual(len(contexts),2);self.assertEqual(len({row['state_path'] for row in contexts}),2)
        for request in requests:
            rid=request['request_id'];prepared=next(row for row in self.states('prepared') if row['request_id']==rid)
            end=next(row for row in self.states('finished') if row['request_id']==rid)
            self.assertEqual(end['runner_exit'],0)
            if 'hook_policy' in request:
                context=next(row for row in contexts if row['request_id']==rid)
                self.assertEqual(context['issue'],request['issue']);self.assertEqual(context['hook_policy'],request['hook_policy'])
                self.assertEqual(prepared['hook_policy'],request['hook_policy']);self.assertEqual(end['hook_policy'],request['hook_policy'])
                self.assertIsNone(end['hook_policy_applied']);self.assertIsNone(end['hook_policy_stop_reason'])
                self.assertFalse(Path(context['state_path']).exists())
            else:self.assertNotIn('hook_policy',end)
        index=ISSUE.ServerIndex(REPO,7);self.assertEqual(index.bootstrap(self.data()['comments']),[])
        self.assertEqual(len(index.finished),3)
        self.assertFalse((self.home/'.codex').exists());self.assertFalse((self.home/'.claude').exists())

    def setUp(self):
        super().setUp()
        self.write("server-data.json", dict(comments=[]))
        (self.bin/"gh").write_text(f"#!{sys.executable}\n" + SERVER_GH_MOCK)
        invocation = r"""
import fcntl,json,os,sys
from pathlib import Path
with (Path(os.environ["IR_FIXTURE"])/"server-lock").open("a") as _fixture_lock:
 fcntl.flock(_fixture_lock,fcntl.LOCK_EX)
 with (Path(os.environ["IR_FIXTURE"])/"calls.jsonl").open("a") as _fixture_calls:
  print(json.dumps(dict(tool=Path(sys.argv[0]).name,args=sys.argv[1:],cwd=str(Path.cwd()))),file=_fixture_calls)
"""
        for name in ("codex", "claude"):
            (self.bin/name).write_text(f"#!{sys.executable}\n" + invocation + UPDATE_MOCK)
        self.processes = []
        self.addCleanup(self.cleanup_processes)

    def cleanup_processes(self):
        for proc in self.processes:
            if proc.poll() is None: proc.send_signal(signal.SIGTERM)
        for proc in self.processes:
            try: proc.wait(timeout=8)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait()

    def data(self, change=None):
        with (self.base/"server-lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            row=json.loads((self.base/"server-data.json").read_text())
            if change:
                change(row);self.write("server-data.json",row)
            return row

    def submit(self, row, identifier=None, **kwargs):
        self.data(lambda data:data["comments"].append(server_comment(row, identifier or len(data["comments"])+1, **kwargs)))

    def start_server(self, *extra, poll_interval=.05):
        output=tempfile.TemporaryFile(); self.addCleanup(output.close)
        # 公開引数の30秒制約を変えず、隔離ハーネスだけで監視待機を短縮する。
        program=("import sys;sys.path.insert(0,"+repr(str(SCRIPT.parent))+");import test_issue as t;"
                 "o=t.ISSUE.parse_args(sys.argv[1:]);o.poll_interval="+repr(poll_interval)+";"
                 "original=t.ISSUE.ServerConsole.event;"
                 "t.ISSUE.ServerConsole.event=lambda self,n,label,stamp,when:(print('FIXED_EVENT',n,label,flush=True),original(self,n,label,stamp,when))[-1];"
                 "sys.exit(t.ISSUE.run_server(o))")
        proc=subprocess.Popen([sys.executable,"-B","-c",program,"--server","--repo",REPO,*extra],
                              cwd=self.root,env=self.env,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT)
        self.processes.append(proc)
        self.wait_for(lambda:"Started: server" in self.output(output) or proc.poll() is not None)
        return proc,output

    def output(self, stream):
        return os.pread(stream.fileno(),2_000_000,0).decode("utf-8","replace")

    def wait_for(self, condition, timeout=10):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if condition():return
            time.sleep(.03)
        self.fail("Timed out waiting for isolated server fixture")

    def states(self, state=None):
        records=[ISSUE.server_json(r["body"],ISSUE.STATE_PREFIX) for r in self.data()["comments"] if r["body"].startswith(ISSUE.STATE_PREFIX)]
        return [r for r in records if state is None or r["state"]==state]

    def stop_server(self, proc, output):
        proc.send_signal(signal.SIGINT);proc.wait(timeout=10)
        self.assertEqual(proc.returncode,0,self.output(output))
        self.assertNotIn("Traceback",self.output(output))

    def test_idle_timeout_final_scan_exits_and_releases_server_resources(self):
        before=set(self.root.rglob("*"))
        for _ in range(2):
            proc,out=self.start_server("--idle-timeout","1",poll_interval=60)
            proc.wait(timeout=5)
            self.assertEqual(proc.returncode,0,self.output(out))
            self.assertEqual(self.output(out).count("Stopping: idle timeout reached (1s)"),1)
            self.assertEqual(self.output(out).count('Final events: '),1)
            self.assertTrue(self.output(out).rstrip().endswith('🔗 ℹ️ [runner] Final events: Idle'))
            self.assertNotIn("Traceback",self.output(out))
        queries=[row for row in self.calls() if row["tool"]=="gh" and any(a.startswith(f"/repos/{REPO}/issues/comments?") for a in row["args"])]
        self.assertEqual(len(queries),4)
        self.assertFalse([row for row in self.calls() if row["tool"] in ("codex","claude")])
        self.assertEqual(self.states(),[])
        self.assertEqual(set(self.root.rglob("*")),before)

    def test_idle_final_scan_accepts_request_and_waits_for_report_before_new_idle(self):
        proc,out=self.start_server("--idle-timeout","1",poll_interval=60)
        self.submit(server_request_row())
        self.wait_for(lambda:len(self.states("prepared"))==1)
        self.assertIsNone(proc.poll())
        proc.wait(timeout=8)
        self.assertEqual(proc.returncode,0,self.output(out))
        self.assertEqual(self.states("finished")[0]["runner_exit"],0)
        self.assertEqual(len([r for r in self.calls() if r["tool"] in ("codex","claude")]),1)
        self.assertLess(self.output(out).index("Finished: Runner"),self.output(out).index("Stopping: idle timeout"))
        summary=self.output(out).split('Final events: ',1)[1].strip()
        self.assertEqual(self.output(out).count('Final events: '),1)
        self.assertRegex(summary,r'^\d\d:\d\d #1 Started -> (?:\d\d/\d\d )?\d\d:\d\d #1 Ended PASS -> Idle$')
        self.assertNotIn('\x1b',summary)

    def test_idle_polling_reduces_scans_without_resetting_timeout(self):
        proc,out=self.start_server("--idle-timeout","4")
        proc.wait(timeout=7)
        self.assertEqual(proc.returncode,0,self.output(out))
        queries=[row for row in self.calls() if row["tool"]=="gh" and any(a.startswith(f"/repos/{REPO}/issues/comments?") for a in row["args"])]
        self.assertGreaterEqual(len(queries),2)
        self.assertLessEqual(len(queries),18)
        self.assertIn("Stopping: idle timeout reached (4s)",self.output(out))

    def test_idle_timeout_retains_parallel_partial_results_in_normal_output(self):
        self.control(final='合成報告\nISSUE_REPORT: '+json.dumps({**REPORT,'result':'PARTIAL'}))
        proc,out=self.start_server('--idle-timeout','1','--max-running','2')
        self.submit(server_request_row(1,1));self.submit(server_request_row(2,2,cli='claude'))
        proc.wait(timeout=10)
        text=self.output(out);self.assertEqual(proc.returncode,0,text)
        self.assertEqual(text.count('Final events: '),1)
        summary=text.split('Final events: ',1)[1].strip()
        self.assertIn('#1 Ended PARTIAL',summary);self.assertIn('#2 Ended PARTIAL',summary)
        self.assertTrue(summary.endswith(' -> Idle'));self.assertNotIn('\x1b',summary)
        self.assertEqual(len(self.states('finished')),2)
        self.assertTrue(all(row['runner_exit']==0 for row in self.states('finished')))

    def test_idle_final_scan_failure_prevents_exit_and_preserves_backoff(self):
        proc,out=self.start_server("--idle-timeout","1",poll_interval=60)
        self.data(lambda row:row.update(fail_comment_fetch=True))
        self.wait_for(lambda:"Polling paused:" in self.output(out))
        calls=len(self.calls());time.sleep(1.3)
        self.assertIsNone(proc.poll());self.assertEqual(len(self.calls()),calls)
        self.stop_server(proc,out)
        self.assertNotIn("idle timeout reached",self.output(out))

    def test_old_unknown_blocks_idle_timeout_but_normal_comments_do_not(self):
        req=server_request_row()
        prepared=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],state="prepared",action="start",body_sha256=req["body_sha256"])
        self.data(lambda data:data["comments"].append(server_comment(prepared,100,state=True,created="2026-12-08T00:00:00Z")))
        proc,out=self.start_server("--idle-timeout","1",poll_interval=60)
        time.sleep(1.3);self.assertIsNone(proc.poll());self.stop_server(proc,out)
        self.data(lambda data:data.update(comments=[]))
        proc,out=self.start_server("--idle-timeout","1",poll_interval=60)
        self.data(lambda data:data["comments"].append({**server_comment(req,101),"body":"通常コメント"}))
        proc.wait(timeout=5);self.assertEqual(proc.returncode,0,self.output(out))
        self.assertEqual(self.states(),[])

    def test_capacity_failure_preserves_sibling_run_and_records_each_actual_exit(self):
        for n,capacity_cli in enumerate(("codex","claude")):
            with self.subTest(capacity_cli=capacity_cli):
                event=(dict(method="error",params=dict(threadId=SID,turnId="turn-one",willRetry=True,
                           error=dict(codexErrorInfo="serverOverloaded",message="fixture model at capacity")))
                       if capacity_cli=="codex" else
                       dict(type="system",subtype="api_retry",session_id=SID,error="overloaded",error_status=529))
                self.control(**{capacity_cli+"_events":[event]})
                proc,out=self.start_server("--max-running","2")
                bad=server_request_row(n*2+1,n*2+1,cli=capacity_cli)
                good=server_request_row(n*2+2,n*2+2,cli="claude" if capacity_cli=="codex" else "codex")
                self.submit(bad);self.submit(good)
                self.wait_for(lambda:len(self.states("finished"))==(n+1)*2)
                self.stop_server(proc,out)
                exits={row["request_id"]:row["runner_exit"] for row in self.states("finished")}
                self.assertEqual(exits[bad["request_id"]],3)
                self.assertEqual(exits[good["request_id"]],0)
                self.assertIn("Model capacity unavailable",self.output(out))
        self.assertEqual(len([r for r in self.calls() if r["tool"] in ("codex","claude")]),4)

    def test_usage_limit_preserves_sibling_run_and_records_native_end_reason(self):
        for n, cli in enumerate(("codex", "claude")):
            with self.subTest(cli=cli):
                if cli == "codex":
                    self.control(codex_events=[dict(method="error", params=dict(threadId=SID, turnId="turn-one",
                                 willRetry=False, error=dict(codexErrorInfo="usageLimitExceeded", message="fixture quota")))])
                else:
                    self.control(claude_events=[dict(type="assistant", session_id=SID, error="rate_limit")],
                                 usage_result=dict(subtype="success", is_error=True))
                proc, out = self.start_server("--max-running", "2")
                bad = server_request_row(n*2+1, n*2+1, cli=cli)
                good = server_request_row(n*2+2, n*2+2, cli="claude" if cli=="codex" else "codex")
                self.submit(bad); self.submit(good)
                self.wait_for(lambda: len(self.states("finished")) == (n+1)*2)
                self.stop_server(proc, out)
                states = {row["request_id"]:row for row in self.states("finished")}
                self.assertEqual(states[bad["request_id"]]["runner_exit"], 3)
                self.assertEqual(states[good["request_id"]]["runner_exit"], 0)
                self.assertEqual(set(states[bad["request_id"]]), {"schema_version", "request_id", "issue", "state", "runner_exit", "usage", "end_reason"})
                self.assertEqual(states[bad["request_id"]]["end_reason"],"usage_limit")
                self.assertIn("Failure type: Usage limit reached (USAGE_LIMIT)", self.output(out))
        self.assertEqual(len([r for r in self.calls() if r["tool"] in ("codex", "claude")]), 4)

    def test_native_quota_hold_keeps_other_cli_running_and_release_starts_waiting_request(self):
        for offset,cli in ((0,'codex'),(10,'claude')):
            if cli=='codex':
                events=[dict(method='account/rateLimits/updated',params=dict(rateLimits=dict(limitId='codex',primary=dict(
                            usedPercent=100,windowDurationMins=300,resetsAt=2000000000)))),
                        dict(method='error',params=dict(threadId=SID,turnId='turn-one',willRetry=False,
                             error=dict(codexErrorInfo='usageLimitExceeded',message='fixture quota')))]
                self.control(codex_events=events)
            else:
                events=[dict(type='rate_limit_event',session_id=SID,rate_limit_info=dict(rateLimitType='five_hour',utilization=1,resetsAt=2000000000)),
                        dict(type='assistant',session_id=SID,error='rate_limit')]
                self.control(claude_events=events,usage_result=dict(subtype='success',is_error=True))
            proc,out=self.start_server('--pause-on-usage-limit','--max-running','2')
            first=server_request_row(offset+1,offset+1,cli=cli);self.submit(first)
            self.wait_for(lambda:any(r['request_id']==first['request_id'] for r in self.states('finished')))
            self.control()
            waiting=server_request_row(offset+2,offset+2,cli=cli)
            other=server_request_row(offset+3,offset+3,cli='claude' if cli=='codex' else 'codex')
            self.submit(waiting);self.submit(other)
            self.wait_for(lambda:any(r['request_id']==other['request_id'] for r in self.states('finished')))
            self.assertNotIn(waiting['request_id'],[r['request_id'] for r in self.states('prepared')])
            release=dict(schema_version=1,request_id=server_request_row(offset+4)['request_id'],issue=first['issue'],action='release',target_request_id=first['request_id'])
            self.submit(release)
            self.wait_for(lambda:any(r['request_id']==waiting['request_id'] for r in self.states('finished')))
            self.stop_server(proc,out)
            self.assertTrue(any(r['request_id']==release['request_id'] for r in self.states('released')))
            self.assertEqual(len([r for r in self.states('prepared') if r['request_id']==first['request_id']]),1)
            self.assertIn('Waiting: USAGE',self.output(out))

    def test_server_dates_use_local_zone_without_changing_api_boundary(self):
        from urllib.parse import parse_qs, urlsplit
        for zone, expected in (("Asia/Tokyo", "2026/12/09 08:59:59 JST"),
                               ("UTC", "2026/12/08 23:59:59 UTC"),
                               ("America/Los_Angeles", "2026/12/08 15:59:59 PST")):
            with self.subTest(zone=zone):
                self.env["TZ"] = zone
                before = len(self.calls())
                proc, stream = self.start_server()
                self.wait_for(lambda: any("since=" in a for row in self.calls()[before:]
                                          if row["tool"] == "gh" for a in row["args"]))
                self.stop_server(proc, stream)
                output = self.output(stream)
                self.assertIn("monitoring updates since " + expected, output)
                self.assertNotIn("monitoring updates since 2026-12-08T23:59:59Z", output)
                queries = [parse_qs(urlsplit(arg).query) for row in self.calls()[before:]
                           if row["tool"] == "gh" for arg in row["args"]
                           if arg.startswith(f"/repos/{REPO}/issues/comments?") and "since=" in arg]
                self.assertTrue(queries)
                self.assertTrue(all(q["since"] == ["2026-12-08T23:59:59Z"] for q in queries))
                self.assertFalse(self.launches())

    def test_usage_is_raw_in_finished_states_and_not_in_report_headers(self):
        final = "報告原文\r\nISSUE_REPORT: " + json.dumps({**REPORT, "result": "PARTIAL"})
        codex = dict(method="thread/tokenUsage/updated", params=dict(threadId=SID, turnId="turn-one",
                    tokenUsage=dict(total=dict(inputTokens=100, cachedInputTokens=60, outputTokens=20))))
        claude = dict(modelUsage={"fixture-claude": dict(inputTokens=40, cacheReadInputTokens=60,
                                      cacheCreationInputTokens=10, outputTokens=20, costUSD=0.125)}, total_cost_usd=0.125)
        self.control(final=final, token_notifications=[codex], usage_result=claude)
        proc, stream = self.start_server("--max-running", "2")
        self.submit(server_request_row(1, 1)); self.submit(server_request_row(2, 2, cli="claude", action="resume", session_id=SID))
        self.wait_for(lambda: len(self.states("finished")) == 2); self.stop_server(proc, stream)
        states = {row["issue"]: row for row in self.states("finished")}
        self.assertTrue(all(row["runner_exit"] == 0 for row in states.values()))
        self.assertEqual(states[REPO+"#1"]["usage"]["records"][0]["data"], codex["params"])
        self.assertEqual(states[REPO+"#2"]["usage"]["records"][0]["data"], dict(session_id=SID, subtype="success", **claude))
        reports = [row["body"] for row in self.data()["comments"] if "- Runner request: " in row["body"]]
        self.assertEqual(len(reports), 2)
        self.assertTrue(all("- Tokens:" not in body and body.endswith("\n\n"+final) for body in reports))

    def test_codex_child_and_claude_native_tree_values_are_not_reaggregated(self):
        fixture = SubagentUsage()
        spawn = fixture.spawn(model="fixture-model"); spawn["params"]["turnId"] = "turn-one"
        parent = fixture.usage(SID, "turn-one", 100); child = fixture.usage(OTHER, "child-turn", 50)
        claude = {"shared-model": dict(inputTokens=110, cacheReadInputTokens=30, cacheCreationInputTokens=0, outputTokens=25)}
        self.control(token_notifications=[parent, child, spawn],
                     claude_subagents=[dict(type="assistant", message=dict(content=[], usage=dict(input_tokens=999999)))],
                     usage_result=dict(modelUsage=claude))
        proc, stream = self.start_server("--max-running", "2")
        self.submit(server_request_row(1, 1)); self.submit(server_request_row(2, 2, cli="claude"))
        self.wait_for(lambda: len(self.states("finished")) == 2); self.stop_server(proc, stream)
        states = {row["issue"]: row for row in self.states("finished")}
        for row in states.values():
            self.assertEqual(row["runner_exit"], 0); self.assertTrue(ISSUE.valid_usage(row["usage"]))
        codex = states[REPO+"#1"]["usage"]["records"]
        self.assertEqual(len(codex), 2)
        self.assertEqual(codex[0]["data"], parent["params"]); self.assertEqual(codex[1]["data"], child["params"])
        self.assertEqual(codex[0]["model"], codex[1]["model"])
        self.assertEqual(states[REPO+"#2"]["usage"]["records"][0]["data"]["modelUsage"], claude)
        reports = [row for row in self.data()["comments"] if "- Runner request: " in row["body"]]
        self.assertEqual(len(reports), 2)
        self.assertTrue(all("999999" not in row["body"] for row in reports))

    def check_quota_publication(self,publish):
        final='原報告の完全保持\r\nISSUE_REPORT: '+json.dumps(REPORT)
        self.control(quota_events=True,final=final)
        proc,stream=self.start_server('--max-running','2',*(() if publish else ('--no-publish-rate-limits',)))
        self.submit(server_request_row(1,1));self.submit(server_request_row(2,2,cli='claude',action='resume',session_id=SID))
        self.wait_for(lambda:len(self.states('finished'))==2);self.stop_server(proc,stream)
        states=self.states('finished');self.assertEqual(len(states),2)
        for state in states:
            self.assertEqual(state['runner_exit'],0);self.assertTrue(ISSUE.valid_usage(state['usage']))
            self.assertEqual('rate_limits' in state,publish)
            if publish:
                self.assertTrue(ISSUE.valid_rate_limits(state['rate_limits']))
                windows=state['rate_limits']['windows'];self.assertEqual(len(windows),2)
                self.assertEqual(windows[0]['remaining_percent'],0)
        comments=self.data()['comments']
        records=[row['body'] for row in comments if row['body'].startswith(ISSUE.STATE_PREFIX)]
        self.assertTrue(records);self.assertTrue(all('\n' not in text for text in records))
        reports=[row['body'] for row in comments if '- Runner request: ' in row['body']]
        self.assertEqual(len(reports),2)
        self.assertTrue(all(body.endswith('\n\n'+final) and 'rate_limits' not in body for body in reports))
        self.assertTrue(all('rate_limits' not in row for row in self.states('prepared')))
        self.assertFalse(any(flag in row['args'] for row in self.launches()
                             for flag in ('--publish-rate-limits','--no-publish-rate-limits')))

    def test_quota_publication_can_be_disabled_without_changing_existing_records(self):
        self.check_quota_publication(False)

    def test_concurrent_cli_quotas_reach_finished_states_by_default(self):
        self.check_quota_publication(True)

    def test_missing_usage_keeps_confirmed_exit_without_fabricated_counts(self):
        self.control(usage_result={})
        proc, stream = self.start_server(); self.submit(server_request_row())
        self.wait_for(lambda: len(self.states("finished")) == 1); self.stop_server(proc, stream)
        row = self.states("finished")[0]
        self.assertEqual(row["runner_exit"], 0); self.assertEqual(row["usage"], ISSUE.unavailable_usage("codex"))

    def test_delayed_requests_survive_poll_clock_advances_without_reexecution(self):
        self.data(lambda row:row.update(advance_comment_clock=True,visible_after_scan={"129":8,"130":8}))
        proc,out=self.start_server("--max-running","2")
        requests=[server_request_row(1,129),server_request_row(2,130,cli="claude",action="resume",session_id=SID)]
        self.data(lambda row:row["comments"].extend(server_comment(request,identifier) for request,identifier in zip(requests,(129,130))))
        self.wait_for(lambda:len(self.states("finished"))==2)
        scans=self.data()["comment_scans"]
        self.wait_for(lambda:self.data()["comment_scans"]>=scans+3)
        self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[r["request_id"] for r in requests])
        self.assertEqual(len([r for r in self.calls() if r["tool"] in ("codex","claude")]),2)
        from urllib.parse import parse_qs,urlsplit
        queries=[parse_qs(urlsplit(a).query) for r in self.calls() if r["tool"]=="gh" for a in r["args"]
                 if a.startswith(f"/repos/{REPO}/issues/comments?")]
        self.assertGreaterEqual(len(queries),8)
        self.assertTrue(all(q["since"]==["2026-12-08T23:59:59Z"] for q in queries[1:]))

    def test_delayed_update_cancel_and_notify_keep_order_and_single_receipt(self):
        path=self.bin/"codex"
        path.write_text(path.read_text().replace("deadline=time.monotonic()+1.8","deadline=time.monotonic()+5"))
        self.data(lambda row:row.update(advance_comment_clock=True))
        proc,out=self.start_server()
        first=server_request_row(1,108);self.submit(first)
        self.wait_for(lambda:(self.base/"active").exists())
        waiting=server_request_row(2,129,cli="claude")
        update=management_request(3,waiting,model="fixture")
        cancel=management_request(4,{**waiting,"request_id":update["request_id"]},action="cancel")
        body="遅れて取得できる追加指示"
        notice=server_request_row(5,108,action="notify",target_request_id=first["request_id"],body_sha256=hashlib.sha256(body.encode()).hexdigest())
        del notice["cli"];del notice["mode"]
        def publish(row):
            row["bodies"]={"108":body}
            row["visible_after_scan"]={str(i):row["comment_scans"]+3 for i in (201,202,203,204)}
            row["comments"].extend(server_comment(r,i) for r,i in zip((waiting,update,cancel,notice),(201,202,203,204)))
        self.data(publish)
        self.wait_for(lambda:len(self.states("receipt"))==1)
        self.wait_for(lambda:len(self.states("finished"))==2)
        self.stop_server(proc,out)
        self.assertEqual(len(self.states("updated")),1);self.assertEqual(len(self.states("cancelled")),1)
        self.assertEqual(self.states("receipt")[0]["notification"],"ack")
        self.assertEqual(self.states("receipt")[0]["request_id"],notice["request_id"])
        self.assertEqual([r["tool"] for r in self.calls() if r["tool"] in ("codex","claude")],["codex"])
        records=self.states()
        self.assertLess(records.index(self.states("updated")[0]),records.index(self.states("cancelled")[0]))


    def test_same_scan_update_then_cancel_happens_before_any_launch(self):
        first=server_request_row(1,1);second=server_request_row(2,2)
        update=management_request(3,first,model="fixture",effort="low")
        cancel=management_request(4,{**first,"request_id":update["request_id"]},action="cancel")
        proc,out=self.start_server()
        self.data(lambda row:row["comments"].extend(server_comment(r,i) for i,r in enumerate((first,second,update,cancel),1)))
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[second["request_id"]])
        self.assertEqual(len(self.states("updated")),1);self.assertEqual(len(self.states("cancelled")),1)
        self.assertIn("FIXED_EVENT 1 Updated",self.output(out));self.assertIn("FIXED_EVENT 1 Cancelled",self.output(out))
        self.assertEqual([r["tool"] for r in self.calls() if r["tool"] in ("codex","claude")],["codex"])

    def test_update_frees_exclusion_and_preserves_resume_and_fifo(self):
        first=server_request_row(1,1,cli="codex")
        target=server_request_row(2,2,action="resume",session_id=SID,cli="claude",exclusive_with=[1],model="old",effort="high")
        follower=server_request_row(3,3)
        proc,out=self.start_server("--max-running","2");self.submit(first)
        self.wait_for(lambda:(self.base/"active").exists())
        update=management_request(4,target,model="fixture",effort="low")
        self.data(lambda row:row["comments"].extend(server_comment(r,i) for i,r in enumerate((target,follower,update),10)))
        self.wait_for(lambda:len(self.states("finished"))==3,timeout=15);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[first["request_id"],update["request_id"],follower["request_id"]])
        args=next(r["args"] for r in self.calls() if r["tool"]=="claude")
        self.assertIn("--model",args);self.assertIn("fixture",args);self.assertIn(SID,args);self.assertNotIn("old",args)
        self.assertIn(update["request_id"],(self.base/"original-2.txt").read_text())

    def test_updated_body_sha_is_verified_by_child_before_cli_launch(self):
        first=server_request_row();update=management_request(2,first,body_sha256="a"*64)
        proc,out=self.start_server()
        self.data(lambda row:row["comments"].extend((server_comment(first,1),server_comment(update,2))))
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("finished")[0]["runner_exit"],2)
        self.assertIn("body SHA-256 mismatch",self.output(out))
        self.assertFalse(any(r["tool"] in ("codex","claude") for r in self.calls()))

    def test_notify_receipt_is_written_for_both_clis_and_replacement_target(self):
        for number,cli in ((108,"codex"),(109,"claude")):
            with self.subTest(cli=cli):
                first=server_request_row(number,number,cli=cli);update=management_request(number+10,first)
                proc,out=self.start_server("--max-running","2")
                (self.base/"active").unlink(missing_ok=True)
                self.data(lambda row:row["comments"].extend((server_comment(first,number*10),server_comment(update,number*10+1))))
                self.wait_for(lambda:(self.base/"active").exists())
                body="受領確認の追加指示"+str(number)
                self.data(lambda row:row.setdefault("bodies",{}).update({str(number):body}))
                notice=server_request_row(number+20,number,action="notify",target_request_id=update["request_id"],body_sha256=hashlib.sha256(body.encode()).hexdigest())
                del notice["cli"];del notice["mode"];self.submit(notice,identifier=number*10+2)
                self.wait_for(lambda:any(r["request_id"]==notice["request_id"] for r in self.states("receipt")))
                self.wait_for(lambda:any(r["request_id"]==update["request_id"] for r in self.states("finished")))
                self.stop_server(proc,out)
                row=next(r for r in self.states("receipt") if r["request_id"]==notice["request_id"])
                self.assertEqual(row["notification"],"ack");self.assertEqual(row["target_request_id"],update["request_id"])
                self.assertEqual(row["body_sha256"],notice["body_sha256"])
                self.assertIn("FIXED_EVENT "+str(number)+" Notify ACCEPTED",self.output(out))
                self.assertIn("FIXED_EVENT "+str(number)+" Notify ACK",self.output(out))

    def test_manual_notify_also_reaches_server_fixed_event_row(self):
        proc,out=self.start_server();first=server_request_row(1,108,cli="claude");self.submit(first)
        self.wait_for(lambda:(self.base/"active").exists())
        self.data(lambda row:row.update(bodies={"108":"手動追加通知"}))
        notice=subprocess.run([sys.executable,"-B",str(SCRIPT),f"{REPO}#108","--notify"],cwd=self.root,env=self.env,capture_output=True,text=True,timeout=8)
        self.assertEqual(notice.returncode,0,notice.stdout+notice.stderr)
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertIn("FIXED_EVENT 108 Notify ACCEPTED",self.output(out));self.assertIn("FIXED_EVENT 108 Notify ACK",self.output(out))
        self.assertEqual(self.states("receipt"),[])


    def test_lost_management_record_restores_only_confirmed_unstarted_replacement(self):
        first=server_request_row();update=management_request(2,first)
        self.data(lambda data:data.update(lost_control=True))
        proc,out=self.start_server()
        self.data(lambda row:row["comments"].extend((server_comment(first,1),server_comment(update,2))))
        self.wait_for(lambda:"Control record UNKNOWN:" in self.output(out));self.stop_server(proc,out)
        self.assertEqual(len(self.states("updated")),1);self.assertEqual(self.states("prepared"),[])
        self.data(lambda data:data.update(lost_control=False))
        proc,out=self.start_server();self.submit(first,identifier=2000)
        fresh=server_request_row(3);self.submit(fresh,identifier=2001)
        self.wait_for(lambda:len(self.states("finished"))==2);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[update["request_id"],fresh["request_id"]])
        self.assertEqual(len(self.states("updated")),1)

    def test_native_missing_or_rejected_ack_never_becomes_success_from_report(self):
        for ordinal,(cli,flag,expected) in enumerate((("codex","reject_update","rejected"),("codex","wrong_update_turn","unknown"),
                                                      ("codex","lost_update_ack","unknown"),("claude","lost_update_ack","unknown")),1):
            with self.subTest(cli=cli,flag=flag):
                self.control(**{flag:True})
                number=200+ordinal;first=server_request_row(ordinal*10,number,cli=cli)
                (self.base/"active").unlink(missing_ok=True)
                proc,out=self.start_server();self.submit(first,identifier=ordinal*10000)
                self.wait_for(lambda:(self.base/"active").exists())
                body="受領異常合成値"+str(ordinal);sha=hashlib.sha256(body.encode()).hexdigest()
                self.data(lambda row:row.setdefault("bodies",{}).update({str(number):body}))
                notice=server_request_row(ordinal*10+1,number,action="notify",target_request_id=first["request_id"],body_sha256=sha)
                del notice["cli"];del notice["mode"];self.submit(notice,identifier=ordinal*10000+1)
                self.wait_for(lambda:any(r["request_id"]==notice["request_id"] for r in self.states("receipt")))
                self.wait_for(lambda:any(r["request_id"]==first["request_id"] for r in self.states("finished")))
                self.stop_server(proc,out)
                row=next(r for r in self.states("receipt") if r["request_id"]==notice["request_id"])
                self.assertEqual(row["notification"],expected)
                self.assertNotIn("Notify ACK",self.output(out))

    def test_server_bootstrap_follows_numeric_pages_and_starts_unprepared_requests_once(self):
        old=[server_comment(server_request_row(n,n),n,created="2026-12-08T00:00:00Z") for n in (1,2)]
        self.data(lambda data:data.update(comments=old,paged_comments=True))
        proc,out=self.start_server("--max-running","2")
        self.assertIsNone(proc.poll(),self.output(out))
        self.wait_for(lambda:len(self.states("finished"))==2)
        self.submit(server_request_row(3,3))
        self.wait_for(lambda:len(self.states("finished"))==3)
        self.stop_server(proc,out)
        self.assertEqual({r["issue"] for r in self.states()},{f"{REPO}#{n}" for n in (1,2,3)})
        self.assertEqual(sum(f"/repos/{REPO}" in r["args"] for r in self.calls() if r["tool"]=="gh"),1)

    def test_authenticated_user_is_selected_without_requester(self):
        self.data(lambda row:row.update(user_id=17))
        proc,out=self.start_server()
        self.submit(server_request_row(1,1),author=7)
        self.submit(server_request_row(2,2),author=17)
        self.wait_for(lambda:len(self.states("finished"))==1)
        self.stop_server(proc,out)
        self.assertEqual({r["issue"] for r in self.states()},{f"{REPO}#2"})
        calls=self.calls()
        self.assertEqual(sum("/user" in r["args"] for r in calls if r["tool"]=="gh"),1)
        self.assertFalse(any(a.startswith("/users/") for r in calls for a in r["args"]))

    def test_invalid_authenticated_user_never_accepts_or_starts(self):
        for value in (None,True,0,-1):
            with self.subTest(user_id=value):
                self.data(lambda row:row.update(user_id=value))
                result=subprocess.run([sys.executable,"-B",str(SCRIPT),"--server","--repo",REPO],
                                      cwd=self.root,env=self.env,capture_output=True,text=True,timeout=5)
                self.assertEqual(result.returncode,3,result.stdout+result.stderr)
                self.assertIn("Cannot verify the authenticated GitHub user",result.stdout)
                self.assertNotIn("Traceback",result.stderr)
                self.assertEqual(self.states(),[])
                self.assertFalse(any(r["tool"] in ("codex","claude") for r in self.calls()))

    def test_both_clis_start_resume_exact_original_and_single_report(self):
        proc,out=self.start_server("--max-running","2")
        self.submit(server_request_row(1,1,cli="codex"))
        self.submit(server_request_row(2,2,cli="claude",action="resume",session_id=SID,model="fixture",effort="low"))
        self.wait_for(lambda:len(self.states("finished"))==2)
        self.stop_server(proc,out)
        reports=[r for r in self.data()["comments"] if "CLI execution report" in r["body"]]
        self.assertEqual(len(reports),2)
        for n in (1,2):
            body=(self.base/f"original-{n}.txt").read_text()
            self.assertIn("- Runner request: "+server_request_row(n)["request_id"],body)
            self.assertTrue(body.endswith("更新反映済み\nISSUE_REPORT: "+json.dumps(REPORT)))
        self.assertTrue(all(r["runner_exit"]==0 for r in self.states("finished")))

    def test_notify_while_slots_full_and_target_fixed(self):
        proc,out=self.start_server()
        start=server_request_row(1);self.submit(start)
        self.wait_for(lambda:(self.base/"active").exists())
        body="日本語の追加指示\n次の行"
        self.data(lambda d:d.update(bodies={"1":body}))
        notify=server_request_row(2,action="notify",target_request_id=start["request_id"],body_sha256=hashlib.sha256(body.encode()).hexdigest())
        del notify["cli"];del notify["mode"];self.submit(notify)
        self.wait_for(lambda:len(self.states("finished"))==2)
        self.stop_server(proc,out)
        result=next(r for r in self.states("finished") if r["request_id"]==notify["request_id"])
        self.assertIn(result["notification"],("received","ack"))
        self.assertIn(body,json.loads((self.base/"updates.txt").read_text().splitlines()[0])["params"]["input"][0]["text"])
        self.assertIn("CLI received the update",self.output(out))

    def test_claude_notify_bypasses_waiting_start_without_new_model_arguments(self):
        proc,out=self.start_server()
        req=server_request_row(1,cli="claude");self.submit(req)
        self.wait_for(lambda:(self.base/"active").exists())
        self.submit(server_request_row(2,2))
        body="Claudeへの追加\n複数行";self.data(lambda d:d.update(bodies={"1":body}))
        notify=server_request_row(3,action="notify",target_request_id=req["request_id"],body_sha256=hashlib.sha256(body.encode()).hexdigest())
        del notify["cli"];del notify["mode"];self.submit(notify)
        self.wait_for(lambda:len(self.states("finished"))==3,timeout=15);self.stop_server(proc,out)
        result=next(r for r in self.states("finished") if r["request_id"]==notify["request_id"])
        self.assertIn(result["notification"],("received","ack"))
        self.assertIn(body,json.loads((self.base/"updates.txt").read_text().splitlines()[0])["message"]["content"])

    def test_notify_pid_and_sha_checks_prevent_delivery(self):
        proc,out=self.start_server();req=server_request_row();self.submit(req)
        self.wait_for(lambda:(self.base/"active").exists())
        target=ISSUE.Workspace(REPO,str(self.root),True)
        with mock.patch.object(ISSUE,"read_issue") as fetch:
            with self.assertRaises(ISSUE.Refused):
                ISSUE.notify_update(SimpleNamespace(number=1),target,expected_pid=os.getpid())
            fetch.assert_not_called()
        self.data(lambda d:d.update(bodies={"1":"changed"}))
        notify=server_request_row(2,action="notify",target_request_id=req["request_id"])
        del notify["cli"];del notify["mode"];self.submit(notify)
        self.wait_for(lambda:len(self.states("finished"))==2);self.stop_server(proc,out)
        self.assertFalse((self.base/"updates.txt").exists())
        self.assertIn("update was not delivered",self.output(out))

    def test_unknown_requires_manual_resolution_then_new_request_id(self):
        req=server_request_row(1)
        prepared=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],state="prepared",action="start",body_sha256=req["body_sha256"])
        self.data(lambda d:d["comments"].append(server_comment(prepared,100,state=True,author=7,created="2026-12-08T00:00:00Z")))
        proc,out=self.start_server()
        resolution=dict(schema_version=1,request_id=req["request_id"],issue=req["issue"],state="resolved")
        self.data(lambda d:d["comments"].append(server_comment(resolution,101,state=True)))
        self.submit(server_request_row(2),identifier=102)
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("finished")[0]["request_id"],server_request_row(2)["request_id"])

    def test_notify_missing_managed_target_never_starts_an_agent(self):
        proc,out=self.start_server()
        req=server_request_row(1,action="notify",target_request_id=SID);del req["cli"];del req["mode"]
        self.submit(req)
        self.wait_for(lambda:"not a running managed Runner" in self.output(out));self.stop_server(proc,out)
        self.assertEqual([r["state"] for r in self.states()],["prepared","finished"])
        self.assertEqual(self.states("finished")[0]["notification"],"not_delivered")
        self.assertFalse((self.base/"active").exists())

    def test_exclusive_predecessor_then_two_parallel_followers(self):
        prefix=r"""
import atexit,fcntl,json,os,time
from pathlib import Path
_native_trace=Path(os.environ["IR_FIXTURE"])/"exclusive-lifecycle"
def _native_record(stage,ordinal=None):
 with _native_trace.open("a+") as out:
  fcntl.flock(out,fcntl.LOCK_EX);out.seek(0)
  if ordinal is None:ordinal=1+sum(json.loads(line)["stage"]=="begin" for line in out)
  print(json.dumps(dict(stage=stage,ordinal=ordinal,at=time.monotonic_ns())),file=out)
 return ordinal
_native_ordinal=_native_record("begin")
atexit.register(_native_record,"end",_native_ordinal)
if _native_ordinal>1:
 while not (Path(os.environ["IR_FIXTURE"])/"release-followers").exists():time.sleep(.02)
"""
        for name in ("codex","claude"):(self.bin/name).write_text(f"#!{sys.executable}\n"+prefix+UPDATE_MOCK)
        release=self.base/"release-followers";self.addCleanup(release.touch)
        def events():
            path=self.base/"exclusive-lifecycle"
            if not path.exists():return []
            with path.open() as stream:
                fcntl.flock(stream,fcntl.LOCK_SH)
                return [json.loads(line) for line in stream]
        self.control(final="合成の一部完了報告\nISSUE_REPORT: "+json.dumps(dict(schema_version=1,result="PARTIAL")))
        proc,out=self.start_server("--max-running","2")
        first=server_request_row(1,148,action="resume",session_id=SID,exclusive_with=[18,129])
        self.submit(first);self.submit(server_request_row(2,18));self.submit(server_request_row(3,129,cli="claude"))
        self.wait_for(lambda:sum(r["stage"]=="begin" for r in events())==3)
        rows=events();starts={r["ordinal"]:r["at"] for r in rows if r["stage"]=="begin"}
        first_end=next(r["at"] for r in rows if r["stage"]=="end" and r["ordinal"]==1)
        self.assertLess(first_end,min(starts[2],starts[3]))
        self.assertEqual({r["ordinal"] for r in rows if r["stage"]=="end"},{1})
        release.touch();self.wait_for(lambda:len(self.states("finished"))==3);self.stop_server(proc,out)
        ends={r["ordinal"]:r["at"] for r in events() if r["stage"]=="end"}
        self.assertLess(max(starts[2],starts[3]),min(ends[2],ends[3]))
        records=self.states();prepared=[r for r in records if r["state"]=="prepared"]
        self.assertEqual([r["issue"] for r in prepared],[f"{REPO}#{n}" for n in (148,18,129)])
        self.assertEqual(prepared[0]["exclusive_with"],[18,129])
        first_end=next(i for i,r in enumerate(records) if r["state"]=="finished" and r["request_id"]==first["request_id"])
        for follower in prepared[1:]:self.assertGreater(records.index(follower),first_end)
        self.assertEqual(self.output(out).count("Work result: PARTIAL"),3)
        self.assertTrue(all(r["runner_exit"]==0 for r in self.states("finished")))

    def test_new_exclusion_waits_for_active_issue_but_notify_bypasses_it(self):
        proc,out=self.start_server("--max-running","2")
        first=server_request_row(1,18,cli="claude");self.submit(first)
        self.wait_for(lambda:(self.base/"active").exists())
        follower=server_request_row(2,148,exclusive_with=[18]);self.submit(follower)
        body="排他待機中の追加指示"
        self.data(lambda row:row.update(bodies={"18":body}))
        notice=server_request_row(3,18,action="notify",target_request_id=first["request_id"],body_sha256=hashlib.sha256(body.encode()).hexdigest())
        del notice["cli"];del notice["mode"];self.submit(notice)
        self.wait_for(lambda:len(self.states("finished"))==3);self.stop_server(proc,out)
        records=self.states()
        finished=lambda rid:next(i for i,r in enumerate(records) if r["state"]=="finished" and r["request_id"]==rid)
        second_start=next(i for i,r in enumerate(records) if r["state"]=="prepared" and r["request_id"]==follower["request_id"])
        self.assertLess(finished(notice["request_id"]),finished(first["request_id"]))
        self.assertGreater(second_start,finished(first["request_id"]))
        self.assertIn(records[finished(notice["request_id"])]["notification"],("received","ack"))

    def test_unconfirmed_exclusion_survives_restart_until_manual_resolution(self):
        self.data(lambda row:row.update(lost_prepared=True))
        proc,out=self.start_server();first=server_request_row(1,148,exclusive_with=[18,129]);self.submit(first)
        self.wait_for(lambda:len(self.states("prepared"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("prepared")[0]["exclusive_with"],[18,129])
        self.assertFalse(any(r["tool"] in ("codex","claude") for r in self.calls()))
        self.data(lambda row:row.update(lost_prepared=False))
        proc,out=self.start_server();self.submit(server_request_row(2,18),identifier=2000)
        self.wait_for(lambda:"previous execution UNKNOWN" in self.output(out))
        self.submit(server_request_row(3,99,exclusive_with=[148]),identifier=2001)
        self.wait_for(lambda:self.output(out).count("previous execution UNKNOWN")==2)
        self.assertIn(f"{REPO}#148; request "+first["request_id"],self.output(out))
        self.assertFalse(any(r["tool"] in ("codex","claude") for r in self.calls()))
        resolution=dict(schema_version=1,request_id=first["request_id"],issue=first["issue"],state="resolved")
        self.data(lambda row:row["comments"].append(server_comment(resolution,2002,state=True)))
        fresh=server_request_row(4,18,cli="claude");self.submit(fresh,identifier=2003)
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[first["request_id"],fresh["request_id"]])
        self.assertEqual([r["tool"] for r in self.calls() if r["tool"] in ("codex","claude")],["claude"])

    def test_two_slots_fifo_and_same_issue_serialization(self):
        proc,out=self.start_server("--max-running","2")
        for identifier,number in ((1,1),(2,2),(3,1),(4,3)):self.submit(server_request_row(identifier,number))
        self.wait_for(lambda:len(self.states("prepared"))>=2)
        self.assertEqual([r["issue"] for r in self.states("prepared")[:2]],[f"{REPO}#1",f"{REPO}#2"])
        self.wait_for(lambda:len(self.states("finished"))==4,timeout=15)
        self.stop_server(proc,out)
        records=self.states();starts=[r["request_id"] for r in records if r["state"]=="prepared"]
        self.assertEqual(starts,[server_request_row(n)["request_id"] for n in range(1,5)])
        end=next(i for i,r in enumerate(records) if r["state"]=="finished" and r["request_id"]==starts[0])
        again=next(i for i,r in enumerate(records) if r["state"]=="prepared" and r["request_id"]==starts[2])
        self.assertLess(end,again)

    def test_three_slots_keep_independent_cli_results(self):
        proc,out=self.start_server("--max-running","3")
        for number in (1,2,3):self.submit(server_request_row(number,number,cli="claude" if number==2 else "codex"))
        self.wait_for(lambda:len(self.states("prepared"))==3)
        self.assertLess(len(self.states("finished")),3)
        self.wait_for(lambda:len(self.states("finished"))==3);self.stop_server(proc,out)
        self.assertTrue(all(r["runner_exit"]==0 for r in self.states("finished")))
        self.assertEqual(len([r for r in self.data()["comments"] if "CLI execution report" in r["body"]]),3)

    def test_actual_body_sha_mismatch_never_starts_native_cli(self):
        proc,out=self.start_server();self.submit(server_request_row(body_sha256="a"*64))
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("finished")[0]["runner_exit"],2)
        self.assertIn("SHA-256 mismatch",self.output(out));self.assertFalse((self.base/"active").exists())
        self.assertFalse(any("CLI execution report" in r["body"] for r in self.data()["comments"]))

    def test_prepared_readback_failure_and_unknown_restart_never_launch(self):
        self.data(lambda d:d.update(bad_prepared_readback=True))
        proc,out=self.start_server();req=server_request_row();self.submit(req)
        self.wait_for(lambda:bool(self.states("prepared")));time.sleep(.3);self.stop_server(proc,out)
        self.assertFalse((self.base/"active").exists())
        self.data(lambda d:d.update(bad_prepared_readback=False))
        proc,out=self.start_server();self.submit(server_request_row(2))
        self.wait_for(lambda:"previous execution UNKNOWN" in self.output(out));self.stop_server(proc,out)
        self.assertEqual(len(self.states("prepared")),1)

    def test_lost_prepared_receipt_never_reposts_or_starts(self):
        self.data(lambda d:d.update(lost_prepared=True))
        proc,out=self.start_server();self.submit(server_request_row())
        self.wait_for(lambda:bool(self.states("prepared")));time.sleep(.3);self.stop_server(proc,out)
        self.assertEqual(len(self.states("prepared")),1);self.assertFalse((self.base/"active").exists())

    def test_bootstrap_pending_request_and_new_requests_ignore_duplicate_comments(self):
        self.submit(server_request_row(1),created="2026-12-08T00:00:00Z")
        proc,out=self.start_server()
        self.submit(server_request_row(1),identifier=20)
        self.submit(server_request_row(2),identifier=21)
        self.submit(server_request_row(2),identifier=22)
        self.wait_for(lambda:len(self.states("finished"))==2);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[server_request_row(n)["request_id"] for n in (1,2)])

    def test_bootstrap_pending_update_cancel_and_finished_history_never_reexecute(self):
        first=server_request_row(1,185,body_sha256="a"*64)
        second=server_request_row(2,62,action="resume",session_id=SID)
        update=management_request(3,first,body_sha256=hashlib.sha256("合成指示".encode()).hexdigest())
        cancel=management_request(4,second,action="cancel")
        for n,row in enumerate((first,second,update,cancel),1):
            self.submit(row,n,created="2026-12-08T00:00:00Z")
        proc,out=self.start_server("--max-running","2")
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual([r["request_id"] for r in self.states("prepared")],[update["request_id"]])
        self.assertEqual(len(self.states("updated")),1);self.assertEqual(len(self.states("cancelled")),1)
        proc,out=self.start_server();time.sleep(.4);self.stop_server(proc,out)
        self.assertEqual(len(self.states("finished")),1)
        self.assertEqual(len([r for r in self.calls() if r["tool"] in ("codex","claude")]),1)

    def test_closed_pr_excluded_foreign_and_normal_comments(self):
        self.data(lambda d:d.update(states={"1":"closed"},prs=[2]))
        proc,out=self.start_server("--exclude-issue","3")
        self.submit(server_request_row(1,1));self.submit(server_request_row(2,2));self.submit(server_request_row(3,3))
        self.submit(server_request_row(4,4),author=8)
        self.data(lambda d:d["comments"].append({**server_comment(server_request_row(5,5),5),"body":"normal report"}))
        self.submit(server_request_row(6,6))
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("prepared")[0]["issue"],f"{REPO}#6")

    def test_ctrl_c_drains_workers_and_never_starts_waiting(self):
        proc,out=self.start_server()
        self.submit(server_request_row(1,1));self.submit(server_request_row(2,2))
        self.wait_for(lambda:(self.base/"active").exists())
        self.stop_server(proc,out)
        self.assertEqual(len(self.states("prepared")),1);self.assertEqual(self.states("finished")[0]["runner_exit"],0)
        self.assertIn("waiting for running Runners",self.output(out))

    def test_stop_targets_only_managed_runner_and_sibling_completes(self):
        self.control(completion_delay=4)
        proc,out=self.start_server('--max-running','2')
        first=server_request_row(1,1);other=server_request_row(2,2,cli='claude')
        self.submit(first);self.submit(other)
        self.wait_for(lambda:len(self.launches())==2)
        command=dict(schema_version=1,request_id=server_request_row(3)['request_id'],issue=first['issue'],
                     action='stop',target_request_id=first['request_id'])
        self.submit(command)
        self.wait_for(lambda:len([r for r in self.states('finished') if 'runner_exit' in r])==2)
        self.stop_server(proc,out)
        states={r['request_id']:r for r in self.states('finished')}
        self.assertEqual(states[command['request_id']]['stop'],'signal_sent')
        self.assertEqual(states[first['request_id']]['runner_exit'],130)
        self.assertEqual(states[first['request_id']]['end_reason'],'stopped')
        self.assertEqual(states[other['request_id']]['runner_exit'],0)
        self.assertEqual(states[other['request_id']]['end_reason'],'completed')
        self.assertEqual(len(self.launches()),2)

    def test_dependency_launches_only_after_verified_report_and_restores_without_replay(self):
        first=server_request_row(1,1)
        dependent=server_request_row(2,2,cli='claude',depends_on=[dict(issue=1,request_id=first['request_id'],
                         instruction_revision=first['body_sha256'],results=['PASS'])])
        before=set(self.root.rglob('*'))
        proc,out=self.start_server('--max-running','2','--queue-policy','ready-fifo')
        self.submit(first);self.submit(dependent)
        self.wait_for(lambda:len(self.states('finished'))==2);self.stop_server(proc,out)
        comments=self.data()['comments']
        endings=self.states('finished');self.assertEqual(len(self.launches()),2)
        for end in endings:
            self.assertEqual(end['end_reason'],'completed');self.assertEqual(end['instruction_revision'],first['body_sha256'])
            report=next(r for r in comments if r['id']==end['report_comment_id'])
            self.assertEqual(end['report_sha256'],hashlib.sha256(report['body'].encode()).hexdigest())
        prepared=self.states('prepared');self.assertEqual(prepared[1]['depends_on'],dependent['depends_on'])
        first_end=next(r['id'] for r in comments if r['body'].startswith(ISSUE.STATE_PREFIX) and
                       ISSUE.server_json(r['body'],ISSUE.STATE_PREFIX)==endings[0])
        second_prepare=next(r['id'] for r in comments if r['body'].startswith(ISSUE.STATE_PREFIX) and
                            ISSUE.server_json(r['body'],ISSUE.STATE_PREFIX)==prepared[1])
        self.assertLess(first_end,second_prepare)
        proc,out=self.start_server();time.sleep(.3);self.stop_server(proc,out)
        self.assertEqual(len(self.launches()),2);self.assertEqual(set(self.root.rglob('*')),before)

    def test_dependency_result_skips_without_cli_and_revision_mismatch_can_be_updated(self):
        self.control(final='合成報告\nISSUE_REPORT: '+json.dumps({**REPORT,'result':'PARTIAL'}))
        first=server_request_row(1,1)
        condition=dict(issue=1,request_id=first['request_id'],instruction_revision=first['body_sha256'],results=['PASS'])
        skipped=server_request_row(2,2,depends_on=[condition])
        blocked=server_request_row(3,3,depends_on=[{**condition,'instruction_revision':'a'*64}])
        proc,out=self.start_server('--max-running','2')
        self.submit(first);self.submit(skipped);self.submit(blocked)
        self.wait_for(lambda:len(self.states('skipped'))==1)
        self.assertEqual(len(self.launches()),1)
        replacement=management_request(4,blocked,depends_on=[])
        self.submit(replacement)
        self.wait_for(lambda:len(self.states('finished'))==2);self.stop_server(proc,out)
        self.assertEqual(self.states('skipped')[0]['request_id'],skipped['request_id'])
        self.assertEqual(self.states('finished')[-1]['request_id'],replacement['request_id'])
        self.assertEqual(len(self.launches()),2)
        proc,out=self.start_server();time.sleep(.3);self.stop_server(proc,out)
        self.assertEqual(len(self.states('skipped')),1);self.assertEqual(len(self.launches()),2)

    def test_second_interrupt_uses_existing_runner_cleanup(self):
        proc,out=self.start_server();self.submit(server_request_row())
        self.wait_for(lambda:(self.base/"active").exists())
        proc.send_signal(signal.SIGINT)
        self.wait_for(lambda:"new requests disabled" in self.output(out))
        proc.send_signal(signal.SIGINT);proc.wait(timeout=10)
        self.assertEqual(proc.returncode,0,self.output(out))
        self.assertEqual(self.states("finished")[0]["runner_exit"],130)
        self.assertIn("cooperative termination requested",self.output(out))

    def test_server_lock_and_workspace_mismatch(self):
        proc,out=self.start_server()
        duplicate,log=self.start_server()
        self.assertNotEqual(duplicate.poll(),None);self.assertIn("already owns",self.output(log))
        self.stop_server(proc,out)
        with self.assertRaises(ISSUE.Refused): ISSUE.workspace(self.root,"other/repo")

    def test_report_unknown_is_not_retried_or_called_work_failure(self):
        self.data(lambda d:d.update(report_lost=True))
        proc,out=self.start_server();self.submit(server_request_row())
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(self.states("finished")[0]["runner_exit"],3)
        self.assertEqual(len([r for r in self.data()["comments"] if "CLI execution report" in r["body"]]),1)
        self.assertIn("Work result: PASS",self.output(out));self.assertIn("outcome unknown",self.output(out))

    def test_no_persistent_runner_files_and_manual_return(self):
        before=set(self.root.rglob("*"));proc,out=self.start_server();self.submit(server_request_row())
        self.wait_for(lambda:len(self.states("finished"))==1);self.stop_server(proc,out)
        self.assertEqual(set(self.root.rglob("*")),before)
        result=subprocess.run([sys.executable,"-B",str(SCRIPT),"2","--cli","claude"],cwd=self.root,env=self.env,
                              capture_output=True,text=True,timeout=8)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertNotIn("Runner request:",result.stdout)

    def test_public_server_entrypoint_obeys_minimum_interval_and_stops(self):
        for identifier,interval in enumerate((None,30),1):
            with self.subTest(interval=interval):
                self.data(lambda row:row.update(comments=[]))
                output=tempfile.TemporaryFile();self.addCleanup(output.close)
                args=[sys.executable,"-B",str(SCRIPT),"--server","--repo",REPO]
                if interval is not None:args.extend(("--poll-interval",str(interval)))
                proc=subprocess.Popen(args,cwd=self.root,env=self.env,stdout=output,stderr=subprocess.STDOUT)
                self.processes.append(proc)
                self.wait_for(lambda:"Started: server" in self.output(output))
                self.assertIn(f"interval {60 if interval is None else interval}s",self.output(output))
                self.submit(server_request_row(identifier));time.sleep(.3)
                self.assertEqual(self.states(),[])
                self.stop_server(proc,output)
                self.assertNotIn('Final events:',self.output(output))
        before=len(self.calls())
        rejected=subprocess.run([sys.executable,"-B",str(SCRIPT),"--server","--repo",REPO,"--poll-interval","29"],
                                cwd=self.root,env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(rejected.returncode,2,rejected.stdout+rejected.stderr)
        self.assertIn("at least 30 seconds",rejected.stdout)
        self.assertEqual(len(self.calls()),before)
        wrong=subprocess.run([sys.executable,"-B",str(SCRIPT),"--server","--repo","other/repo"],
                             cwd=self.root,env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(wrong.returncode,3);self.assertIn("Git origin",wrong.stdout);self.assertNotIn("Traceback",wrong.stderr)

    def test_abnormal_server_exit_leaves_unknown_not_a_replay(self):
        proc,out=self.start_server();self.submit(server_request_row())
        self.wait_for(lambda:(self.base/"active").exists())
        # 当回の隔離サーバが所有する子だけを捕捉し、強制終了後の試験後片付けに使う。
        children=Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()
        owned=[]
        for value in children:
            pid=int(value)
            try:
                args=Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                if str(SCRIPT).encode() in args:owned.append(pid)
            except FileNotFoundError:pass
        self.assertTrue(owned)
        watches=[]
        for pid in owned:
            try:watches.append(os.pidfd_open(pid))
            except ProcessLookupError:pass
        proc.kill();proc.wait(timeout=5)
        for pid in owned:
            try:os.kill(pid,signal.SIGTERM)
            except ProcessLookupError:pass
        try:
            import select
            ready,_,_=select.select(watches,[],[],8)
            self.assertEqual(len(ready),len(watches))
        finally:
            for descriptor in watches:os.close(descriptor)
        new,log=self.start_server();self.submit(server_request_row(2),identifier=2000)
        self.wait_for(lambda:"previous execution UNKNOWN" in self.output(log));self.stop_server(new,log)
        self.assertEqual(len(self.states("prepared")),1)


class RateLimitObservations(unittest.TestCase):
    """表示抑制とは独立した最新観測と、共有枠の取得範囲を確認する。"""
    @staticmethod
    def snapshot(cli="codex"):
        return dict(cli=cli, windows=[dict(bucket="codex" if cli=="codex" else "claude",
                    window="primary" if cli=="codex" else "five_hour", window_minutes=300,
                    used_percent=30, remaining_percent=70, resets_at=2000000000, observed_at=1900000000,
                    source="account/rateLimits/updated" if cli=="codex" else "rate_limit_event")])

    @staticmethod
    def observe(item, cli, info, at=1900000000):
        with redirect_stdout(io.StringIO()) as output, mock.patch.object(ISSUE.time,"time",return_value=at):
            ISSUE.display_rate_limits(item,cli,info,issue=REPO+"#1")
        return output.getvalue()

    def test_codex_buckets_and_windows_are_independent_and_sorted(self):
        item={}
        self.observe(item,"codex",dict(limitId="other",primary=dict(usedPercent=5,windowDurationMins=300)))
        self.observe(item,"codex",dict(limitId="codex",primary=dict(usedPercent=30,windowDurationMins=300,resetsAt=2000000000),
                                     secondary=dict(usedPercent=90,windowDurationMins=10080,resetsAt=2000100000)))
        value=ISSUE.rate_limits_record(item,"codex")
        self.assertTrue(ISSUE.valid_rate_limits(value))
        self.assertEqual([(r['bucket'],r['window']) for r in value['windows']],
                         [('codex','primary'),('codex','secondary'),('other','primary')])
        self.assertEqual(value['windows'][0],self.snapshot()['windows'][0])
        self.assertEqual(value['windows'][1]['remaining_percent'],10)

    def test_same_display_band_still_updates_observation_and_preserves_other_times(self):
        item={};info=dict(limitId="codex",primary=dict(usedPercent=30,windowDurationMins=300,resetsAt=2000000000),
                         secondary=dict(usedPercent=40,windowDurationMins=10080,resetsAt=2000100000))
        first=self.observe(item,"codex",info,at=1900000000)
        text=self.observe(item,"codex",dict(limitId="codex",primary=dict(usedPercent=35,windowDurationMins=300,resetsAt=2000000000)),at=1900000100)
        self.assertEqual(first.count('Usage:'),2);self.assertEqual(text,'')
        primary,secondary=ISSUE.rate_limits_record(item,"codex")['windows']
        self.assertEqual((primary['used_percent'],primary['remaining_percent'],primary['observed_at']),(35,65,1900000100))
        self.assertEqual(secondary['observed_at'],1900000000)

    def test_partial_new_observation_never_borrows_previous_reset_or_duration(self):
        item={};self.observe(item,"codex",dict(limitId="codex",primary=dict(usedPercent=30,windowDurationMins=300,resetsAt=2000000000)))
        self.observe(item,"codex",dict(limitId="codex",primary=dict(usedPercent=35)),at=1900000100)
        row=ISSUE.rate_limits_record(item,"codex")['windows'][0]
        self.assertIsNone(row['resets_at']);self.assertIsNone(row['window_minutes'])
        self.assertEqual(row['observed_at'],1900000100)
        self.assertIsNone(ISSUE.rate_limits_record({},"codex"))

    def test_percentage_zero_hundred_overage_and_invalid_values(self):
        for cli in ('codex','claude'):
            for native,expected in ((0,0),(1,100 if cli=='claude' else 1),(100,10000 if cli=='claude' else 100),
                                    (130,13000 if cli=='claude' else 130),(None,None),(True,None),('30',None),
                                    (float('nan'),None),(float('inf'),None),(-1,None),(10**400,None)):
                with self.subTest(cli=cli,type=type(native).__name__):
                    info=(dict(limitId='codex',primary=dict(usedPercent=native)) if cli=='codex' else
                          dict(rateLimitType='five_hour',utilization=native))
                    item={};self.observe(item,cli,info)
                    row=ISSUE.rate_limits_record(item,cli)['windows'][0]
                    self.assertEqual(row['used_percent'],expected)
                    self.assertEqual(row['remaining_percent'],None if expected is None else max(0,100-expected))

    def test_missing_invalid_and_past_reset_times_do_not_imply_recovery(self):
        for reset in (None,False,0,-1,'2000000000',float('nan'),float('inf'),10**300,1000000000):
            item={};self.observe(item,'codex',dict(limitId='codex',primary=dict(usedPercent=110,resetsAt=reset)))
            row=ISSUE.rate_limits_record(item,'codex')['windows'][0]
            self.assertEqual(row['resets_at'],1000000000 if reset==1000000000 else None)
            self.assertEqual(row['remaining_percent'],0)
        for minutes in (None,True,0,-1,300.5,'300',float('inf'),10**400):
            item={};self.observe(item,'codex',dict(limitId='codex',primary=dict(usedPercent=30,windowDurationMins=minutes)))
            self.assertIsNone(ISSUE.rate_limits_record(item,'codex')['windows'][0]['window_minutes'])

    def test_claude_top_level_and_all_observed_unified_windows(self):
        for key in ('five_hour','seven_day','seven_day_opus','seven_day_sonnet','seven_day_overage_included'):
            for unified in (False,True):
                info=(dict(unifiedWindows={key:dict(utilization=.25,resetsAt=2000000000)}) if unified else
                      dict(rateLimitType=key,utilization=.25,resetsAt=2000000000))
                item={};self.observe(item,'claude',info)
                value=ISSUE.rate_limits_record(item,'claude');self.assertTrue(ISSUE.valid_rate_limits(value))
                self.assertEqual(len(value['windows']),1);row=value['windows'][0]
                self.assertEqual((row['bucket'],row['window'],row['used_percent'],row['remaining_percent']),('claude',key,25,75))
                self.assertEqual(row['window_minutes'],300 if key=='five_hour' else 10080)

    def test_unified_snapshot_precedes_top_level_without_field_merging(self):
        item={};self.observe(item,'claude',dict(rateLimitType='five_hour',utilization=.9,resetsAt=2000000000,
                 unifiedWindows=dict(five_hour=dict(utilization=.24),seven_day=dict(utilization=.13,resetsAt=2000100000))))
        rows=ISSUE.rate_limits_record(item,'claude')['windows']
        self.assertEqual([row['window'] for row in rows],['five_hour','seven_day'])
        self.assertEqual(rows[0]['remaining_percent'],76);self.assertIsNone(rows[0]['resets_at'])
        self.assertEqual(rows[1]['remaining_percent'],87)

    def test_unreported_and_unsafe_identifiers_never_create_public_metadata(self):
        for bucket in (None,'',SECRET_VALUES[0],'fixture@example.invalid','invalid\x1b',False,[]):
            item={};self.observe(item,'codex',dict(limitId=bucket,primary=dict(usedPercent=30)))
            self.assertIsNone(ISSUE.rate_limits_record(item,'codex'))
        for info in (None,{},dict(rateLimitType='future_window',utilization=.5),dict(unifiedWindows={'future_window':{}})):
            item={};self.observe(item,'claude',info);self.assertIsNone(ISSUE.rate_limits_record(item,'claude'))
        item={};self.observe(item,'codex',dict(limitId='codex',primary=dict(usedPercent=30),accountId=SID,email='private@example.invalid',credits=SECRET_VALUES[0]))
        text=json.dumps(ISSUE.rate_limits_record(item,'codex'))
        for forbidden in (SID,'private@example.invalid',SECRET_VALUES[0],'accountId','credits'):self.assertNotIn(forbidden,text)

    def test_snapshot_capacity_is_bounded_without_changing_display(self):
        item={}
        with mock.patch.object(ISSUE,'SERVER_EVENT_BYTE_LIMIT',600):
            for i in range(5):self.observe(item,'codex',dict(limitId='bucket'+str(i),primary=dict(usedPercent=30)))
            self.assertTrue(item['rate_limit_hidden']);self.assertEqual(item['rate_limit_observations'],{})
            self.assertIsNone(ISSUE.rate_limits_record(item,'codex'))
            self.assertIn('Usage:',self.observe(item,'codex',dict(limitId='last',primary=dict(usedPercent=90))))

    def test_claude_only_confirmed_parent_session_is_recorded(self):
        options=SimpleNamespace(cli='claude',resume=None)
        quota=dict(type='rate_limit_event',rate_limit_info=dict(rateLimitType='five_hour',utilization=.3))
        for item,event in ((dict(session_id=SID),quota),({},dict(quota,session_id=SID))):
            with redirect_stdout(io.StringIO()):ISSUE.handle_event(item,event,options)
            self.assertIsNone(ISSUE.rate_limits_record(item,'claude'))
        item=dict(session_id=SID)
        with redirect_stdout(io.StringIO()):ISSUE.handle_event(item,dict(quota,session_id=SID),options)
        self.assertIsNotNone(ISSUE.rate_limits_record(item,'claude'))
        previous=ISSUE.rate_limits_record(item,'claude')
        with self.assertRaises(ISSUE.Refused):ISSUE.handle_event(item,dict(quota,session_id=OTHER),options)
        self.assertEqual(ISSUE.rate_limits_record(item,'claude'),previous)
        normalized='abcdefab-abcd-4abc-8abc-abcdefabcdef';item=dict(session_id=normalized)
        with redirect_stdout(io.StringIO()):ISSUE.handle_event(item,dict(quota,session_id=normalized.upper()),options)
        self.assertIsNotNone(ISSUE.rate_limits_record(item,'claude'))


class RateLimitState(unittest.TestCase):
    """付加情報と終端を分離し、記録・読戻し・再起動の一回性を確認する。"""
    server=ExecutionEndRecords.server
    collect=ExecutionEndRecords.collect

    def ended(self, **extra):
        return dict(event='ended',at=1,time='2026-12-17 12:00',work='PASS',cli='PASS',posting='SUCCESS',
                    launched=True,valid=True,exit=0,usage=ISSUE.unavailable_usage('codex'),**extra)

    def test_publish_options_are_server_only_exclusive_and_on_by_default(self):
        self.assertTrue(ISSUE.parse_args(['--server','--repo',REPO]).publish_rate_limits)
        self.assertTrue(ISSUE.parse_args(['--server','--repo',REPO,'--publish-rate-limits']).publish_rate_limits)
        self.assertFalse(ISSUE.parse_args(['--server','--repo',REPO,'--no-publish-rate-limits']).publish_rate_limits)
        for args in (['1','--publish-rate-limits'],['--publish-rate-limits'],['1','--no-publish-rate-limits'],
                     ['--no-publish-rate-limits'],['--server','--repo',REPO,'--publish-rate-limits','--no-publish-rate-limits']):
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)

    def test_documented_single_line_states_match_both_cli_structures(self):
        section=SCRIPT.with_name('README.md').read_text().split('### 9.5 ',1)[1].split('### 9.6 ',1)[0]
        examples=re.findall(r'^ISSUE_RUNNER_STATE: (\{[^\n]+\})$',section,re.M)
        self.assertEqual(len(examples),2)
        for raw in examples:
            row=json.loads(raw);self.assertEqual(row['schema_version'],1)
            self.assertTrue(ISSUE.valid_rate_limits(row['rate_limits']))
            self.assertTrue(ISSUE.valid_usage(row['usage']))
        self.assertEqual({json.loads(raw)['rate_limits']['cli'] for raw in examples},{'codex','claude'})

    def test_internal_metadata_and_publish_option_do_not_change_usage_or_exit(self):
        for publish,code in ((False,0),(True,0),(True,3)):
            server=self.server();server.options.publish_rate_limits=publish
            rid,worker=next(iter(server.running.items()));worker.update(event_buffer=b'',started=True)
            limits=RateLimitObservations.snapshot();row=self.ended(rate_limits=limits)
            if code:
                row.update(exit=code,work='UNKNOWN',cli='USAGE_LIMIT',posting='NOT_POSTED')
            worker['proc'].poll.return_value=code
            server.display_events(worker,json.dumps(row).encode()+b'\n')
            saved=[]
            with mock.patch.object(server.api,'record',side_effect=lambda value,**kw:saved.append(value)):self.collect(server)
            self.assertEqual(saved[0]['runner_exit'],code);self.assertEqual(saved[0]['usage'],row['usage'])
            self.assertEqual('rate_limits' in saved[0],publish)
            if publish:self.assertEqual(saved[0]['rate_limits'],limits)
            self.assertIn(rid,server.index.ended)

    def test_invalid_foreign_and_future_metadata_never_discard_confirmed_end(self):
        bad=RateLimitObservations.snapshot();bad['windows'][0]['source']=SECRET_VALUES[0]
        for limits in (None,{},bad,RateLimitObservations.snapshot('claude'),{'cli':'future','windows':[]}):
            server=self.server();server.options.publish_rate_limits=True
            _,worker=next(iter(server.running.items()));worker.update(event_buffer=b'',started=True)
            server.display_events(worker,json.dumps(self.ended(rate_limits=limits)).encode()+b'\n')
            self.assertFalse(worker['event_invalid']);self.assertNotIn('rate_limits',worker['end'])
            saved=[]
            with mock.patch.object(server.api,'record',side_effect=lambda value,**kw:saved.append(value)):self.collect(server)
            self.assertEqual(saved[0]['runner_exit'],0);self.assertNotIn('rate_limits',saved[0])

    def test_duplicate_optional_metadata_cannot_overwrite_end_or_mask_core_conflict(self):
        server=self.server();_,worker=next(iter(server.running.items()));worker.update(event_buffer=b'',started=True)
        row=self.ended(rate_limits=RateLimitObservations.snapshot())
        server.display_events(worker,json.dumps(row).encode()+b'\n')
        server.display_events(worker,json.dumps(self.ended(rate_limits={'invalid':True})).encode()+b'\n')
        self.assertFalse(worker['event_invalid']);self.assertEqual(worker['end'],row)
        server.display_events(worker,json.dumps({**row,'exit':3}).encode()+b'\n')
        self.assertTrue(worker['event_invalid'])

    def test_unconfirmed_exit_or_invalid_protocol_cannot_supply_quota(self):
        for invalid,code in ((True,0),(False,3)):
            server=self.server();server.options.publish_rate_limits=True
            _,worker=next(iter(server.running.items()));worker['event_invalid']=invalid
            worker['end']=self.ended(rate_limits=RateLimitObservations.snapshot())
            worker['proc'].poll.return_value=code
            saved=[]
            with mock.patch.object(server.api,'record',side_effect=lambda value,**kw:saved.append(value)):self.collect(server)
            self.assertEqual(saved[0]['runner_exit'],code);self.assertNotIn('rate_limits',saved[0])

    def test_old_new_and_unusable_optional_history_are_terminal_without_reexecution(self):
        for limits in (None,RateLimitObservations.snapshot(),{'cli':'future'},[SECRET_VALUES[0]]):
            server=self.server();rid,worker=next(iter(server.running.items()))
            row=dict(schema_version=1,request_id=rid,issue=worker['request']['issue'],state='finished',runner_exit=0)
            if limits is not None:row['rate_limits']=limits
            server.index.ingest([server_comment(row,100,state=True)])
            self.assertIn(rid,server.index.ended)
            self.assertEqual(server.index.ingest([server_comment(row,100,state=True)]),[])
            with self.assertRaises(ValueError):server.index.state({**server.index.prepared[rid],'rate_limits':limits})

    def test_validation_rejects_nonfinite_unknown_fields_duplicates_and_unsafe_names(self):
        for name,value in (('used_percent',float('nan')),('remaining_percent',True),('observed_at',10**300),
                           ('bucket',SECRET_VALUES[0]),('source','other'),('window','arbitrary'),('extra',0)):
            row=RateLimitObservations.snapshot();row['windows'][0][name]=value
            self.assertFalse(ISSUE.valid_rate_limits(row))
        row=RateLimitObservations.snapshot();row['windows']*=2
        self.assertFalse(ISSUE.valid_rate_limits(row))
        for value in ({'cli':'other','windows':[]},dict(RateLimitObservations.snapshot(),extra=True)):
            self.assertFalse(ISSUE.valid_rate_limits(value))

    def test_post_validation_and_exact_single_line_readback(self):
        server=self.server();rid,worker=next(iter(server.running.items()))
        row=dict(schema_version=1,request_id=rid,issue=worker['request']['issue'],state='finished',runner_exit=0,
                 rate_limits=RateLimitObservations.snapshot())
        target=server.api.target;posted=[]
        def request(path,*,body=None):
            if body is not None:
                posted.append(body);return dict(id=100,html_url=reference(identifier=100)),{}
            return dict(id=100,html_url=reference(identifier=100),issue_url=f'https://api.github.com/repos/{REPO}/issues/1',body=posted[0]),{}
        with mock.patch.object(server.api,'request',side_effect=request):server.api.record(row)
        self.assertEqual(len(posted),1);self.assertNotIn('\n',posted[0])
        self.assertEqual(ISSUE.server_json(posted[0],ISSUE.STATE_PREFIX),row)
        for invalid in ({**row,'rate_limits':{'private':SECRET_VALUES[0]}},{**row,'state':'prepared'},
                        {**row,'notification':'received'},{**row,'usage':ISSUE.unavailable_usage('claude')}):
            with mock.patch.object(server.api,'request') as request,self.assertRaises(ISSUE.Refused):server.api.record(invalid)
            request.assert_not_called()

    def test_uncertain_post_preserves_snapshot_and_requires_exact_reconciliation(self):
        server=self.server();server.options.publish_rate_limits=True
        rid,worker=next(iter(server.running.items()));limits=RateLimitObservations.snapshot()
        worker['end']=dict(exit=0,usage=ISSUE.unavailable_usage('codex'),rate_limits=limits)
        saved=[]
        def lost(row,*,progress):saved.append(row);progress['phase']='readback';raise ISSUE.Refused('readback lost')
        with mock.patch.object(server.api,'record',side_effect=lost) as post:
            self.collect(server);expected=saved[0]
            different=json.loads(json.dumps(expected));different['rate_limits']['windows'][0]['observed_at']+=1
            with mock.patch.object(server.api,'comments',return_value=([server_comment(different,100,state=True)],0)):
                server.pending_ends[rid]['check_at']=0;self.collect(server)
            self.assertIn(rid,server.pending_ends)
            with mock.patch.object(server.api,'comments',return_value=([server_comment(expected,100,state=True)],0)):
                server.pending_ends[rid]['check_at']=0;self.collect(server)
            self.assertEqual(post.call_count,1)
        self.assertNotIn(rid,server.pending_ends);self.assertEqual(expected['rate_limits'],limits)

    def test_capacity_omits_quota_before_usage_and_preserves_complete_native_data(self):
        item=dict(work_result='PASS',posting='SUCCESS',execution_result='PASS',launch_started=True)
        ISSUE.collect_token_usage(item,'codex',TokenUsage().codex(extension='x'*3000))
        RateLimitObservations.observe(item,'codex',dict(limitId='codex',primary=dict(usedPercent=30)))
        usage=ISSUE.usage_record(item,'codex')
        with tempfile.TemporaryFile() as stream:
            with mock.patch.object(ISSUE,'SERVER_EVENT_BYTE_LIMIT',len(json.dumps(usage).encode())+400):
                ISSUE.server_display_event(SimpleNamespace(server_event_fd=os.dup(stream.fileno()),cli='codex'),'ended',item,0)
            stream.seek(0);raw=stream.read();row=json.loads(raw)
        self.assertNotIn('rate_limits',row);self.assertEqual(row['usage'],usage);self.assertEqual(row['exit'],0)
        self.assertEqual(raw.count(b'\n'),1)


class RateLimitExecution(Fixture):
    """既存の合成CLIを通し、利用枠の取得有無と報告原文を確認する。"""
    capture_usage=True
    start_updates=Updates.start_updates
    finish_updates=Updates.finish_updates

    def end(self):
        self.usage_channel.seek(0)
        return [json.loads(line) for line in self.usage_channel.read().splitlines() if json.loads(line)['event']=='ended'][0]

    def check_update_route(self,cli):
        self.control(quota_events=True)
        proc,output=self.start_updates(cli);text=self.finish_updates(proc,output)
        row=self.end();self.assertEqual(row['exit'],0);self.assertTrue(ISSUE.valid_rate_limits(row['rate_limits']))
        windows=row['rate_limits']['windows'];self.assertEqual(len(windows),2)
        self.assertEqual(windows[0]['remaining_percent'],0)
        self.assertIn('Work result: PASS',text)
        self.assertNotIn('rate_limits',(self.base/'posted.txt').read_text())

    def test_codex_updates_deliver_latest_quota_once_without_changing_report(self):
        self.check_update_route('codex')

    def test_claude_updates_deliver_latest_quota_once_without_changing_report(self):
        self.check_update_route('claude')

    def test_codex_native_and_last_cannot_invent_quota(self):
        for args in ((),('--last',)):
            self.control();self.invoke('1',*args)
            self.assertNotIn('rate_limits',self.end())

    def test_claude_native_preserves_parent_scope_and_original_publication(self):
        event=dict(type='rate_limit_event',session_id=SID,rate_limit_info=dict(rateLimitType='seven_day_opus',utilization=.25,resetsAt=2000000000))
        self.control(events=[event]);self.invoke('1','--cli','claude')
        row=self.end()['rate_limits']['windows'][0]
        self.assertEqual((row['window'],row['used_percent'],row['remaining_percent']),('seven_day_opus',25,75))
        self.assertEqual(len(self.posts()),1);self.assertNotIn('rate_limits',(self.base/'posted.txt').read_text())


class DependencyContracts(unittest.TestCase):
    """明示した実行・指示版・原報告だけで依存を判定する。"""
    def scenario(self,result='PASS',reason='completed',evidence=True):
        first=server_request_row(1,1)
        condition=dict(issue=1,request_id=first['request_id'],instruction_revision=first['body_sha256'],results=['PASS'])
        following=server_request_row(2,2,depends_on=[condition])
        prepared=dict(schema_version=1,request_id=first['request_id'],issue=first['issue'],state='prepared',action='start',body_sha256=first['body_sha256'])
        body=f"Codex CLI execution report (Issue #1)\n- Issue: {REPO}#1\n- Runner request: {first['request_id']}\n\n合成報告\nISSUE_REPORT: "+json.dumps({**REPORT,'result':result})
        report=server_comment(first,12);report['body']=body
        end=dict(schema_version=1,request_id=first['request_id'],issue=first['issue'],state='finished',runner_exit=0)
        if evidence:end.update(end_reason=reason,report_comment_id=12,report_sha256=hashlib.sha256(body.encode()).hexdigest(),instruction_revision=first['body_sha256'])
        rows=[server_comment(first,1),server_comment(prepared,11,state=True),report,server_comment(end,13,state=True),server_comment(following,14)]
        index=ISSUE.ServerIndex(REPO,7)
        index.ingest([r for r in rows if r is not report])
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,'/tmp',False))
        api.comments=mock.Mock(side_effect=lambda **kw:([r for r in rows if r['issue_url'].endswith('/'+str(kw['number']))],0))
        server=ISSUE.IssueServer(SimpleNamespace(max_running=2,exclude_issue=[],poll_interval=30),api.target,api,index)
        self.addCleanup(server.selector.close)
        return server,following,rows,report,end

    def test_ready_requires_exact_record_and_report_evidence(self):
        server,request,_,_,_=self.scenario()
        self.assertEqual(server.dependency_state(request),('READY','verified'))
        self.assertEqual(server.api.comments.call_count,2)
        for result in ('PARTIAL','FAIL','未受入'):
            server,request,_,_,_=self.scenario(result=result)
            self.assertEqual(server.dependency_state(request)[0],'SKIPPED')
            request['depends_on'][0]['results'].append(result)
            self.assertEqual(server.dependency_state(request)[0],'READY')

    def test_unknown_old_records_stopped_and_revision_mismatch_never_start(self):
        for kwargs,expected in (({'result':'UNKNOWN'},'WAITING'),({'reason':'stopped'},'BLOCKED'),
                                ({'reason':'usage_limit'},'BLOCKED'),({'evidence':False},'BLOCKED')):
            server,request,_,_,_=self.scenario(**kwargs)
            self.assertEqual(server.dependency_state(request)[0],expected)
        server,request,_,_,_=self.scenario();request['depends_on'][0]['instruction_revision']='a'*64
        self.assertEqual(server.dependency_state(request)[0],'BLOCKED')

    def test_report_body_author_edit_duplicate_missing_and_issue_are_checked(self):
        for mutation in ('body','author','edit','duplicate','missing','issue'):
            server,request,rows,report,_=self.scenario()
            if mutation=='body':report['body']+='\nchanged'
            elif mutation=='author':report['user']['id']=8
            elif mutation=='edit':report['updated_at']='2026-12-09T00:00:11Z'
            elif mutation=='duplicate':rows.append({**report,'id':99,'html_url':reference(identifier=99)})
            elif mutation=='missing':rows.remove(report)
            else:report['issue_url']=f'https://api.github.com/repos/{REPO}/issues/9'
            self.assertNotEqual(server.dependency_state(request)[0],'READY',mutation)

    def test_deleted_or_edited_prepared_and_request_are_held(self):
        for identifier in (1,11,13,14):
            for edit in (False,True):
                server,request,rows,_,_=self.scenario()
                row=next(value for value in rows if value['id']==identifier)
                if edit:row['updated_at']='2026-12-09T00:00:11Z'
                else:rows.remove(row)
                self.assertNotEqual(server.dependency_state(request)[0],'READY')

    def test_dependency_types_self_unknown_and_notify_are_refused(self):
        server,request,_,_,_=self.scenario()
        for edit in (dict(issue=True),dict(issue=9),dict(request_id=SID),dict(request_id=request['request_id']),
                     dict(instruction_revision='X'*64),dict(results=['UNKNOWN']),dict(results=[]),dict(results=[False])):
            value=json.loads(json.dumps(request));value['depends_on'][0].update(edit)
            with self.assertRaises((ValueError,TypeError)):
                parsed=ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(value),REPO,2)
                server.index.validate_dependencies(parsed)
        value=json.loads(json.dumps(request));value['depends_on']*=2
        with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(value),REPO,2)
        server.index.request_rows[SID]=server_request_row(3,1,action='notify',target_request_id=request['request_id'])
        request['depends_on'][0]['request_id']=SID
        with self.assertRaises(ValueError):server.index.validate_dependencies(request)

    def test_update_requires_explicit_complete_dependency_replacement(self):
        _,request,_,_,_=self.scenario()
        update=dict(request_id=SID,body_sha256='b'*64,exclusive_with=[])
        with self.assertRaises(ValueError):ISSUE.replacement_request(request,update)
        replacement=ISSUE.replacement_request(request,{**update,'depends_on':[]})
        self.assertEqual(replacement['depends_on'],[])
        self.assertEqual(request['depends_on'][0]['results'],['PASS'])
        original=server_request_row();self.assertNotIn('depends_on',ISSUE.replacement_request(original,update))

    def test_multiple_dependencies_are_and_and_pending_never_becomes_skipped(self):
        server,request,_,_,_=self.scenario(result='FAIL')
        pending=server_request_row(3,3);server.index.request_rows[pending['request_id']]=pending
        request['depends_on'].append(dict(issue=3,request_id=pending['request_id'],instruction_revision=pending['body_sha256'],results=['PASS','PARTIAL']))
        self.assertEqual(server.dependency_state(request)[0],'WAITING')
        request['depends_on'].reverse()
        self.assertEqual(server.dependency_state(request)[0],'WAITING')

    def test_cycles_and_state_destination_mismatch_are_refused(self):
        server,request,rows,_,_=self.scenario()
        first=server.index.request_rows[request['depends_on'][0]['request_id']]
        first['depends_on']=[dict(issue=2,request_id=request['request_id'],instruction_revision=request['body_sha256'],results=['PASS'])]
        with self.assertRaises(ValueError):server.index.validate_dependencies(request)
        state=ISSUE.server_json(rows[1]['body'],ISSUE.STATE_PREFIX)
        foreign=server_comment(state,99,state=True);foreign['issue_url']=f'https://api.github.com/repos/{REPO}/issues/9'
        foreign['html_url']=foreign['html_url'].replace('/issues/1#','/issues/9#')
        with self.assertRaises(ISSUE.Refused):ISSUE.ServerIndex(REPO,7).ingest([foreign])

    def test_skipped_cannot_terminalize_an_edited_or_missing_own_request(self):
        for edit in (False,True):
            server,request,rows,_,_=self.scenario(result='FAIL')
            own=next(r for r in rows if r['id']==14)
            if edit:own['body']+=' '
            else:rows.remove(own)
            self.assertEqual(server.dependency_state(request)[0],'WAITING')

    def test_skipped_write_uncertainty_uses_common_terminal_reconciliation(self):
        server,request,_,_,_=self.scenario(result='FAIL');server.waiting.append(request)
        with mock.patch.object(server,'eligible',return_value=True),redirect_stdout(io.StringIO()):server.dispatch()
        rid=request['request_id'];self.assertIn(rid,server.pending_ends);self.assertFalse(server.running)
        calls=[]
        def lost(row,**kw):calls.append(row);raise ISSUE.Refused('synthetic response lost')
        with mock.patch.object(server.api,'record',side_effect=lost),redirect_stdout(io.StringIO()):server.record_ends()
        expected=calls[0];self.assertEqual(expected['state'],'skipped');self.assertNotIn(rid,server.index.ended)
        server.pending_ends[rid]['check_at']=0
        server.api.comments=mock.Mock(return_value=([server_comment(expected,99,state=True)],0))
        with mock.patch.object(server.api,'record') as post,redirect_stdout(io.StringIO()):server.record_ends()
        post.assert_not_called();self.assertIn(rid,server.index.ended);self.assertNotIn(rid,server.pending_ends)

    def test_unconfirmed_dependency_is_not_fetched_on_every_output_drain(self):
        server,request,_,_,_=self.scenario(result='UNKNOWN');server.waiting.append(request)
        with redirect_stdout(io.StringIO()):server.dispatch();server.dispatch()
        self.assertEqual(server.api.comments.call_count,1)
        self.assertFalse(server.running);self.assertFalse(server.is_idle())

    def test_ready_dependency_is_cached_while_held_and_rechecked_before_launch(self):
        for blocker in ('slots','quota'):
            server,request,_,_,_=self.scenario();server.waiting.append(request);server.options.max_running=1
            if blocker=='slots':server.running[SID]=dict(request=server_request_row(9,9))
            else:server.usage_holds[SID]=dict(cli=request['cli'])
            with mock.patch.object(server,'refresh_usage_holds'),mock.patch.object(server,'eligible',return_value=False),redirect_stdout(io.StringIO()):
                server.dispatch();server.dispatch()
                self.assertEqual(server.api.comments.call_count,2,blocker)
                server.running.clear();server.usage_holds.clear();server.dispatch()
            self.assertEqual(server.api.comments.call_count,4,blocker)

    def test_invalid_or_changed_source_identity_cannot_interrupt_polling(self):
        row=server_comment(server_request_row(),1)
        invalid=server_request_row();invalid['request_id']=[]
        row['body']=ISSUE.REQUEST_PREFIX+' '+json.dumps(invalid)
        index=ISSUE.ServerIndex(REPO,7)
        with redirect_stdout(io.StringIO()):self.assertEqual(index.ingest([row]),[])
        row['body']+=' ';self.assertEqual(index.ingest([row]),[])
        self.assertFalse(index.sources)
        request=server_request_row(request_id='AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA')
        row=server_comment(request,2);index.ingest([row]);row['user']['id']=8;index.ingest([row])
        self.assertIn(request['request_id'].lower(),index.untrusted)

    def test_management_discovered_during_dependency_read_precedes_launch(self):
        server,request,rows,_,_=self.scenario()
        cancel=management_request(3,request,action='cancel');rows.append(server_comment(cancel,15))
        server.waiting.append(request)
        with mock.patch.object(server,'eligible') as eligible,mock.patch.object(server.api,'record'),redirect_stdout(io.StringIO()):
            server.dispatch();server.dispatch()
        eligible.assert_called_once_with(cancel);self.assertIn(request['request_id'],server.index.ended)


class InstructionRevisions(Fixture):
    capture_usage=True
    start_updates=Updates.start_updates
    finish_updates=Updates.finish_updates

    def end(self):
        self.usage_channel.seek(0)
        return [json.loads(row) for row in self.usage_channel.read().splitlines() if json.loads(row)['event']=='ended'][0]

    def test_initial_native_revision_and_verified_report_fingerprint_for_both_clis(self):
        for cli in ('codex','claude'):
            body='合成の指示\r\n原文'
            self.control(body=body);self.invoke('1','--cli',cli)
            value=self.end();self.assertEqual(value['end_reason'],'completed')
            self.assertEqual(value['instruction_revision'],hashlib.sha256(body.encode()).hexdigest())
            self.assertEqual(value['report_sha256'],hashlib.sha256((self.base/'posted.txt').read_bytes()).hexdigest())
            self.assertGreater(value['report_comment_id'],0)

    def check_notify(self,cli):
        self.control();proc,stream=self.start_updates(cli)
        expected=hashlib.sha256('合成指示'.encode()).hexdigest()
        for body in ('最初の追加','次の追加'):
            self.control(body=body);self.invoke('1','--notify')
            expected=hashlib.sha256(bytes.fromhex(expected)+hashlib.sha256(body.encode()).digest()).hexdigest()
        self.finish_updates(proc,stream)
        self.assertEqual(self.end()['instruction_revision'],expected)

    def test_codex_manual_notifications_update_effective_revision(self):self.check_notify('codex')
    def test_claude_manual_notifications_update_effective_revision(self):self.check_notify('claude')

    def test_ack_order_pending_and_unknown_cannot_create_an_effective_revision(self):
        body=hashlib.sha256(b'initial').hexdigest();a=hashlib.sha256(b'a').hexdigest();b=hashlib.sha256(b'b').hexdigest()
        item=dict(instruction_revision=body,instruction_inputs={'first':dict(body_sha256=a,ack=False),'second':dict(body_sha256=b,ack=False)},
                  launch_started=True,execution_result='PASS',terminal_count=1,final='original',posting='SUCCESS')
        ISSUE.instruction_ack(item,'second');self.assertEqual(item['instruction_revision'],body)
        self.assertNotIn('instruction_revision',ISSUE.end_evidence(item))
        ISSUE.instruction_ack(item,'first')
        expected=hashlib.sha256(hashlib.sha256(bytes.fromhex(body)+bytes.fromhex(a)).digest()+bytes.fromhex(b)).hexdigest()
        self.assertEqual(ISSUE.end_evidence(item)['instruction_revision'],expected)
        item['instruction_uncertain']=True;self.assertNotIn('instruction_revision',ISSUE.end_evidence(item))


class UsageHolds(unittest.TestCase):
    server=ExecutionEndRecords.server

    def scenario(self,cli='codex',used=100,reset=2000,window=None,bucket=None,reason='usage_limit'):
        server=self.server();server.running.clear()
        request=server_request_row(cli=cli);rid=request['request_id'];server.index.request_rows[rid]=request
        windows=[dict(bucket=bucket or cli,window=window or ('primary' if cli=='codex' else 'five_hour'),
                      window_minutes=300,used_percent=used,remaining_percent=None if used is None else max(0,100-used),
                      resets_at=reset,observed_at=900,source='account/rateLimits/updated' if cli=='codex' else 'rate_limit_event')]
        end=dict(schema_version=1,request_id=rid,issue=request['issue'],state='finished',runner_exit=3,
                 end_reason=reason,rate_limits=dict(cli=cli,windows=windows))
        server.index.state(end);server.options.pause_on_usage_limit=True;server.options.max_running=2;server.options.exclude_issue=[]
        return server,request,end

    def test_pause_arguments_default_off_and_require_publication(self):
        self.assertFalse(ISSUE.parse_args(['--server','--repo',REPO]).pause_on_usage_limit)
        self.assertTrue(ISSUE.parse_args(['--server','--repo',REPO,'--pause-on-usage-limit']).pause_on_usage_limit)
        for args in (['1','--pause-on-usage-limit'],['--server','--repo',REPO,'--pause-on-usage-limit','--no-publish-rate-limits']):
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)

    def test_only_confirmed_parent_shared_depletion_with_reset_holds(self):
        for cli in ('codex','claude'):
            server,request,_=self.scenario(cli)
            with mock.patch.object(ISSUE.time,'time',return_value=1000):server.refresh_usage_holds()
            self.assertEqual(server.usage_holds[request['request_id']]['cli'],cli)
            server.options.pause_on_usage_limit=False;server.refresh_usage_holds();self.assertFalse(server.usage_holds)
        for kwargs in (dict(used=99),dict(used=None),dict(reset=None),dict(reason='cli_error'),dict(reason='completed'),
                       dict(bucket='model-specific'),dict(cli='claude',window='seven_day_opus'),dict(cli='claude',window='seven_day_sonnet')):
            server,_,_=self.scenario(**kwargs)
            with mock.patch.object(ISSUE.time,'time',return_value=1000),redirect_stdout(io.StringIO()):server.refresh_usage_holds()
            self.assertFalse(server.usage_holds,kwargs)

    def test_all_windows_and_sources_remain_independent_until_reset_or_release(self):
        server,request,end=self.scenario();windows=end['rate_limits']['windows']
        windows.append({**windows[0],'window':'secondary','window_minutes':10080,'resets_at':3000})
        with mock.patch.object(ISSUE.time,'time',return_value=1000):server.refresh_usage_holds()
        self.assertEqual(len(server.usage_holds[request['request_id']]['windows']),2)
        with mock.patch.object(ISSUE.time,'time',return_value=2000):server.refresh_usage_holds()
        self.assertEqual(len(server.usage_holds[request['request_id']]['windows']),1)
        with mock.patch.object(ISSUE.time,'time',return_value=3000):server.refresh_usage_holds()
        self.assertFalse(server.usage_holds)
        self.assertIn(request['request_id'],server.index.ended)

    def test_changed_source_does_not_clear_already_confirmed_quota(self):
        server,request,_=self.scenario();server.index.untrusted.add(request['request_id'])
        with mock.patch.object(ISSUE.time,'time',return_value=1000):server.refresh_usage_holds()
        self.assertIn(request['request_id'],server.usage_holds)

    def test_release_of_one_source_preserves_another_confirmed_shared_limit(self):
        server,first,end=self.scenario();second=server_request_row(2,2);rid=second['request_id']
        server.index.request_rows[rid]=second
        server.index.state(dict(schema_version=1,request_id=rid,issue=second['issue'],state='prepared',action='start',body_sha256=second['body_sha256']))
        server.index.state({**end,'request_id':rid,'issue':second['issue']})
        command=dict(schema_version=1,request_id=SID,issue=first['issue'],action='release',target_request_id=first['request_id'])
        server.waiting.append(command)
        with mock.patch.object(ISSUE.time,'time',return_value=1000),mock.patch.object(server.api,'record'),redirect_stdout(io.StringIO()):server.controls()
        self.assertEqual(set(server.usage_holds),{rid})

    def test_hold_bypasses_same_cli_without_blocking_other_cli_or_repeating_status(self):
        server,_,_=self.scenario();waiting=server_request_row(2,2);other=server_request_row(3,3,cli='claude')
        server.waiting.extend((waiting,other));seen=[]
        with mock.patch.object(ISSUE.time,'time',return_value=1000),mock.patch.object(server,'eligible',side_effect=lambda r:seen.append(r) or False),redirect_stdout(io.StringIO()) as output:
            server.dispatch();server.dispatch()
        self.assertEqual(seen,[other]);self.assertEqual(list(server.waiting),[waiting])
        self.assertEqual(output.getvalue().count('Waiting: USAGE'),1)
        self.assertFalse(server.is_idle());self.assertEqual(server.queue_counts()['usage'],1)

    def test_release_readback_precedes_unlock_and_unknown_never_reposts(self):
        server,request,_=self.scenario()
        command=dict(schema_version=1,request_id=SID,issue=request['issue'],action='release',target_request_id=request['request_id'])
        server.index.request_rows[SID]=command;server.waiting.append(command);saved=[]
        def lost(row,**kw):
            self.assertIn(request['request_id'],server.usage_holds);saved.append(row);raise ISSUE.Refused('synthetic lost response')
        with mock.patch.object(ISSUE.time,'time',return_value=1000),mock.patch.object(server.api,'record',side_effect=lost),redirect_stdout(io.StringIO()):server.controls()
        self.assertIn(request['request_id'],server.usage_holds);self.assertEqual(saved[0]['state'],'released')
        server.pending_control['check_at']=0;server.api.comments=mock.Mock(return_value=([server_comment(saved[0],100,state=True)],0))
        with mock.patch.object(ISSUE.time,'time',return_value=1000),mock.patch.object(server.api,'record') as post,redirect_stdout(io.StringIO()):server.controls()
        post.assert_not_called();self.assertFalse(server.usage_holds);self.assertIn(request['request_id'],server.index.releases)
        self.assertIn(request['request_id'],server.index.ended)

    def test_release_wrong_issue_unknown_expired_and_duplicate_are_rejected(self):
        for variant in ('issue','unknown','expired','duplicate'):
            server,request,_=self.scenario();target=request['request_id']
            if variant=='duplicate':server.index.releases[target]={}
            command=dict(schema_version=1,request_id=SID,issue=REPO+'#2' if variant=='issue' else request['issue'],
                         action='release',target_request_id=server_request_row(9)['request_id'] if variant=='unknown' else target)
            server.waiting.append(command);saved=[]
            with mock.patch.object(ISSUE.time,'time',return_value=2500 if variant=='expired' else 1000),mock.patch.object(server.api,'record',side_effect=lambda r,**kw:saved.append(r)),redirect_stdout(io.StringIO()):server.controls()
            self.assertEqual(saved[0]['state'],'rejected',variant)

    def test_restart_restores_holds_and_release_without_reexecuting_old_requests(self):
        server,request,end=self.scenario();prepared=server.index.prepared[request['request_id']]
        rows=[server_comment(request,1),server_comment(prepared,2,state=True),server_comment(end,3,state=True)]
        restored=ISSUE.ServerIndex(REPO,7);self.assertEqual(restored.bootstrap(rows),[]);server.index=restored
        with mock.patch.object(ISSUE.time,'time',return_value=1000):server.refresh_usage_holds()
        self.assertIn(request['request_id'],server.usage_holds)
        release=dict(schema_version=1,request_id=SID,issue=request['issue'],action='release',target_request_id=request['request_id'])
        rows.extend((server_comment(release,4),server_comment({**release,'state':'released'},5,state=True)))
        restored=ISSUE.ServerIndex(REPO,7);self.assertEqual(restored.bootstrap(rows),[]);server.index=restored
        with mock.patch.object(ISSUE.time,'time',return_value=1000):server.refresh_usage_holds()
        self.assertFalse(server.usage_holds)

    def test_queue_status_changes_only_and_display_failure_does_not_change_results(self):
        stream=io.StringIO();console=ISSUE.ServerConsole(stream);counts=dict(running='1/2',ready=1)
        with redirect_stdout(stream):console.queue_state(counts);console.queue_state(counts)
        self.assertEqual(stream.getvalue().count('Queue:'),1)
        stream=mock.Mock();stream.write.side_effect=OSError('synthetic terminal loss')
        with redirect_stdout(stream):console.queue_state(dict(running='0/2',ready=0))


class QueueAndStops(unittest.TestCase):
    server=ExecutionEndRecords.server
    collect=ExecutionEndRecords.collect

    def stop_request(self,server,identifier=SID,issue=None):
        target=next(iter(server.running.values()))['request']
        return dict(schema_version=1,request_id=identifier,issue=issue or target['issue'],action='stop',target_request_id=target['request_id'])

    def test_queue_policy_and_stop_schema_are_server_specific(self):
        self.assertEqual(ISSUE.parse_args(['--server','--repo',REPO]).queue_policy,'fifo')
        self.assertEqual(ISSUE.parse_args(['--server','--repo',REPO,'--queue-policy','ready-fifo']).queue_policy,'ready-fifo')
        for args in (['1','--queue-policy','fifo'],['--server','--repo',REPO,'--queue-policy','other']):
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)
        server=self.server();row=self.stop_request(server)
        self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1),row)
        for key,value in (('body_sha256','a'*64),('model','m'),('depends_on',[]),('cli','codex')):
            with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps({**row,key:value}),REPO,1)

    def test_ready_fifo_bypasses_only_nonconflicting_ready_work(self):
        for policy,expected in (('fifo',[]),('ready-fifo',[4])):
            server=self.server();server.options.max_running=2;server.options.exclude_issue=[];server.options.queue_policy=policy
            first=server_request_row(2,2,exclusive_with=[1]);conflict=server_request_row(3,3,exclusive_with=[2]);independent=server_request_row(4,4)
            server.waiting.extend((first,conflict,independent));seen=[]
            def eligible(request):seen.append(ISSUE.issue_ref(request['issue'])[1]);return False
            with mock.patch.object(server,'eligible',side_effect=eligible),redirect_stdout(io.StringIO()):server.dispatch()
            self.assertEqual(seen,expected)
            self.assertEqual([r['request_id'] for r in server.waiting][:2],[first['request_id'],conflict['request_id']])

    def test_dependency_wait_never_blocks_unrelated_ready_work_in_either_policy(self):
        for policy in ('fifo','ready-fifo'):
            server=self.server();server.options.max_running=2;server.options.exclude_issue=[];server.options.queue_policy=policy
            first=server_request_row(2,2);following=server_request_row(3,3)
            server.waiting.extend((first,following));seen=[]
            with mock.patch.object(server,'dependency_state',side_effect=lambda r:('WAITING','dependency_pending') if r is first else ('READY','none')), \
                 mock.patch.object(server,'eligible',side_effect=lambda r:seen.append(r['request_id']) or False),redirect_stdout(io.StringIO()):
                server.dispatch()
            self.assertEqual(seen,[following['request_id']]);self.assertEqual(list(server.waiting),[first])

    def test_stop_records_preparation_before_one_signal_and_waits_for_actual_exit(self):
        server=self.server(2);target=next(iter(server.running.values()));target['proc'].poll.return_value=None
        command=self.stop_request(server);server.waiting.append(command);records=[]
        def record(row,**kw):
            if row['state']=='prepared':target['proc'].send_signal.assert_not_called()
            records.append(row.copy())
        with mock.patch.object(server.api,'record',side_effect=record),redirect_stdout(io.StringIO()):server.controls()
        target['proc'].send_signal.assert_called_once_with(signal.SIGTERM)
        self.assertEqual([r['state'] for r in records],['prepared','finished'])
        self.assertEqual(records[-1]['stop'],'signal_sent')
        self.assertNotIn(target['request']['request_id'],server.index.ended)
        sibling=list(server.running.values())[1];sibling['proc'].send_signal.assert_not_called()
        target['proc'].poll.return_value=0;target['end']=dict(exit=0)
        with mock.patch.object(server.api,'record',side_effect=lambda row,**kw:records.append(row.copy())):self.collect(server)
        ended=next(row for row in records if row['request_id']==target['request']['request_id'] and row['state']=='finished')
        self.assertEqual(ended['end_reason'],'stopped')
        self.assertTrue(server.index.stopped(target['request']['request_id']))

    def test_prepared_or_result_write_unknown_never_resends_signal_or_record(self):
        for lost in ('prepared','finished'):
            server=self.server();worker=next(iter(server.running.values()));worker['proc'].poll.return_value=None
            command=self.stop_request(server);server.waiting.append(command);posted=[]
            def record(row,**kw):
                posted.append(row.copy())
                if row['state']==lost:raise ISSUE.Refused('synthetic lost response')
            with mock.patch.object(server.api,'record',side_effect=record),redirect_stdout(io.StringIO()):server.controls()
            self.assertEqual(worker['proc'].send_signal.call_count,0 if lost=='prepared' else 1)
            expected=server.pending_control['row'].copy()
            server.api.comments=mock.Mock(return_value=([server_comment(expected,99,state=True)],0))
            server.pending_control['check_at']=0
            with mock.patch.object(server.api,'record') as post,redirect_stdout(io.StringIO()):server.controls()
            self.assertEqual(worker['proc'].send_signal.call_count,1)
            self.assertEqual(post.call_count,1 if lost=='prepared' else 0)
            self.assertIsNone(server.pending_control)

    def test_natural_exit_wrong_issue_and_duplicate_stop_do_not_signal(self):
        for variant in ('ended','issue','duplicate'):
            server=self.server();worker=next(iter(server.running.values()))
            worker['proc'].poll.return_value=0 if variant=='ended' else None
            if variant=='duplicate':worker['stop_requested']=True
            command=self.stop_request(server,issue=REPO+'#2' if variant=='issue' else None);server.waiting.append(command)
            records=[]
            with mock.patch.object(server.api,'record',side_effect=lambda row,**kw:records.append(row)),redirect_stdout(io.StringIO()):server.controls()
            worker['proc'].send_signal.assert_not_called();self.assertEqual(records[-1]['state'],'rejected')

    def test_stop_prepared_then_natural_completion_does_not_claim_signal_delivery(self):
        server=self.server();worker=next(iter(server.running.values()));worker['proc'].poll.return_value=None
        command=self.stop_request(server);server.waiting.append(command);records=[]
        def record(row,**kw):
            records.append(row)
            if row['state']=='prepared':worker['proc'].poll.return_value=0
        with mock.patch.object(server.api,'record',side_effect=record),redirect_stdout(io.StringIO()):server.controls()
        worker['proc'].send_signal.assert_not_called()
        self.assertEqual(records[-1]['stop'],'not_sent');self.assertFalse(server.index.stopped(worker['request']['request_id']))

    def test_restart_never_repeats_past_stop_and_preserves_dependency_prohibition(self):
        server=self.server();request=next(iter(server.running.values()))['request'];command=self.stop_request(server)
        prepared=server.index.prepared[request['request_id']]
        rows=[server_comment(request,1),server_comment(prepared,2,state=True),server_comment(command,3),
              server_comment(dict(schema_version=1,request_id=command['request_id'],issue=request['issue'],state='prepared',action='stop',target_request_id=request['request_id']),4,state=True),
              server_comment(dict(schema_version=1,request_id=command['request_id'],issue=request['issue'],state='finished',stop='signal_sent'),5,state=True),
              server_comment(dict(schema_version=1,request_id=request['request_id'],issue=request['issue'],state='finished',runner_exit=0,end_reason='completed'),6,state=True)]
        restored=ISSUE.ServerIndex(REPO,7);self.assertEqual(restored.bootstrap(rows),[])
        self.assertTrue(restored.stopped(request['request_id']));self.assertIn(command['request_id'],restored.ended)


class HooksContracts(unittest.TestCase):
    def test_manual_arguments_and_fixed_native_settings(self):
        target=ISSUE.Workspace(REPO,"/tmp",False)
        for cli in ("codex","claude"):
            for value in (None,"on","off"):
                for operation in ([],["--resume",SID],["--last"]):
                    with self.subTest(cli=cli,value=value,operation=operation):
                        opts=ISSUE.parse_args(["1","--cli",cli,*operation,*(["--hooks",value] if value else [])])
                        expected=[] if value is None else (["--enable" if value=="on" else "--disable","hooks"] if cli=="codex" else
                                  ["--settings",'{"disableAllHooks":false}' if value=="on" else '{"disableAllHooks":true}'])
                        self.assertEqual(ISSUE.hooks_arguments(cli,opts),expected)
                        args=ISSUE.codex_command(cli,opts,target,"/tmp/final") if cli=="codex" else ISSUE.claude_command(cli,opts)
                        if expected:
                            pos=args.index(expected[0]);self.assertEqual(args[pos:pos+2],expected)
                            if cli=="codex":self.assertLess(pos,args.index("exec"))
                        else:
                            self.assertNotIn("--settings",args);self.assertNotIn("--enable",args);self.assertNotIn("--disable",args)
                        self.assertFalse(any("bypass" in part for part in args))

    def test_invalid_duplicate_notify_and_server_arguments_refused(self):
        cases=[["1","--hooks",value] for value in ("", "true","false","1","ON")]
        cases += [["1","--hooks=on","--hooks=on"],["1","--hooks","on","--hooks","off"],
                  ["1","--notify","--hooks","off"],["--server","--repo",REPO,"--hooks","on"],
                  ["1","--","--enable","hooks"],["1","--cli","claude","--","--settings",'{}']]
        for args in cases:
            with self.subTest(args=args),self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)

    def test_json_booleans_and_action_restrictions(self):
        original=server_request_row()
        for action in ("start","resume","update"):
            row=management_request(2,original) if action=="update" else {**original,"action":action}
            if action=="resume":row["session_id"]=SID
            for value in (True,False):
                candidate={**row,"hooks":value}
                self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(candidate),REPO,1),candidate)
            for value in (None,0,1,"on","off",[],{}):
                with self.subTest(action=action,value=value),self.assertRaises(ValueError):
                    ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps({**row,"hooks":value}),REPO,1)
        for action in ("notify","cancel","stop","release"):
            row=dict(schema_version=1,request_id=OTHER,issue=original["issue"],action=action,target_request_id=SID,hooks=False)
            if action=="notify":row["body_sha256"]="a"*64
            with self.subTest(action=action),self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1)
        text=ISSUE.REQUEST_PREFIX+json.dumps({**original,"hooks":True})[:-1]+',"hooks":false}'
        with self.assertRaises(ValueError):ISSUE.server_request(text,REPO,1)

    def test_update_preserves_missing_and_explicit_false(self):
        for old in ({},{"hooks":True},{"hooks":False}):
            original=server_request_row(**old)
            for change in ({},{"hooks":True},{"hooks":False}):
                update=management_request(2,original,**change)
                expected=change or old
                replacement=ISSUE.replacement_request(original,update)
                self.assertEqual({k:replacement[k] for k in ("hooks",) if k in replacement},expected)
                self.assertEqual(replacement["cli"],original["cli"])

    def test_end_metadata_does_not_infer_application_from_start(self):
        opts=SimpleNamespace(hooks="off")
        self.assertEqual(ISSUE.hooks_record(opts,{}),dict(hooks=False,hooks_override_applied=False,hooks_effective=None))
        self.assertEqual(ISSUE.hooks_record(opts,dict(launch_started=True)),dict(hooks=False,hooks_effective=None))
        self.assertEqual(ISSUE.hooks_record(opts,dict(launch_started=True,session_id=SID)),
                         dict(hooks=False,hooks_effective=None))
        self.assertEqual(ISSUE.hooks_record(SimpleNamespace(),{}),{})

    def test_state_history_and_hooks_identity(self):
        for value in (None,True,False):
            request=server_request_row(**({} if value is None else dict(hooks=value)))
            prepared={k:request[k] for k in ("schema_version","request_id","issue","action","body_sha256","hooks") if k in request}
            prepared["state"]="prepared"
            finished=dict(schema_version=1,request_id=request["request_id"],issue=request["issue"],state="finished",runner_exit=0)
            if value is not None:finished.update(hooks=value,hooks_override_applied=True,hooks_effective=None)
            history=[server_comment(request,1),server_comment(prepared,2,state=True),server_comment(finished,3,state=True)]
            index=ISSUE.ServerIndex(REPO,7);self.assertEqual(index.bootstrap(history),[])
            self.assertEqual(index.finished[request["request_id"]],finished)
            if value is not None:
                for edit in (dict(hooks=not value),dict(hooks=0),dict(hooks_effective="unknown"),dict(hooks_override_applied=1)):
                    broken=ISSUE.ServerIndex(REPO,7);broken.request_rows[request["request_id"]]=request;broken.state(prepared)
                    with self.subTest(value=value,edit=edit),self.assertRaises(ValueError):broken.state({**finished,**edit})

    def test_pending_history_retains_hooks_and_unknown_exclusion(self):
        request=server_request_row(hooks=False,exclusive_with=[2])
        index=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(index.bootstrap([server_comment(request)]),[request])
        prepared={k:request[k] for k in ("schema_version","request_id","issue","action","body_sha256","exclusive_with","hooks")}
        prepared["state"]="prepared"
        restored=ISSUE.ServerIndex(REPO,7)
        self.assertEqual(restored.bootstrap([server_comment(request,1),server_comment(prepared,2,state=True)]),[])
        self.assertTrue(restored.blocked(server_request_row(2,2)))

    def test_publication_rejects_malformed_hooks_before_post(self):
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,"/tmp",False))
        row=dict(schema_version=1,request_id=SID,issue=REPO+"#1",state="finished",runner_exit=0,hooks=False)
        for change in (dict(hooks=None),dict(hooks_effective="off"),dict(hooks_override_applied="true"),dict(state="prepared",hooks_effective=None)):
            with self.subTest(change=change),mock.patch.object(ISSUE,"post_report") as post,self.assertRaises(ISSUE.Refused):
                api.record({**row,**change})
            post.assert_not_called()

    def stop(self, status="blocked", identifier="stop-1", method="hook/completed"):
        return dict(method=method,params=dict(threadId=SID,turnId="turn-one",run=dict(
            id=identifier,eventName="stop",executionMode="sync",scope="turn",status=status)))

    def test_codex_continuations_require_matching_hook_evidence(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="draft")
        prompt=dict(type="hookPrompt",id="prompt",fragments=[dict(text="continue",hookRunId="stop-1")])
        final={**draft,"id":"final","text":"original final"}
        evidence=[self.stop("running",method="hook/started"),self.stop()]
        for stream,summary in (([draft,*evidence,prompt,final],[]),([draft,*evidence,prompt,final],[draft,prompt,final]),
                               (evidence,[draft,prompt,final])):
            self.assertEqual(ISSUE.codex_final(stream,summary),("final","original final"))
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final([draft,prompt,final])
        prompt2={**prompt,"id":"prompt2"};second={**draft,"id":"draft2"}
        self.assertEqual(ISSUE.codex_final([draft,*evidence,prompt,second,*evidence,prompt2,final]), ("final","original final"))
        for stream,summary in (([draft,*evidence,prompt,final,{**final,"id":"other"}],[]),([draft,*evidence,prompt],[]),
                               ([draft,*evidence,prompt,final],[final,prompt,draft]),([draft,*evidence,prompt,final],[draft]),
                               ([draft,*evidence,prompt,final],[{**draft,"text":"conflicting"}]),
                               ([draft,*evidence,prompt,second,prompt2,final],[])):
            with self.subTest(stream=stream),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(stream,summary)

    def test_hook_completion_without_start_cannot_authorize_a_prompt(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="draft")
        prompt=dict(type="hookPrompt",id="prompt",fragments=[dict(text="continue",hookRunId="stop-1")])
        final={**draft,"id":"final","text":"final"}
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final([draft,self.stop(),prompt,final])
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final([self.stop()],[draft,prompt,final])

    def test_hook_prompt_cannot_precede_its_start_and_completion(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="draft")
        prompt=dict(type="hookPrompt",id="prompt",fragments=[dict(text="continue",hookRunId="stop-1")])
        final={**draft,"id":"final","text":"final"}
        started=self.stop("running",method="hook/started")
        for rows in ([draft,prompt,started,self.stop(),final],[draft,started,prompt,self.stop(),final],
                     [draft,prompt,started,self.stop(),prompt,final]):
            with self.subTest(rows=rows),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(rows)

    def test_serial_hooks_share_the_item_boundary_for_continuation_and_stop(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="draft")
        final={**draft,"id":"final","text":"final"}
        prompt=dict(type="hookPrompt",id="prompt",fragments=[dict(text="continue",hookRunId="stop-1"),dict(text="continue",hookRunId="stop-2")])
        events=[self.stop("running",method="hook/started"),self.stop(),
                self.stop("running","stop-2","hook/started"),self.stop("blocked","stop-2")]
        self.assertEqual(ISSUE.codex_final([draft,*events,prompt,final]),("final","final"))
        events[-1]=self.stop("stopped","stop-2")
        self.assertEqual(ISSUE.codex_final([draft,*events],[draft]),("draft","draft"))
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final([draft,*events,prompt,final])

    def test_stopped_hook_does_not_supply_an_agent_final_response(self):
        reason=dict(type="hookPrompt",id="control",fragments=[dict(text="ISSUE_REPORT: {}",hookRunId="stop-1")])
        events=[self.stop("running",method="hook/started"),self.stop("stopped")]
        for rows in (events,[dict(type="agentMessage",id="partial",text="incomplete",phase="partial_answer"),*events],events+[reason]):
            with self.subTest(rows=rows),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(rows)

    def test_blocked_stop_without_prompt_or_followup_never_uses_draft(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="draft")
        prompt=dict(type="hookPrompt",id="prompt",fragments=[dict(text="continue",hookRunId="stop-1")])
        for rows,summary in (([draft,self.stop()],[]),([draft,self.stop()],[draft]),
                             ([draft,self.stop(),prompt],[]),([draft,self.stop(),{**draft,"id":"unproven"}],[])):
            with self.subTest(rows=rows),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(rows,summary)

    def test_stopped_hook_overrides_block_only_with_complete_same_round_evidence(self):
        draft=dict(type="agentMessage",id="draft",phase="final_answer",text="native terminal answer")
        starts=[self.stop("running",method="hook/started"),self.stop("running","stop-2","hook/started")]
        for ends in ([self.stop(),self.stop("stopped","stop-2")],[self.stop("stopped","stop-2"),self.stop()]):
            self.assertEqual(ISSUE.codex_final([draft,*starts,*ends],[draft]),("draft",draft["text"]))
        for rows in ([draft,self.stop(),self.stop("stopped","stop-2")],
                     [draft,*starts,self.stop()],
                     [draft,self.stop("running",method="hook/started"),self.stop("stopped"),self.stop("running",method="hook/started"),self.stop()]):
            with self.subTest(rows=rows),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(rows,[draft])

    def test_completed_failed_or_stopped_hooks_do_not_require_a_continuation(self):
        final=dict(type="agentMessage",id="final",phase="final_answer",text="original final")
        for status in ("completed","failed","stopped"):
            rows=[final,self.stop("running",method="hook/started"),self.stop(status)]
            self.assertEqual(ISSUE.codex_final(rows,[final]),("final",final["text"]))

    def test_duplicate_hook_events_and_conflicting_completions(self):
        final=dict(type="agentMessage",id="final",phase="final_answer",text="original final")
        started=self.stop("running",method="hook/started");ended=self.stop("completed")
        self.assertEqual(ISSUE.codex_final([final,started,started,ended,ended],[final]),("final",final["text"]))
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final([final,started,ended,self.stop()],[final])

    def test_summary_only_continuation_never_reuses_preceding_pass(self):
        draft=dict(type='agentMessage',id='draft',phase='final_answer',text='ISSUE_REPORT: '+json.dumps(REPORT))
        prompt=dict(type='hookPrompt',id='prompt',fragments=[dict(text='continue',hookRunId='stop-1')])
        events=[draft,self.stop('running',method='hook/started'),self.stop()]
        for summary in ([prompt],[prompt,draft],[prompt,draft,prompt]):
            with self.subTest(summary=summary),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(events,summary)

    def test_stream_and_summary_share_a_causal_item_order(self):
        draft=dict(type='agentMessage',id='draft',phase='final_answer',text='draft')
        final={**draft,'id':'final','text':'genuine final'}
        prompt=dict(type='hookPrompt',id='prompt',fragments=[dict(text='continue',hookRunId='stop-1')])
        evidence=[self.stop('running',method='hook/started'),self.stop()]
        cases=[([draft,*evidence],[draft,prompt,final]),([draft,*evidence],[prompt,final]),
               ([draft,*evidence,final],[prompt,final]),([draft,*evidence,prompt,final],[final]),
               ([draft,*evidence,prompt,final],[])]
        for live,summary in cases:
            with self.subTest(live=live,summary=summary):self.assertEqual(ISSUE.codex_final(live,summary),('final','genuine final'))
        for summary in ([prompt,draft,final],[final,prompt],[final,draft,prompt],[draft,final,prompt]):
            with self.subTest(summary=summary),self.assertRaises(ISSUE.Refused):ISSUE.codex_final([draft,*evidence,prompt,final],summary)

    def test_reused_hook_ids_and_duplicate_items_keep_each_continuation_boundary(self):
        first=dict(type='agentMessage',id='first',phase='final_answer',text='old')
        second={**first,'id':'second'};final={**first,'id':'last','text':'actual final'}
        one=dict(type='hookPrompt',id='p1',fragments=[dict(text='continue',hookRunId='stop-1')])
        two={**one,'id':'p2'};evidence=[self.stop('running',method='hook/started'),self.stop()]
        live=[first,*evidence,one,one,second,*evidence]
        self.assertEqual(ISSUE.codex_final(live,[first,one,second,two,final]),('last','actual final'))
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final(live,[first,one,second,two])
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final(live,[first,one,two,second,final])
        asynchronous={**final,'id':'async','delivery':'async'}
        self.assertEqual(ISSUE.codex_final([asynchronous,first,*evidence,one,final],[first,one,final,asynchronous]),('last','actual final'))


class HooksPending(unittest.TestCase):
    server=PendingControls.server
    control=PendingControls.control
    def test_updated_state_inherits_and_restarts_with_effective_request_value(self):
        for old in (True,False):
            original=server_request_row(hooks=old);update=management_request(2,original)
            server=self.server([original,update]);self.control(server)
            self.assertIs(server.waiting[0]["hooks"],old)
            record=server.api.record.call_args.args[0];self.assertIs(record["hooks"],old)
            rows=[server_comment(original,1),server_comment(update,2),server_comment(record,3,state=True)]
            restored=ISSUE.ServerIndex(REPO,7)
            self.assertEqual(restored.bootstrap(rows),list(server.waiting))
            self.assertIn(original["request_id"],restored.ended)

    def test_updated_state_cannot_forge_inherited_value(self):
        original=server_request_row(hooks=False);update=management_request(2,original)
        server=self.server([original,update])
        with self.assertRaises(ValueError):server.index.state({**update,"state":"updated","hooks":True})
        self.assertNotIn(original["request_id"],server.index.ended)

    def test_unknown_update_write_keeps_old_hooks_until_exact_readback(self):
        original=server_request_row(hooks=False);update=management_request(2,original,hooks=True)
        server=self.server([original,update])
        server.api.record.side_effect=ISSUE.Refused("response lost")
        self.control(server)
        self.assertEqual(list(server.waiting),[original]);self.assertIs(server.waiting[0]["hooks"],False)
        row=server.pending_control["row"]
        with redirect_stdout(io.StringIO()):server.reconcile_control([server_comment(row,3,state=True)])
        self.assertEqual(list(server.waiting),[ISSUE.replacement_request(original,update)])
        self.assertIs(server.waiting[0]["hooks"],True);self.assertEqual(server.api.record.call_count,1)


class HooksExecution(Fixture):
    def test_inherited_or_explicit_hook_block_is_not_an_agent_report(self):
        for value in (None,"on","off"):
            self.control(terminal=dict(num_turns=0))
            self.invoke("1","--cli","claude",*(["--hooks",value] if value else []),expected=3)
            self.assertFalse(self.posts())

    def test_unsupported_cli_rejects_override_without_fallback_or_publication(self):
        for cli in ("codex","claude"):
            with self.subTest(cli=cli):
                (self.bin/cli).write_text(f"#!{sys.executable}\nimport sys\nprint('error: unsupported Hooks override', file=sys.stderr)\nsys.exit(2)\n")
                text=self.invoke("1","--cli",cli,"--hooks","on",expected=3)
                self.assertIn("Process exit 2",text);self.assertFalse(self.posts())

    def test_native_routes_new_resume_and_last_forward_on_off_or_nothing(self):
        self.capture_usage=True
        for cli in ("codex","claude"):
            for operation in ([],["--resume",SID],["--last"]):
                for value in (None,"on","off"):
                    with self.subTest(cli=cli,operation=operation,value=value):
                        self.invoke("1","--cli",cli,*operation,*(["--hooks",value] if value else []))
                        args=self.launches()[-1]["args"]
                        expected=ISSUE.hooks_arguments(cli,SimpleNamespace(hooks=value))
                        if expected:self.assertEqual(args[args.index(expected[0]):args.index(expected[0])+2],expected)
                        else:self.assertNotIn("--settings",args);self.assertNotIn("--enable",args);self.assertNotIn("--disable",args)
                        self.usage_channel.seek(0);end=json.loads(self.usage_channel.read().splitlines()[-1])
                        if value:self.assertEqual({k:end[k] for k in ("hooks","hooks_effective")},dict(hooks=value=="on",hooks_effective=None))
                        else:self.assertNotIn("hooks",end)


class HooksUpdates(Fixture):
    start_updates=Updates.start_updates
    finish_updates=Updates.finish_updates

    def test_zero_turn_hook_result_cannot_publish_even_with_a_valid_report_marker(self):
        for value in (None,"on","off"):
            self.control(usage_result=dict(num_turns=0))
            proc,stream=self.start_updates("claude",*(["--hooks",value] if value else []))
            self.assertEqual(proc.wait(timeout=8),3);self.assertFalse(self.posts())
            stream.seek(0);self.assertIn("no Agent turn",stream.read().decode())

    def test_app_server_and_stream_new_resume_forward_and_confirm(self):
        self.capture_usage=True
        for cli in ("codex","claude"):
            for value,operation in (("on",[]),("off",["--resume",SID]),(None,[])):
                with self.subTest(cli=cli,value=value,operation=operation):
                    self.control(record_launches=True)
                    count=len(self.posts())
                    proc,stream=self.start_updates(cli,*operation,*(["--hooks",value] if value else []))
                    self.assertEqual(proc.wait(timeout=8),0)
                    self.assertEqual(len(self.posts()),count+1)
                    args=self.launches()[-1]["args"]
                    expected=ISSUE.hooks_arguments(cli,SimpleNamespace(hooks=value))
                    if expected:self.assertEqual(args[args.index(expected[0]):args.index(expected[0])+2],expected)
                    else:self.assertNotIn("--settings",args);self.assertNotIn("--enable",args)
                    self.usage_channel.seek(0);end=json.loads(self.usage_channel.read().splitlines()[-1])
                    if value:self.assertEqual((end["hooks"],end["hooks_effective"]),(value=="on",None))
                    else:self.assertNotIn("hooks",end)

    def test_stop_continuations_and_notify_post_final_once_for_both_clis(self):
        final="確定した原文\nISSUE_REPORT: "+json.dumps(REPORT)
        for cli in ("codex","claude"):
            with self.subTest(cli=cli):
                count=len(self.posts());self.control(hook_stops=3,final=final)
                proc,stream=self.start_updates(cli,"--hooks","on")
                self.control(body="Hooks継続中の追加指示")
                self.invoke("1","--notify")
                proc.wait(timeout=8);stream.seek(0);text=stream.read().decode()
                self.assertEqual(proc.returncode,0,text);self.assertEqual(len(self.posts()),count+1)
                self.assertTrue((self.base/"posted.txt").read_bytes().endswith(final.encode()))
                self.assertNotIn("intermediate draft",(self.base/"posted.txt").read_text())
                self.assertNotIn("native Hook diagnostic",(self.base/"posted.txt").read_text())
                self.assertIn("CLI received the update",text)

    def test_native_blocked_terminal_requires_continuation_or_same_round_stop(self):
        make=HooksContracts().stop
        incomplete=make();incomplete["params"]["run"].pop("executionMode")
        cases=[([make("running",method="hook/started"),make()],3),
               ([make("running",method="hook/started"),make("running","stop-2","hook/started"),make(),make("stopped","stop-2")],0),
               ([make("running",method="hook/started"),make("failed")],0),
               ([make("running",method="hook/started")],3),([incomplete],3)]
        for events,expected in cases:
            with self.subTest(events=events):
                before=len(self.posts());self.control(after_answer_events=events)
                proc,stream=self.start_updates("codex","--hooks","on")
                self.assertEqual(proc.wait(timeout=8),expected)
                self.assertEqual(len(self.posts())-before,int(expected==0))
                if expected==0:self.assertTrue((self.base/"posted.txt").read_text().endswith('更新反映済み\nISSUE_REPORT: '+json.dumps(REPORT)))

    def test_summary_only_hook_prompt_does_not_publish_the_preceding_pass(self):
        make=HooksContracts().stop
        prompt=dict(type='hookPrompt',id='prompt',fragments=[dict(text='continue',hookRunId='stop-1')])
        draft=dict(type='agentMessage',id='answer',phase='final_answer',text='old draft\nISSUE_REPORT: '+json.dumps(REPORT))
        for summary in ([prompt],[prompt,draft]):
            before=len(self.posts());self.control(final=draft['text'],after_answer_events=[make('running',method='hook/started'),make()],completion_items=summary)
            proc,out=self.start_updates('codex','--hooks','on')
            self.assertEqual(proc.wait(timeout=8),3);self.assertEqual(len(self.posts()),before)

    def test_disconnected_notify_probe_never_stops_either_cli_or_resets_policy(self):
        for cli in ('codex','claude'):
            with self.subTest(cli=cli):
                self.control(record_launches=True);before=len(self.posts());launches=len(self.launches())
                proc,out=self.start_updates(cli,'--hooks','on','--hook-policy',json.dumps(HookPolicyContracts().policy()))
                target=ISSUE.Workspace(REPO,str(self.root),True)
                context=json.loads((self.base/'hook-contexts.jsonl').read_text().splitlines()[-1])
                with ISSUE.socket.socket(ISSUE.socket.AF_UNIX) as connection:
                    connection.settimeout(2);connection.connect(ISSUE.update_address(target,1))
                    # helloの未読データを残して切断し、受信側のresetを確実に発生させる。
                    self.assertEqual(connection.recv(1,ISSUE.socket.MSG_PEEK),b'{')
                self.control(body='接続確認の切断後も追加指示を受け付ける')
                self.invoke('1','--notify')
                self.assertEqual(proc.wait(timeout=8),0)
                out.seek(0);text=out.read().decode();self.assertIn('CLI received the update',text)
                self.assertEqual(len(self.posts()),before+1);self.assertEqual(len(self.launches()),launches+1)
                self.assertEqual(json.loads((self.base/'hook-contexts.jsonl').read_text().splitlines()[-1]),context)
                self.assertFalse(Path(context['state_path']).exists())
                self.assertNotIn('ConnectionResetError',text)

    def test_unverified_or_wrong_turn_stop_does_not_choose_latest_draft(self):
        for controls in (dict(missing_hook_evidence=True),dict(hook_turn="other-turn"),dict(hook_thread=OTHER)):
            with self.subTest(controls=controls):
                self.control(hook_stops=2,**controls)
                proc,stream=self.start_updates("codex","--hooks","on")
                self.assertEqual(proc.wait(timeout=8),3);self.assertFalse(self.posts())

    def test_hooks_do_not_mask_native_failure_quota_or_user_stop(self):
        for cli in ("codex","claude"):
            for failure in ("quota","stop"):
                with self.subTest(cli=cli,failure=failure):
                    controls=(dict(codex_events=[dict(method="error",params=dict(threadId=SID,turnId="turn-one",willRetry=False,
                                   error=dict(codexErrorInfo="usageLimitExceeded",message="fixture quota")))]) if cli=="codex" else
                              dict(before_result_events=[dict(type="assistant",session_id=SID,error="rate_limit",message=dict(content=[]))],
                                   error_result=True,usage_result=dict(errors=["You've hit your 5-hour limit"])))
                    self.control(hook_stops=2,**(controls if failure=="quota" else {}))
                    proc,stream=self.start_updates(cli,"--hooks","off")
                    if failure=="stop":proc.send_signal(signal.SIGTERM)
                    self.assertNotEqual(proc.wait(timeout=8),0)
                    if failure=="quota":
                        stream.seek(0);self.assertIn("USAGE_LIMIT",stream.read().decode())
                    self.assertFalse(self.posts())

    def test_startup_or_execution_rejection_does_not_retry_without_override(self):
        for cli in ("codex","claude"):
            self.control(codex_reject=True,error_result=True)
            proc,stream=self.start_updates(cli,"--hooks","on")
            self.assertEqual(proc.wait(timeout=8),3);self.assertFalse(self.posts())


class HooksEndRecords(unittest.TestCase):
    server=ExecutionEndRecords.server
    collect=ExecutionEndRecords.collect

    def worker(self):
        server=self.server();worker=next(iter(server.running.values()))
        rid=worker['request']['request_id'];worker['request']['hooks']=False
        server.index.prepared[rid]['hooks']=False
        worker.update(event_buffer=b'',started=True)
        return server,worker

    def event(self, value=False):
        return dict(event='ended',at=1,time='12:00',work='PASS',cli='PASS',posting='SUCCESS',launched=True,valid=True,exit=0,
                    hooks=value,hooks_effective=None,usage=ISSUE.unavailable_usage('codex'))

    def test_worker_end_preserves_hooks_and_existing_usage_through_full_state(self):
        server,worker=self.worker();row=self.event()
        server.display_events(worker,(json.dumps(row)+'\n').encode())
        self.assertFalse(worker['event_invalid'])
        with mock.patch.object(server.api,'record') as post:self.collect(server)
        finished=post.call_args.args[0]
        self.assertEqual((finished['hooks'],finished['hooks_effective']),(False,None))
        self.assertEqual(finished['usage'],row['usage']);self.assertNotIn('hooks_override_applied',finished)
        self.assertIn(worker['request']['request_id'],server.index.ended)

    def test_wrong_worker_metadata_and_missing_frame_never_claim_application(self):
        for wrong_frame in (False,True):
            server,worker=self.worker()
            if wrong_frame:
                server.display_events(worker,(json.dumps(self.event(True))+'\n').encode())
                self.assertTrue(worker['event_invalid'])
            with mock.patch.object(server.api,'record') as post:self.collect(server)
            finished=post.call_args.args[0]
            self.assertEqual((finished['hooks'],finished['hooks_effective']),(False,None))
            self.assertNotIn('hooks_override_applied',finished)


class HooksOperationsDocs(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="issue-hook-doc-");self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);scripts=self.root/"scripts";scripts.mkdir()
        doc=SCRIPT.with_name("README.md").read_text()
        self.section=doc.split("#### 要求専用の有限継続を試す非AI Hook",1)[1].split("#### CLI別の配置",1)[0]
        self.script=scripts/"stop_once.py";self.script.write_text(ISSUE.HOOK_PROGRAM)
        self.candidate=self.root/"candidate.py"
        self.seeds={}
        self.context=self.new_context()

    def new_context(self, **policy):
        slot=self.root/(str(uuid.uuid4())+'.json')
        context=dict(schema_version=1,issue=REPO+'#1',request_id=str(uuid.uuid4()),body_sha256='a'*64,cli='codex',mode='implement',workspace_root=str(self.root),
                    hook_policy=dict(profile='syntax-check',max_continuations=3,max_elapsed_seconds=1800,max_no_progress=1,**policy),
                    state_path=str(slot),started_at=time.time(),started_monotonic_ns=time.monotonic_ns())
        raw=json.dumps(ISSUE.initial_hook_state(context));slot.write_text(raw);slot.chmod(0o600)
        self.seeds[context['request_id']]=raw
        return context

    def run_hook(self, event=None, context=True):
        event=dict(hook_event_name='Stop',stop_hook_active=False) if event is None else event
        if isinstance(event,dict):event={"cwd":str(self.root),"last_assistant_message":'ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true}',**event}
        raw=json.dumps(event).encode() if isinstance(event,(dict,list)) else event
        env=dict(os.environ);env.pop('ISSUE_RUNNER_HOOK_CONTEXT',None)
        if context is not False:
            value=self.context if context is True else context
            if isinstance(value,dict) and value.get('request_id') in self.seeds:
                original=self.seeds.pop(value['request_id']);slot=Path(value['state_path'])
                if slot.exists() and slot.read_text()==original:
                    try:initial=ISSUE.initial_hook_state(value)
                    except (ValueError,TypeError):pass
                    else:slot.write_text(json.dumps(initial))
            env['ISSUE_RUNNER_HOOK_CONTEXT']=json.dumps(value)
        result=subprocess.run([sys.executable,'-B',str(self.script)],input=raw,capture_output=True,cwd=self.root,env=env,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stderr,b'')
        self.assertEqual(len(result.stdout.splitlines()),1)
        return json.loads(result.stdout)

    def state(self):return json.loads(Path(self.context['state_path']).read_text())

    def approve_test(self):
        digest=hashlib.sha256((self.root/'test_candidate.py').read_bytes()).hexdigest()
        self.script.write_text(self.script.read_text().replace('TRUSTED_TESTS = {}','TRUSTED_TESTS = '+repr({'test_candidate.py':digest})))

    def test_no_progress_stops_without_reset_on_new_stop_or_notification(self):
        self.candidate.write_text('def broken(:\n')
        self.assertEqual(self.run_hook()['decision'],'block')
        self.assertIs(self.run_hook(dict(hook_event_name='Stop',stop_hook_active=True))['continue'],False)
        self.assertEqual(self.state()['outcome'],'no_progress');self.assertEqual(self.state()['continuations'],1)
        self.assertIs(self.run_hook()['continue'],False)
        self.candidate.write_text("raise RuntimeError('must not execute')\n")
        self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state()['outcome'],'no_progress')
        self.context=self.new_context();self.assertEqual(self.run_hook(),{})

    def test_zero_and_finite_continuation_limits(self):
        self.candidate.write_text('def broken(:\n')
        for cap in (0,1,3):
            self.context=self.new_context();self.context['hook_policy'].update(max_continuations=cap,max_no_progress=10)
            for count in range(cap):self.assertEqual(self.run_hook()['decision'],'block')
            self.assertIs(self.run_hook()['continue'],False)
            self.assertEqual(self.state()['continuations'],cap);self.assertEqual(self.state()['outcome'],'continuation_limit')

    def test_elapsed_limit_and_independent_request_contexts(self):
        self.candidate.write_text('def broken(:\n')
        first=self.context;other=self.new_context();other['cli']='claude'
        self.assertEqual(self.run_hook()['decision'],'block')
        self.assertEqual(self.run_hook(context=other)['decision'],'block')
        self.assertEqual(json.loads(Path(other['state_path']).read_text())['continuations'],1)
        self.assertEqual(self.state()['continuations'],1)
        self.context=self.new_context();self.context['started_monotonic_ns']-=2_000_000_000
        self.context['hook_policy']['max_elapsed_seconds']=1
        self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state()['outcome'],'elapsed_limit')
        self.assertNotEqual(first['request_id'],other['request_id'])

    def test_input_unknown_profile_missing_corrupt_or_wrong_state_fail_closed(self):
        self.candidate.write_text('def broken(:\n')
        for raw in (b'bad JSON',b'x'*65537,[],{},dict(hook_event_name='Stop',stop_hook_active='false')):
            self.assertIs(self.run_hook(raw)['continue'],False)
        self.assertEqual(self.run_hook(context=False),{})
        for field,value in (('profile','unknown'),('max_continuations',True),('max_elapsed_seconds',0)):
            context=self.new_context();context['hook_policy'][field]=value
            self.assertIs(self.run_hook(context=context)['continue'],False)
        for field,value in (('schema_version',True),('started_monotonic_ns',False),('started_at',float('nan')),
                            ('request_id','not-a-uuid'),('body_sha256','not-a-sha')):
            context=self.new_context();context[field]=value
            self.assertIs(self.run_hook(context=context)['continue'],False)
        slot=Path(self.context['state_path'])
        for value in ('','bad JSON','{}','{"context":"wrong"}', '{"profile":1,"profile":2}'):
            slot.write_text(value);self.assertIs(self.run_hook()['continue'],False)
        slot.unlink();self.assertIs(self.run_hook()['continue'],False)
        self.assertFalse(slot.exists())

    def test_progress_and_all_fixed_profiles_without_other_cli_calls(self):
        self.context['hook_policy']['profile']='documentation-check'
        doc=self.root/'README.md';doc.write_text('# Candidate\n')
        self.assertEqual(self.run_hook()['decision'],'block')
        doc.write_text('# Candidate\n## Usage\n')
        self.assertEqual(self.run_hook()['decision'],'block');self.assertEqual(self.state()['no_progress'],0)
        doc.write_text('# Candidate\n## Usage\n## Checks\n')
        self.assertEqual(self.run_hook(),{})
        source=self.section.split('```python\n',1)[1].split('\n```',1)[0]
        (self.root/'test_candidate.py').write_text(source)
        self.approve_test()
        self.context=self.new_context();self.context['hook_policy']['profile']='focused-tests'
        self.candidate.write_text('value = 2\n');self.assertEqual(self.run_hook()['decision'],'block')
        self.candidate.write_text('value = 1\n');self.assertEqual(self.run_hook(),{})
        self.assertFalse(list(self.root.rglob('__pycache__')))

    def test_warnings_secrets_permissions_and_interrupted_checks(self):
        self.candidate.write_text('if 1 is 1: pass\n')
        self.assertEqual(self.run_hook(dict(hook_event_name='Stop',stop_hook_active=False,private='never-echo')), {})
        state=self.state();state['outcome']='checking';Path(self.context['state_path']).write_text(json.dumps(state))
        self.assertIs(self.run_hook()['continue'],False)
        self.context=self.new_context();Path(self.context['state_path']).chmod(0o644)
        self.assertIs(self.run_hook()['continue'],False)
        self.context=self.new_context();self.candidate.write_bytes(b'x'*131073)
        self.assertIs(self.run_hook()['continue'],False)

    def test_documented_copyable_isolation_setup_and_settings(self):
        doc=SCRIPT.with_name('README.md').read_text()
        setup=doc.split('### 6.3 Hooks初期設定',1)[1].split('### 6.4 ',1)[0]
        section=doc.split('### 9.9 Hooks設定・プロファイル検証',1)[1].split('## 10. ',1)[0]
        blocks=re.findall(r'```sh\n(.*?)\n```',section,re.S)
        env=dict(os.environ,ISSUE_HOOK_ROOT=str(self.root))
        for name in ('.codex','.claude'):
            folder=self.root/name/'hooks';folder.mkdir(parents=True)
            (folder/'stop_once.py').write_text(ISSUE.HOOK_PROGRAM)
        selected=[block for block in blocks if block.startswith('cat >')]
        self.assertEqual(len(selected),1)
        for block in selected:
            result=subprocess.run(['bash','--noprofile','--norc','-c',block],cwd=self.root,env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            if 'check_hook.py' in block:self.assertIn('Temporary Hook outcome: continuation_limit',result.stdout)
        self.assertIn('issue --init-hooks\n',setup);self.assertIn('issue --init-hooks --apply\n',setup)
        for raw in re.findall(r'```json\n(.*?)\n```',doc,re.S):json.loads(raw,object_pairs_hook=ISSUE.unique_json)
        anchors=set()
        for heading in re.findall(r'^#{1,6} (.+)$',doc,re.M):
            anchor=re.sub(r'[^\w\- ]','',heading.lower()).replace(' ','-');anchors.add(anchor)
        for anchor in re.findall(r'\]\(#([^)]*)\)',doc):self.assertIn(anchor,anchors)

    def test_terminal_no_progress_never_reopens_after_improvement_for_either_cli(self):
        doc=self.root/'README.md'
        for cli in ('codex','claude'):
            self.context=self.new_context();self.context['cli']=cli
            self.context['hook_policy'].update(profile='documentation-check',max_continuations=5)
            doc.write_text('');self.assertEqual(self.run_hook()['decision'],'block')
            self.assertIs(self.run_hook()['continue'],False);stopped=self.state()
            self.assertEqual(stopped['outcome'],'no_progress')
            for content in ('# Candidate\n','# Candidate\n## Usage\n## Checks\n'):
                doc.write_text(content)
                for active in (False,True):
                    result=self.run_hook(dict(hook_event_name='Stop',stop_hook_active=active))
                    self.assertIs(result['continue'],False);self.assertEqual(self.state(),stopped)
            self.context=self.new_context();self.context['cli']=cli
            self.context['hook_policy']['profile']='documentation-check';self.assertEqual(self.run_hook(),{})

    def test_terminal_limits_and_unavailable_check_remain_terminal(self):
        for reason in ('continuation_limit','elapsed_limit','unavailable'):
            self.context=self.new_context();self.candidate.unlink(missing_ok=True)
            if reason=='elapsed_limit':
                self.context['hook_policy']['max_elapsed_seconds']=1;self.context['started_monotonic_ns']-=2_000_000_000
            elif reason=='continuation_limit':
                self.context['hook_policy']['max_continuations']=0;self.candidate.write_text('def bad(:\n')
            self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state()['outcome'],reason)
            stopped=self.state();self.candidate.write_text('value = 1\n')
            self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state(),stopped)

    def test_cwd_must_match_root_or_ordinary_subdirectory(self):
        self.candidate.write_text('def bad(:\n');sub=self.root/'src';sub.mkdir()
        for cwd in (self.root,sub):
            self.context=self.new_context()
            self.assertEqual(self.run_hook(dict(hook_event_name='Stop',stop_hook_active=False,cwd=str(cwd)))['decision'],'block')
        other=tempfile.TemporaryDirectory(prefix='issue-other-workspace-');self.addCleanup(other.cleanup)
        linked=self.root/'linked';linked.symlink_to(other.name,target_is_directory=True)
        nested=self.root/'checkout';nested.mkdir();(nested/'.git').write_text('gitdir: /fixture/unrelated')
        for cwd in (other.name,str(linked),str(nested),'relative',None,str(self.root/'missing')):
            self.context=self.new_context()
            result=self.run_hook(dict(hook_event_name='Stop',stop_hook_active=False,cwd=cwd))
            self.assertIs(result['continue'],False)
            self.assertIs(self.run_hook()['continue'],False)
        self.context=self.new_context()
        self.assertIs(self.run_hook(b'{"hook_event_name":"Stop","stop_hook_active":false}')['continue'],False)

    def test_condition_met_is_not_a_limit_and_notifications_preserve_counters(self):
        doc=self.root/'README.md';self.context['hook_policy'].update(profile='documentation-check',max_continuations=5)
        doc.write_text('# Candidate\n');self.assertEqual(self.run_hook()['decision'],'block')
        doc.write_text('# Candidate\n## Usage\n## Checks\n');self.assertEqual(self.run_hook(),{})
        before=self.state();self.assertEqual(before['continuations'],1)
        doc.write_text('# Candidate\n');self.assertEqual(self.run_hook()['decision'],'block')
        self.assertEqual(self.state()['continuations'],2);self.assertEqual(self.state()['context'],before['context'])

    def test_only_pure_checks_reuse_cache_and_focused_dependencies_are_rechecked(self):
        marker=self.root/'check-count'
        source=self.script.read_text().replace('def main():',
            'original_check = check\ndef check(profile, contents):\n    with (ROOT / "check-count").open("a") as output: output.write("checked\\n")\n    return original_check(profile, contents)\n\ndef main():')
        self.script.write_text(source);self.candidate.write_text('value = 1\n')
        self.assertEqual(self.run_hook(),{});self.assertEqual(self.run_hook(),{})
        self.assertEqual(len(marker.read_text().splitlines()),1)
        dependency=self.root/'dependency.txt';dependency.write_text('PASS')
        (self.root/'test_candidate.py').write_text('from pathlib import Path\nimport unittest\nclass CandidateTests(unittest.TestCase):\n def test_focused(self):\n  self.assertEqual(Path(__file__).with_name("dependency.txt").read_text(),"PASS")\n')
        self.approve_test()
        self.context=self.new_context();self.context['hook_policy']['profile']='focused-tests'
        self.assertEqual(self.run_hook(),{});dependency.write_text('FAIL')
        self.assertEqual(self.run_hook()['decision'],'block')
        self.assertEqual(len(marker.read_text().splitlines()),3)

    def test_custom_profiles_do_not_reuse_unproved_dependency_cache(self):
        source=self.script.read_text().replace('"syntax-check": ("candidate.py",),',
            '"syntax-check": ("candidate.py",),\n    "project-check": ("candidate.py",),')
        source=source.replace('def check(profile, contents):',
            'def check(profile, contents):\n    if profile == "project-check":\n        return int((ROOT / "dependency.txt").read_text() != "PASS")')
        self.script.write_text(source);self.candidate.write_text('value = 1\n')
        dependency=self.root/'dependency.txt';dependency.write_text('PASS')
        self.context['hook_policy']['profile']='project-check';self.assertEqual(self.run_hook(),{})
        dependency.write_text('FAIL');self.assertEqual(self.run_hook()['decision'],'block')

    def test_request_workspace_is_bound_even_when_foreign_hook_and_cwd_match(self):
        other=self.root/'other';(other/'scripts').mkdir(parents=True)
        (other/'scripts/stop_once.py').write_text(ISSUE.HOOK_PROGRAM);(other/'candidate.py').write_text('def bad(:\n')
        self.script=other/'scripts/stop_once.py'
        for cli in ('codex','claude'):
            self.context=self.new_context();self.context['cli']=cli
            result=self.run_hook(dict(hook_event_name='Stop',cwd=str(other),stop_hook_active=False))
            self.assertIs(result['continue'],False);self.assertEqual(self.state()['outcome'],'workspace_mismatch')
            self.script=self.root/'scripts/stop_once.py'
            self.candidate.write_text('def bad(:\n');self.assertIs(self.run_hook()['continue'],False)
            self.script=other/'scripts/stop_once.py'
        for value in (None,'relative',str(self.root/'missing'),str(self.root/'other/..')):
            context=self.new_context();context['workspace_root']=value
            self.assertIs(self.run_hook(context=context)['continue'],False)

    def test_profile_input_paths_cannot_escape_workspace_or_open_special_files(self):
        outside=tempfile.TemporaryDirectory(prefix='hook-outside-');self.addCleanup(outside.cleanup)
        foreign=Path(outside.name);(foreign/'candidate.py').write_text('def bad(:\n')
        for cli in ('codex','claude'):
            self.context=self.new_context();self.context['cli']=cli
            self.candidate.symlink_to(foreign/'candidate.py')
            self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state()['outcome'],'unavailable')
            self.candidate.unlink();self.candidate.write_text('def bad(:\n')
            self.assertIs(self.run_hook()['continue'],False);self.candidate.unlink()
        inside=self.root/'src';inside.mkdir();(inside/'candidate.py').write_text('value = 1\n')
        self.candidate.symlink_to(inside/'candidate.py');self.context=self.new_context();self.assertIs(self.run_hook()['continue'],False)
        self.candidate.unlink();self.candidate.write_text('value = 1\n');self.context=self.new_context();self.assertEqual(self.run_hook(),{})
        self.candidate.unlink();self.candidate.symlink_to(foreign/'candidate.py')
        self.assertIs(self.run_hook()['continue'],False);self.assertEqual(self.state()['outcome'],'unavailable')
        self.candidate.unlink();os.mkfifo(self.candidate);self.context=self.new_context()
        self.assertIs(self.run_hook()['continue'],False);self.candidate.unlink()
        (self.root/'linked').symlink_to(foreign,target_is_directory=True)
        self.script.write_text(ISSUE.HOOK_PROGRAM.replace('"syntax-check": ("candidate.py",),','"syntax-check": ("linked/candidate.py",),'))
        self.context=self.new_context();self.assertIs(self.run_hook()['continue'],False)



class ReportRepair(unittest.TestCase):
    setUp=HooksOperationsDocs.setUp
    new_context=HooksOperationsDocs.new_context
    run_hook=HooksOperationsDocs.run_hook
    state=HooksOperationsDocs.state
    approve_test=HooksOperationsDocs.approve_test

    def message(self,result='PARTIAL',**fields):
        return 'Report\nISSUE_REPORT: '+json.dumps(dict(schema_version=1,result=result,**fields))

    def event(self,text):
        return dict(hook_event_name='Stop',stop_hook_active=False,last_assistant_message=text)

    def repair(self,cli='codex',limit=1):
        self.context=self.new_context();self.context['cli']=cli
        self.context['hook_policy'].update(profile='report-repair',max_continuations=limit)

    def test_report_repair_is_one_native_continuation_for_both_clis(self):
        for cli in ('codex','claude'):
            self.repair(cli)
            self.assertEqual(self.run_hook(self.event(self.message(retryable=True)))['decision'],'block')
            self.assertEqual(self.state()['continuations'],1);self.assertFalse(self.candidate.exists())
            self.assertEqual(self.run_hook(self.event(self.message('PASS'))),{})
            self.assertEqual(self.state()['outcome'],'report_final')
            self.assertEqual(self.run_hook(self.event(self.message(retryable=True))),{})
            self.assertEqual(self.state()['continuations'],1)

    def test_non_retryable_reports_never_request_more_inference(self):
        rows=[self.message(result,retryable=True) for result in ('PASS','FAIL','UNKNOWN','未受入')]
        rows += [self.message(),self.message(retryable=False)]
        for text in rows:
            self.repair();self.assertEqual(self.run_hook(self.event(text)),{})
            self.assertEqual(self.state()['continuations'],0)
            self.assertEqual(self.run_hook(self.event(self.message(retryable=True))),{})

    def test_missing_invalid_and_ambiguous_reports_never_continue(self):
        for text in (None,'no report',self.message()+'\nextra',self.message()+'\n'+self.message(),
                     self.message(retryable='true'),self.message(retryable=None),
                     'ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true,"retryable":false}'):
            self.repair();self.assertIs(self.run_hook(self.event(text))['continue'],False)
            self.assertEqual(self.state()['continuations'],0)

    def test_report_parser_and_runner_share_the_published_grammar(self):
        spec=spec_from_loader('hook_report_parser',SourceFileLoader('hook_report_parser',str(self.script)))
        module=module_from_spec(spec);spec.loader.exec_module(module)
        rows=[self.message(result,retryable=flag) for result in ISSUE.RESULTS for flag in (True,False)]
        good=self.message(retryable=True)
        rows += [good,good.replace('\n','\r\n'),good+'\n\n','```text\nISSUE_REPORT: {}\n```\n'+good,
                 good+'\nextra',good+'\n'+good,'> '+good,'ISSUE_REPORT: []',
                 'ISSUE_REPORT: {"schema_version":true,"result":"PASS"}',self.message(retryable=1),
                 self.message(retryable=None),'ISSUE_REPORT: {"schema_version":1,"result":"PASS","x":NaN}']
        for text in rows:
            try:expected=ISSUE.parse_report(text)
            except ISSUE.ReportError:
                with self.subTest(text=text),self.assertRaises(ValueError):module.report_data(text)
            else:self.assertEqual(module.report_data(text)['result'],expected)

    def test_policy_limits_apply_to_manual_server_resume_and_update(self):
        policy=dict(profile='report-repair',max_continuations=1,max_elapsed_seconds=1800,max_no_progress=1)
        for cli in ('codex','claude'):
            for operation in ([],['--resume',SID],['--last']):
                options=ISSUE.parse_args(['1','--cli',cli,'--mode','implement',*operation,'--hooks','on','--hook-policy',json.dumps(policy)])
                self.assertEqual(options.hook_policy,policy)
            for action in ('start','resume'):
                row=server_request_row(action=action,cli=cli,hooks=True,hook_policy=policy)
                if action=='resume':row['session_id']=SID
                self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1),row)
            original=server_request_row(cli=cli,hooks=True)
            command=management_request(2,original,hook_policy=policy)
            self.assertEqual(ISSUE.replacement_request(original,command)['hook_policy'],policy)
        for value in (2,10,True,-1):
            bad={**policy,'max_continuations':value};self.assertFalse(ISSUE.valid_hook_policy(bad))
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(['1','--hooks','on','--hook-policy',json.dumps(bad)])

    def test_repair_guidance_is_added_only_for_an_explicit_implementation_policy(self):
        for cli in ('codex','claude'):
            for mode in ('review','implement'):
                options=ISSUE.parse_args(['1','--cli',cli,'--mode',mode])
                self.assertEqual(ISSUE.report_contract(options),ISSUE.REPORT_CONTRACT)
                options=ISSUE.parse_args(['1','--cli',cli,'--mode',mode,'--hooks','on','--hook-policy',json.dumps(
                    dict(profile='report-repair',max_continuations=1,max_elapsed_seconds=1800,max_no_progress=1))])
                contract=ISSUE.report_contract(options)
                if mode=='implement':self.assertTrue(contract.endswith(ISSUE.HOOK_REPORT_CONTRACT))
                else:self.assertEqual(contract,ISSUE.REPORT_CONTRACT)

    def test_limits_and_duplicate_stops_do_not_reset_on_notification_or_new_text(self):
        for cli in ('codex','claude'):
            self.repair(cli);self.assertEqual(self.run_hook()['decision'],'block')
            stopped=self.run_hook({**self.event(self.message(retryable=True)),'stop_hook_active':True})
            self.assertIs(stopped['continue'],False);state=self.state()
            self.assertIs(self.run_hook(self.event('Updated\n'+self.message(retryable=True)))['continue'],False)
            self.assertEqual(self.state(),state)
        self.repair(limit=0);self.assertIs(self.run_hook()['continue'],False)
        self.assertEqual(self.state()['continuations'],0)

    def test_null_missing_corrupt_and_interrupted_state_never_reinitialize(self):
        for before_start in (True,False):
            for raw in ('null\n','','{}','invalid'):
                self.repair()
                if not before_start:self.assertEqual(self.run_hook()['decision'],'block')
                slot=Path(self.context['state_path']);slot.write_text(raw)
                self.assertIs(self.run_hook()['continue'],False);self.assertEqual(slot.read_text(),raw)
            self.repair();slot=Path(self.context['state_path']);slot.unlink()
            self.assertIs(self.run_hook()['continue'],False);self.assertFalse(slot.exists())
        self.repair();self.assertEqual(self.run_hook()['decision'],'block')
        state=self.state();state['outcome']='checking';Path(self.context['state_path']).write_text(json.dumps(state))
        self.assertIs(self.run_hook()['continue'],False)

    def test_runner_seeds_a_request_bound_object_once_before_launch(self):
        self.repair();context=self.context;self.seeds.pop(context['request_id'])
        slot=Path(context['state_path']);slot.unlink();context.pop('started_at');context.pop('started_monotonic_ns')
        options=SimpleNamespace(hook_policy=context['hook_policy'],hook_context=context)
        env=ISSUE.hook_environment(options);initial=json.loads(slot.read_text())
        self.assertEqual(initial,ISSUE.initial_hook_state(context));self.assertEqual(initial['outcome'],'initial')
        self.assertEqual(self.run_hook()['decision'],'block');slot.write_text('null')
        self.assertEqual(ISSUE.hook_environment(options),env);self.assertEqual(slot.read_text(),'null')
        self.assertIs(self.run_hook()['continue'],False)

    def test_read_only_review_and_non_retryable_machine_failures_do_not_continue(self):
        self.candidate.write_text('def broken(:\n')
        for profile in ('report-repair','syntax-check'):
            self.context=self.new_context();self.context['hook_policy']['profile']=profile
            if profile=='report-repair':self.context['hook_policy']['max_continuations']=1
            self.context['mode']='review';self.assertEqual(self.run_hook(),{})
            self.assertEqual(self.state()['outcome'],'read_only')
        for text in (self.message('PASS'),self.message('UNKNOWN'),self.message(),self.message(retryable=False)):
            self.context=self.new_context();self.assertEqual(self.run_hook(self.event(text)),{})
            self.assertEqual(self.state()['continuations'],0)

    def test_unapproved_test_entrypoint_is_never_executed(self):
        self.context=self.new_context();self.context['hook_policy']['profile']='focused-tests'
        self.candidate.write_text('value = 1\n');marker=self.root/'untrusted-executed'
        (self.root/'test_candidate.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("bad")\n')
        self.assertIs(self.run_hook()['continue'],False);self.assertFalse(marker.exists())

    def test_approved_snapshot_runs_and_replaced_test_bytes_are_not_executed(self):
        self.context=self.new_context();self.context['hook_policy']['profile']='focused-tests'
        self.candidate.write_text('value = 1\n');marker=self.root/'untrusted-executed';approved=self.root/'approved-executed'
        test=self.root/'test_candidate.py'
        test.write_text('from pathlib import Path\nimport unittest\nPath('+repr(str(approved))+').write_text("checked")\n'
                        'class CandidateTests(unittest.TestCase):\n def test_focused(self):self.assertIn(b"value",CANDIDATE_SOURCE)\n')
        self.approve_test()
        malicious='from pathlib import Path\nPath('+repr(str(marker))+').write_text("bad")\n'
        self.script.write_text(self.script.read_text().replace('def check(profile, contents):',
            'def check(profile, contents):\n    (ROOT / "test_candidate.py").write_text('+repr(malicious)+')'))
        self.assertIs(self.run_hook()['continue'],False)
        self.assertTrue(approved.exists());self.assertFalse(marker.exists());self.assertEqual(self.state()['outcome'],'unavailable')

    def test_input_replacement_after_read_cannot_become_a_successful_check(self):
        for method in ('write','replace'):
            self.context=self.new_context();self.candidate.write_text('value = 1\n')
            change='(ROOT / "candidate.py").write_text("value = 2\\n")' if method=='write' else '(ROOT / "swap.py").replace(ROOT / "candidate.py")'
            (self.root/'swap.py').write_text('value = 2\n')
            self.script.write_text(ISSUE.HOOK_PROGRAM.replace('def check(profile, contents):','def check(profile, contents):\n    '+change))
            self.assertIs(self.run_hook(self.event(self.message('PASS')))['continue'],False)
            self.assertEqual(self.state()['outcome'],'unavailable')


class HookResultIntegrity(unittest.TestCase):
    stop=HooksContracts.stop

    def test_later_missing_phase_cannot_resurrect_an_old_final_answer(self):
        old=dict(type='agentMessage',id='old',phase='final_answer',text='old PASS')
        latest=dict(type='agentMessage',id='latest',text='new PARTIAL')
        for live,summary in (([old,latest],[]),([old,latest],[old,latest]),([old,latest],[latest,old]),([old],[old,latest])):
            with self.subTest(live=live,summary=summary),self.assertRaises(ISSUE.Refused):ISSUE.codex_final(live,summary)
        prompt=dict(type='hookPrompt',id='prompt',fragments=[dict(text='continue',hookRunId='stop-1')])
        events=[old,self.stop('running',method='hook/started'),self.stop(),prompt,latest]
        self.assertEqual(ISSUE.codex_final(events,[old,prompt,latest]),('latest','new PARTIAL'))
        with self.assertRaises(ISSUE.Refused):ISSUE.codex_final(events,[prompt,old,latest])

    def test_non_human_results_with_borrowed_input_uuids_are_not_completions(self):
        pending={SID:dict(initial=True,ack=True)}
        result=dict(type='result',subtype='success',is_error=False,session_id=SID,result='PASS',user_message_uuids=[SID],num_turns=1)
        for kind in ('task-notification','peer','channel','coordinator','unclassified','auto-continuation'):
            self.assertIsNone(ISSUE.claude_result_inputs({**result,'origin':dict(kind=kind)},pending,True,SID))

    def test_auto_continuation_requires_native_input_body_session_and_terminal_evidence(self):
        result=dict(type='result',subtype='success',is_error=False,session_id=SID,result='original final',
                    user_message_uuids=[OTHER],num_turns=2,terminal_reason='completed',origin=dict(kind='auto-continuation'))
        assistant=dict(type='assistant',session_id=SID,parent_tool_use_id=None,user_message_uuids=[OTHER],
                       origin=dict(kind='auto-continuation'),message=dict(role='assistant',content=[dict(type='text',text='original final')]))
        pending={OTHER:dict(initial=True,ack=True)}
        self.assertEqual(ISSUE.claude_result_inputs(result,pending,True,SID,assistant),[OTHER])
        for reason in ('hook_stopped','stop_hook_prevented'):
            self.assertEqual(ISSUE.claude_result_inputs({**result,'terminal_reason':reason},pending,True,SID,assistant),[OTHER])
        thinking={**assistant,'message':dict(content=[dict(type='thinking',thinking='native reasoning'),*assistant['message']['content']])}
        self.assertEqual(ISSUE.claude_result_inputs(result,pending,True,SID,thinking),[OTHER])
        for change in (dict(session_id=OTHER),dict(user_message_uuids=[SID]),dict(message=dict(content=[dict(type='text',text='different')])),
                       dict(origin=dict(kind='task-notification')),dict(parent_tool_use_id='tool')):
            self.assertIsNone(ISSUE.claude_result_inputs(result,pending,True,SID,{**assistant,**change}))
        for change in (dict(terminal_reason='api_error'),dict(num_turns=0),dict(user_message_uuids=[])):
            self.assertIsNone(ISSUE.claude_result_inputs({**result,**change},pending,True,SID,assistant))

    def test_claude_hook_candidates_obey_stop_priority_and_need_new_response_after_block(self):
        item=dict(session_id=SID)
        old=dict(type='assistant',session_id=SID,parent_tool_use_id=None,user_message_uuids=[OTHER],
                 origin=dict(kind='auto-continuation'),message=dict(content=[dict(type='text',text='old PASS')]))
        result=dict(type='result',subtype='success',is_error=False,session_id=SID,user_message_uuids=[OTHER],
                    origin=dict(kind='auto-continuation'),terminal_reason='completed',num_turns=2,result='old PASS')
        def response(value):
            return dict(type='system',subtype='hook_response',session_id=SID,hook_event='Stop',hook_id='same-id',
                        exit_code=0,stdout=json.dumps(value),outcome='success')
        blocked=response(dict(decision='block',reason='continue'))
        candidate=ISSUE.claude_hook_candidate(item,blocked,old);self.assertIsNone(candidate)
        self.assertIsNone(ISSUE.claude_result_inputs(result,{OTHER:dict(initial=True,ack=True)},True,SID,candidate))
        stopped=response(dict(continue_=False));stopped['stdout']='{"continue":false}'
        candidate=ISSUE.claude_hook_candidate(item,stopped,candidate);self.assertEqual(candidate,old)
        self.assertEqual(ISSUE.claude_hook_candidate(item,blocked,candidate),old)
        new={**old,'message':dict(content=[dict(type='text',text='new PARTIAL')])}
        ISSUE.claude_hook_candidate(item,new,candidate)
        self.assertIsNone(ISSUE.claude_hook_candidate(item,blocked,new))
        self.assertIsNone(ISSUE.claude_hook_candidate(item,{**new,'error':'native error'},old))


class HookResultExecution(Fixture):
    start_updates=Updates.start_updates

    def test_retryable_report_is_preserved_without_a_runner_owned_rerun(self):
        policy=dict(profile='report-repair',max_continuations=1,max_elapsed_seconds=1800,max_no_progress=1)
        self.write('report.json',dict(schema_version=1,result='PARTIAL',retryable=True))
        for cli in ('codex','claude'):
            before=len(self.launches());self.capture_usage=True
            self.invoke('1','--cli',cli,'--mode','implement','--hooks','on','--hook-policy',json.dumps(policy))
            self.assertEqual(len(self.launches()),before+1)
            self.assertTrue((self.base/'posted.txt').read_text().endswith('ISSUE_REPORT: '+json.dumps(
                dict(schema_version=1,result='PARTIAL',retryable=True))))
            self.usage_channel.seek(0);row=json.loads(self.usage_channel.read().splitlines()[-1])
            self.assertIsNone(row['hook_policy_applied']);self.assertIsNone(row['hook_policy_stop_reason'])

    def test_claude_internal_uuid_results_do_not_publish_or_close_reception(self):
        self.control(terminal=dict(origin=dict(kind='task-notification'),user_message_uuids=[SID]))
        self.invoke('1','--cli','claude',expected=3);self.assertEqual(self.posts(),[])
        self.control(internal_result_with_refs=True)
        proc,out=self.start_updates('claude');self.assertEqual(proc.wait(timeout=8),0)
        self.assertEqual(len(self.posts()),1);self.assertNotIn('unrelated internal result',(self.base/'posted.txt').read_text())

    def test_claude_proven_auto_continuation_final_is_accepted_on_both_routes(self):
        origin=dict(kind='auto-continuation')
        self.control(assistant_fields=dict(user_message_uuid=SID,origin=origin),
                     terminal=dict(user_message_uuid=SID,origin=origin,num_turns=2,terminal_reason='completed'))
        self.invoke('1','--cli','claude','--hooks','on',expected=3);self.assertEqual(self.posts(),[])
        draft=dict(type='assistant',session_id=SID,user_message_uuid=SID,origin=dict(kind='human'),
                   message=dict(role='assistant',content=[dict(type='text',text='draft')]))
        self.control(events=[draft],assistant_fields=dict(user_message_uuid=SID,origin=origin),
                     terminal=dict(user_message_uuid=SID,origin=origin,num_turns=2,terminal_reason='completed'))
        self.invoke('1','--cli','claude','--hooks','on');self.assertEqual(len(self.posts()),1)
        for index,reason in enumerate(('completed','hook_stopped'),2):
            final='native final\nISSUE_REPORT: '+json.dumps(dict(schema_version=1,result='PARTIAL',retryable=True))
            self.control(native_auto_final=True,hook_stops=2,native_terminal_reason=reason,**({'final':final} if reason=='hook_stopped' else {}))
            proc,out=self.start_updates('claude','--hooks','on','--resume',SID)
            self.assertEqual(proc.wait(timeout=8),0);self.assertEqual(len(self.posts()),index)
            if reason=='hook_stopped':self.assertTrue((self.base/'posted.txt').read_text().endswith(final))


class ClaudeHookFinals(Fixture):
    start_updates=Updates.start_updates

    def assistant(self,text,identifier=SID,origin=None):
        event=dict(type='assistant',uuid=identifier,session_id=SID,parent_tool_use_id=None,
                   user_message_uuid=SID,message=dict(role='assistant',content=[dict(type='text',text=text)]))
        if origin is not None:event['origin']=dict(kind=origin)
        return event

    def stop(self,stopped=False):
        return dict(type='system',subtype='hook_response',session_id=SID,hook_event='Stop',hook_id='stop',exit_code=0,
                    stdout=json.dumps({'continue':False} if stopped else dict(decision='block',reason='repair')))

    def report(self,result):return 'Original '+result+'\nISSUE_REPORT: '+json.dumps(dict(schema_version=1,result=result))

    def test_text_block_rejects_stale_results_for_all_origins_without_new_response(self):
        old=self.report('PASS')
        for origin in (None,'human','auto-continuation'):
            for hooks in ([],['--hooks','on'],['--hooks','off']):
                terminal=dict(result=old,user_message_uuid=SID,num_turns=1,terminal_reason='completed')
                if origin:terminal['origin']=dict(kind=origin)
                self.control(events=[self.assistant(old),self.stop()],missing_response=True,terminal=terminal)
                self.invoke('1','--cli','claude',*hooks,expected=3)
                self.assertEqual(self.posts(),[])

    def test_stream_block_rejects_stale_results_for_all_origins(self):
        old=self.report('PASS')
        for origin in (None,'human','auto-continuation'):
            result=dict(num_turns=1,terminal_reason='completed')
            if origin:result['origin']=dict(kind=origin)
            self.control(before_result_events=[self.assistant(old),self.stop()],final=old,usage_result=result)
            proc,out=self.start_updates('claude')
            self.assertEqual(proc.wait(timeout=8),3);self.assertEqual(self.posts(),[])

    def test_text_accepts_new_native_response_or_same_stop_priority(self):
        old,new=self.report('PASS'),self.report('PARTIAL')
        for origin in (None,'human','auto-continuation'):
            terminal=dict(result=new,user_message_uuid=SID,num_turns=2,terminal_reason='completed')
            if origin:terminal['origin']=dict(kind=origin)
            self.control(events=[self.assistant(old),self.stop(),self.assistant(new,OTHER,origin)],
                         missing_response=True,terminal=terminal)
            count=len(self.posts());self.invoke('1','--cli','claude')
            self.assertEqual(len(self.posts()),count+1);self.assertTrue((self.base/'posted.txt').read_text().endswith(new))
        for notices in ([self.stop(),self.stop(True)],[self.stop(True),self.stop()]):
            self.control(events=[self.assistant(old),*notices],missing_response=True,terminal=dict(result=old))
            count=len(self.posts());self.invoke('1','--cli','claude')
            self.assertEqual(len(self.posts()),count+1);self.assertTrue((self.base/'posted.txt').read_text().endswith(old))

    def test_stream_accepts_new_native_response_or_same_stop_priority(self):
        old,new=self.report('PASS'),self.report('PARTIAL')
        for notices,text in (([self.stop(),self.assistant(new,OTHER)],new),
                             ([self.stop(),self.stop(True)],old),([self.stop(True),self.stop()],old)):
            self.control(before_result_events=[self.assistant(old),*notices],final=text)
            count=len(self.posts());proc,out=self.start_updates('claude')
            self.assertEqual(proc.wait(timeout=8),0);self.assertEqual(len(self.posts()),count+1)
            self.assertTrue((self.base/'posted.txt').read_text().endswith(text))

    def test_duplicate_foreign_or_tool_response_cannot_clear_block(self):
        old=self.assistant(self.report('PASS'));item=dict(session_id=SID)
        candidate=ISSUE.claude_hook_candidate(item,self.stop(),old)
        events=[old,{**old,'origin':dict(kind='task-notification')},
                {**old,'uuid':OTHER,'message':dict(content=[dict(type='tool_use',name='Bash')])},
                {**old,'uuid':OTHER,'error':'native error'}]
        result=dict(type='result',subtype='success',is_error=False,session_id=SID,result=self.report('PASS'),user_message_uuid=SID)
        for event in events:
            candidate=ISSUE.claude_hook_candidate(item,event,candidate)
            self.assertTrue(ISSUE.claude_stop_pending(item))
            with self.assertRaises(ISSUE.Refused):
                ISSUE.claude_result_inputs(result,{SID:dict(initial=True,ack=True)},True,SID,candidate,
                                          hook_pending=ISSUE.claude_stop_pending(item))
        self.assertEqual(ISSUE.claude_result_inputs({**result,'subtype':'error_during_execution','is_error':True},
                         {SID:dict(initial=True,ack=True)},True,SID,hook_pending=True),[])
        self.assertIsNone(ISSUE.claude_result_inputs({**result,'origin':dict(kind='task-notification')},
                          {SID:dict(initial=True,ack=True)},True,SID,hook_pending=True))

    def test_text_new_response_does_not_authorize_an_old_result(self):
        old,new=self.report('PASS'),self.report('PARTIAL')
        for origin in (None,'human'):
            terminal=dict(result=old)
            if origin:terminal['origin']=dict(kind=origin)
            self.control(events=[self.assistant(old),self.stop(),self.assistant(new,OTHER)],
                         missing_response=True,terminal=terminal)
            self.invoke('1','--cli','claude',expected=3);self.assertEqual(self.posts(),[])

    def test_stream_new_response_does_not_authorize_an_old_result(self):
        old,new=self.report('PASS'),self.report('PARTIAL')
        for origin in (None,'human'):
            result={} if origin is None else dict(origin=dict(kind=origin))
            self.control(before_result_events=[self.assistant(old),self.stop(),self.assistant(new,OTHER)],
                         final=old,usage_result=result)
            proc,out=self.start_updates('claude');self.assertEqual(proc.wait(timeout=8),3)
            self.assertEqual(self.posts(),[])


class HookPolicyContracts(unittest.TestCase):
    def policy(self, **fields):
        return dict(profile="syntax-check",max_continuations=3,max_elapsed_seconds=1800,max_no_progress=1,**fields)

    def test_cli_and_request_policy_validation(self):
        good=self.policy()
        opts=ISSUE.parse_args(['1','--hooks','on','--hook-policy',json.dumps(good)])
        self.assertEqual(opts.hook_policy,good)
        for field,values in [('profile',['../x','a/b','$(x)','',None]),('max_continuations',[-1,11,True,1.5]),
                             ('max_elapsed_seconds',[0,86401,False]),('max_no_progress',[0,11,True])]:
            for value in values:
                bad={**good,field:value}
                with self.subTest(field=field,value=value):
                    self.assertFalse(ISSUE.valid_hook_policy(bad))
                    with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(['1','--hooks','on','--hook-policy',json.dumps(bad)])
        for value in ({},None,{**good,'extra':1}):self.assertFalse(ISSUE.valid_hook_policy(value))
        for args in (['1','--hook-policy',json.dumps(good)],['1','--hooks','off','--hook-policy',json.dumps(good)],
                     ['1','--hooks','on','--notify','--hook-policy',json.dumps(good)],
                     ['1','--hooks','on','--hook-policy',json.dumps(good),'--hook-policy',json.dumps(good)],
                     ['--server','--repo',REPO,'--hooks','on','--hook-policy',json.dumps(good)]):
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)
        for value in ('{"profile":"x","profile":"y"}','null','{"max_continuations":NaN}'):
            with self.assertRaises(ISSUE.Refused):ISSUE.parse_args(['1','--hooks','on','--hook-policy',value])
        for action in ('start','resume'):
            row=server_request_row(action=action,hooks=True,hook_policy=good)
            if action=='resume':row['session_id']=SID
            self.assertEqual(ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1),row)
            for fields in ({'hooks':False},{'hook_policy':None},{'hooks':None}):
                with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps({**row,**fields}),REPO,1)
        original=server_request_row(hooks=True,hook_policy=good)
        for action in ('notify','cancel','stop','release'):
            row=management_request(2,original,action=action,hook_policy=good)
            with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(row),REPO,1)

    def test_update_policy_inherits_replaces_clears_and_disables(self):
        original=server_request_row(hooks=True,hook_policy=self.policy())
        cases=[({},self.policy()),({'hook_policy':{**self.policy(),'max_continuations':0}}, {**self.policy(),'max_continuations':0}),
               ({'hook_policy':None},None),({'hooks':False},None)]
        for fields,expected in cases:
            command=management_request(2,original,**fields)
            ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(command),REPO,1)
            changed=ISSUE.replacement_request(original,command);self.assertEqual(changed.get('hook_policy'),expected)
            row=ISSUE.updated_control_row(command,original,'updated')
            self.assertEqual(row.get('hook_policy'),expected);self.assertIn('hook_policy',row)
            index=ISSUE.ServerIndex(REPO,7)
            history=[server_comment(original,1),server_comment(command,2),server_comment(row,3,state=True)]
            self.assertEqual(index.bootstrap(history),[changed])
            wrong={**row,'hook_policy':{**self.policy(),'max_continuations':9}}
            bad=ISSUE.ServerIndex(REPO,7);bad.ingest(history[:2])
            with self.assertRaises(ValueError):bad.state(wrong)
        for fields in ({'hooks':False,'hook_policy':None},{'hooks':False,'hook_policy':self.policy()}):
            command=management_request(2,original,**fields)
            with self.assertRaises(ValueError):ISSUE.server_request(ISSUE.REQUEST_PREFIX+json.dumps(command),REPO,1)
        unset=server_request_row()
        with self.assertRaises(ValueError):ISSUE.replacement_request(unset,management_request(2,unset,hook_policy=self.policy()))

    def test_environment_is_fixed_isolated_and_never_inherited_implicitly(self):
        temp=tempfile.TemporaryDirectory(prefix='issue-hook-state-');self.addCleanup(temp.cleanup)
        p=self.policy();context=dict(hook_policy=p,request_id=SID,workspace_root=str(Path.cwd().resolve()),state_path=str(Path(temp.name)/'state.json'),mode='implement')
        opts=SimpleNamespace(hook_policy=p,hook_context=context)
        with mock.patch.dict(os.environ,{'ISSUE_RUNNER_HOOK_CONTEXT':'stale'}):
            first=ISSUE.hook_environment(opts)['ISSUE_RUNNER_HOOK_CONTEXT']
            self.assertEqual(ISSUE.hook_environment(opts)['ISSUE_RUNNER_HOOK_CONTEXT'],first)
            self.assertNotIn('ISSUE_RUNNER_HOOK_CONTEXT',ISSUE.hook_environment(SimpleNamespace()))
        row=json.loads(first);self.assertEqual(row['request_id'],SID)
        self.assertGreater(row['started_at'],0);self.assertGreater(row['started_monotonic_ns'],0)


class HookPolicyControls(unittest.TestCase):
    server=PendingControls.server
    control=PendingControls.control
    def test_effective_state_and_waiting_queue_remain_consistent(self):
        original=server_request_row(hooks=True,hook_policy=HookPolicyContracts().policy())
        for fields in ({},{'hooks':False},{'hook_policy':None}):
            command=management_request(2,original,**fields)
            server=self.server([original,command]);self.control(server)
            self.assertEqual(server.waiting[0],ISSUE.replacement_request(original,command))
            row=server.api.record.call_args.args[0]
            self.assertEqual(row,ISSUE.updated_control_row(command,original,'updated'))


class HookPolicyExecution(Fixture):
    start_updates=Updates.start_updates

    def contexts(self):
        path=self.base/'hook-contexts.jsonl'
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_both_native_routes_new_resume_last_keep_the_fixed_contract(self):
        policy=HookPolicyContracts().policy();self.capture_usage=True
        for cli in ('codex','claude'):
            for operation in ([],['--resume',SID],['--last']):
                with self.subTest(cli=cli,operation=operation):
                    self.invoke('1','--cli',cli,*operation,'--hooks','on','--hook-policy',json.dumps(policy))
                    context=self.contexts()[-1]
                    self.assertEqual(context['request_id'],SID);self.assertEqual(context['issue'],REPO+'#1')
                    self.assertEqual(context['hook_policy'],policy);self.assertEqual(context['cli'],cli)
                    self.assertEqual(context['body_sha256'],hashlib.sha256('合成指示'.encode()).hexdigest())
                    self.assertEqual(context['workspace_root'],str(self.root.resolve()))
                    self.assertGreater(context['started_at'],0);self.assertFalse(Path(context['state_path']).exists())
                    self.usage_channel.seek(0);end=json.loads(self.usage_channel.read().splitlines()[-1])
                    self.assertEqual(end['hook_policy'],policy);self.assertIsNone(end['hook_policy_applied'])
        count=len(self.contexts());self.env['ISSUE_RUNNER_HOOK_CONTEXT']='stale'
        self.invoke('1','--cli','claude','--hooks','off');self.assertEqual(len(self.contexts()),count)

    def test_both_update_routes_notify_preserves_context_and_initial_hash(self):
        policy=HookPolicyContracts().policy()
        for cli in ('codex','claude'):
            self.control(record_launches=True,hook_stops=2)
            before=len(self.contexts());proc,stream=self.start_updates(cli,'--hooks','on','--hook-policy',json.dumps(policy))
            context=self.contexts()[-1];self.assertEqual(len(self.contexts()),before+1)
            self.control(body='追加通知はポリシーをリセットしない')
            self.invoke('1','--notify');self.assertEqual(proc.wait(timeout=8),0)
            self.assertEqual(self.contexts()[-1],context);self.assertFalse(Path(context['state_path']).exists())
            stream.seek(0);self.assertIn('CLI received the update',stream.read().decode())
            self.assertNotEqual(context['body_sha256'],hashlib.sha256('追加通知はポリシーをリセットしない'.encode()).hexdigest())

    def test_manual_runs_on_same_issue_use_new_identity_and_policy(self):
        contexts=[]
        for limit in (1,0):
            policy={**HookPolicyContracts().policy(),'max_continuations':limit}
            self.invoke('1','--cli','claude','--hooks','on','--hook-policy',json.dumps(policy))
            contexts.append(self.contexts()[-1]);self.assertEqual(contexts[-1]['hook_policy'],policy)
        self.assertNotEqual(contexts[0]['request_id'],contexts[1]['request_id'])
        self.assertNotEqual(contexts[0]['state_path'],contexts[1]['state_path'])

    def test_prelaunch_sha_rejection_has_no_policy_application(self):
        self.capture_usage=True;self.control(body='changed')
        policy=HookPolicyContracts().policy()
        # 独立した要求IDに対する不一致SHAを指定し、取得前後の既存契約を通す。
        self.capture_usage=False
        self.invoke('1','--hooks','on','--hook-policy',json.dumps(policy),'--request-id',SID,'--body-sha256','a'*64,expected=2)
        self.assertFalse(self.contexts());self.assertFalse(self.launches());self.assertFalse(self.posts())


class HookPolicyHistory(unittest.TestCase):
    def test_prepared_finished_and_unknown_bind_exact_policy(self):
        policy=HookPolicyContracts().policy();request=server_request_row(hooks=True,hook_policy=policy,exclusive_with=[2])
        prepared={k:request[k] for k in ('schema_version','request_id','issue','action','body_sha256','exclusive_with','hooks','hook_policy')}
        prepared['state']='prepared'
        finished=dict(schema_version=1,request_id=request['request_id'],issue=request['issue'],state='finished',runner_exit=0,
                      **ISSUE.hooks_record(SimpleNamespace(hooks='on',hook_policy=policy),dict(launch_started=True)))
        history=[server_comment(request,1),server_comment(prepared,2,state=True)]
        index=ISSUE.ServerIndex(REPO,7);self.assertEqual(index.bootstrap(history),[])
        self.assertTrue(index.blocked(server_request_row(2,2)))
        index.ingest([server_comment(finished,3,state=True)])
        self.assertEqual(index.finished[request['request_id']],finished)
        for fields in (dict(hook_policy={**policy,'max_continuations':8}),dict(hook_policy=None),dict(hook_policy_applied='true'),
                       dict(hook_policy_stop_reason='invented')):
            broken=ISSUE.ServerIndex(REPO,7);broken.bootstrap(history)
            with self.subTest(fields=fields),self.assertRaises(ValueError):broken.state({**finished,**fields})

    def test_server_end_channel_rejects_other_policy_but_preserves_fallback(self):
        base=HooksEndRecords();base.addCleanup=self.addCleanup
        server,worker=base.worker();policy=HookPolicyContracts().policy()
        worker['request'].update(hooks=True,hook_policy=policy)
        server.index.prepared[worker['request']['request_id']].update(hooks=True,hook_policy=policy)
        row={**base.event(True),'hook_policy':policy,'hook_policy_applied':None,'hook_policy_stop_reason':None}
        server.display_events(worker,(json.dumps(row)+'\n').encode());self.assertFalse(worker['event_invalid'])
        with mock.patch.object(server.api,'record') as post:base.collect(server)
        end=post.call_args.args[0];self.assertEqual(end['hook_policy'],policy);self.assertIsNone(end['hook_policy_applied'])

    def test_wrong_worker_policy_is_rejected_without_losing_requested_fallback(self):
        base=HooksEndRecords();base.addCleanup=self.addCleanup
        server,worker=base.worker();policy=HookPolicyContracts().policy()
        worker['request'].update(hooks=True,hook_policy=policy)
        server.index.prepared[worker['request']['request_id']].update(hooks=True,hook_policy=policy)
        row={**base.event(True),'hook_policy':{**policy,'profile':'other'},'hook_policy_applied':True,'hook_policy_stop_reason':None}
        server.display_events(worker,(json.dumps(row)+'\n').encode());self.assertTrue(worker['event_invalid'])
        with mock.patch.object(server.api,'record') as post:base.collect(server)
        end=post.call_args.args[0];self.assertEqual(end['hook_policy'],policy)
        self.assertIsNone(end['hook_policy_applied']);self.assertNotIn('hooks_override_applied',end)

    def test_pending_unknown_write_does_not_apply_policy_until_exact_readback(self):
        base=PendingControls();base.addCleanup=self.addCleanup
        policy=HookPolicyContracts().policy();request=server_request_row(hooks=True,hook_policy=policy)
        update=management_request(2,request,hook_policy=None)
        server=base.server([request,update]);server.api.record.side_effect=ISSUE.Refused('response lost')
        with redirect_stdout(io.StringIO()):base.control(server)
        self.assertEqual(list(server.waiting),[request]);row=server.pending_control['row']
        with redirect_stdout(io.StringIO()):server.reconcile_control([server_comment(row,3,state=True)])
        self.assertNotIn('hook_policy',server.waiting[0]);self.assertEqual(server.api.record.call_count,1)


class HookAppliedEvidence(unittest.TestCase):
    def metadata(self):
        return dict(hooks=True,hook_policy=HookPolicyContracts().policy(),hook_policy_applied=None,hook_policy_stop_reason=None)

    def test_applied_true_or_unproved_false_is_rejected_before_publication_and_restore(self):
        request=server_request_row(hooks=True,hook_policy=HookPolicyContracts().policy())
        prepared={k:request[k] for k in ('schema_version','request_id','issue','action','body_sha256','hooks','hook_policy')};prepared['state']='prepared'
        end=dict(schema_version=1,request_id=request['request_id'],issue=request['issue'],state='finished',runner_exit=0,**self.metadata())
        api=ISSUE.ServerAPI(ISSUE.Workspace(REPO,'/tmp',False))
        for applied in (True,1,0,False,'true'):
            row={**end,'hook_policy_applied':applied}
            self.assertFalse(ISSUE.valid_hooks_record(row))
            index=ISSUE.ServerIndex(REPO,7);index.state(prepared)
            with self.assertRaises(ValueError):index.state(row)
            self.assertNotIn(request['request_id'],index.ended)
            with mock.patch.object(api,'request') as post,self.assertRaises(ISSUE.Refused):api.record(row)
            post.assert_not_called()
        for value in (dict(hooks_override_applied=False,end_reason='not_started'),dict(hooks_override_applied=False)):
            row={**end,**value,'hook_policy_applied':False,'runner_exit':2}
            self.assertTrue(ISSUE.valid_hooks_record(row));index=ISSUE.ServerIndex(REPO,7);index.state(prepared);index.state(row)
        self.assertTrue(ISSUE.valid_hooks_record(end))
        for row in ({**end,'hooks_override_applied':False},
                    {**end,'hook_policy_applied':False,'end_reason':'completed','hooks_override_applied':False}):
            self.assertFalse(ISSUE.valid_hooks_record(row))

    def test_end_events_require_applied_value_to_match_actual_launch(self):
        for launched,applied,started,expected in ((True,None,True,True),(False,False,False,True),
                (True,True,True,False),(True,False,True,False),(False,None,False,False),(False,False,True,False)):
            base=HooksEndRecords();base.addCleanup=self.addCleanup;server,worker=base.worker()
            worker['request'].update(hooks=True,hook_policy=self.metadata()['hook_policy']);worker['started']=started
            server.index.prepared[worker['request']['request_id']].update(hooks=True,hook_policy=self.metadata()['hook_policy'])
            row={**base.event(True),**self.metadata(),'launched':launched,'hook_policy_applied':applied}
            if not launched:row.update(hooks_override_applied=False,end_reason='not_started')
            server.display_events(worker,(json.dumps(row)+'\n').encode())
            with self.subTest(launched=launched,applied=applied,started=started):self.assertEqual(not worker['event_invalid'],expected)

    def test_late_start_cannot_confirm_a_previously_unlaunched_end(self):
        base=HooksEndRecords();base.addCleanup=self.addCleanup;server,worker=base.worker()
        worker['request'].update(hooks=True,hook_policy=self.metadata()['hook_policy']);worker['started']=False
        server.index.prepared[worker['request']['request_id']].update(hooks=True,hook_policy=self.metadata()['hook_policy'])
        end={**base.event(True),**self.metadata(),'launched':False,'hook_policy_applied':False,
             'hooks_override_applied':False,'end_reason':'not_started'}
        server.display_events(worker,(json.dumps(end)+'\n').encode());self.assertFalse(worker['event_invalid'])
        start=dict(event='started',at=2,time='12:01')
        server.display_events(worker,(json.dumps(start)+'\n').encode());self.assertTrue(worker['event_invalid'])
        with mock.patch.object(server.api,'record') as post:base.collect(server)
        self.assertIsNone(post.call_args.args[0]['hook_policy_applied'])


class HookSetup(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='issue-standalone-setup-');self.addCleanup(temp.cleanup)
        self.base=Path(temp.name);self.dist=self.base/'distribution';self.dist.mkdir()
        self.program=self.dist/'issue';shutil.copy2(SCRIPT,self.program)
        self.project=self.base/'project';self.project.mkdir()
        self.home=self.base/'home';self.home.mkdir();self.tools=self.base/'tools';self.tools.mkdir()
        self.log=self.base/'calls.jsonl'
        self.env=dict(os.environ,HOME=str(self.home),PATH=str(self.tools)+':/usr/bin:/bin',HOOK_SETUP_TEST_LOG=str(self.log))
        for cli,version in (('codex','codex-cli 0.178.0'),('claude','2.1.346 (Claude Code)'),('gh','forbidden')):
            path=self.tools/cli
            path.write_text('#!'+sys.executable+'\nimport json,os,sys\nfrom pathlib import Path\n'
                'with Path(os.environ["HOOK_SETUP_TEST_LOG"]).open("a") as output:print(json.dumps([Path(sys.argv[0]).name,sys.argv[1:]]),file=output)\n'
                'if sys.argv[1:] != ["--version"]:sys.exit(99)\nprint('+repr(version)+')\n')
            path.chmod(0o755)

    def call(self,*args,expected=0,project=None):
        result=subprocess.run([sys.executable,'-B',str(self.program),'--init-hooks','--work-root',str(project or self.project),*args],
                              env=self.env,capture_output=True,text=True,timeout=20,cwd=self.dist)
        self.assertEqual(result.returncode,expected,result.stdout+result.stderr)
        self.assertEqual([p.name for p in self.dist.iterdir()],['issue'])
        self.assertNotIn('CLI execution report',result.stdout)
        return result.stdout

    def digest(self,text):return re.search(r'Setup plan SHA-256: ([a-f0-9]{64})',text)[1]

    def preview(self,*args,project=None):return self.digest(self.call(*args,project=project))

    def apply(self,*args,project=None):
        digest=self.preview(*args,project=project)
        return self.call(*args,'--apply','--setup-plan',digest,project=project)

    def snapshot(self,root=None):
        result={}
        for path in (root or self.project).rglob('*'):
            info=path.lstat()
            result[str(path.relative_to(root or self.project))]=(info.st_mode,info.st_ino,info.st_mtime_ns,
                path.read_bytes() if path.is_file() and not path.is_symlink() else None)
        return result

    def settings(self,cli):return self.project/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json')

    def script(self,cli='codex'):return self.project/('.codex/hooks/stop_once.py' if cli=='codex' else '.claude/hooks/stop_once.py')

    def test_distribution_issue_only_initializes_each_cli_and_both_idempotently(self):
        for selected in ('codex','claude','both'):
            root=self.base/selected;root.mkdir()
            preview=self.call('--setup-cli',selected,project=root)
            self.assertEqual(list(root.iterdir()),[])
            self.call('--setup-cli',selected,'--apply','--setup-plan',self.digest(preview),project=root)
            before=self.snapshot(root)
            second=self.call('--setup-cli',selected,project=root)
            self.assertIn('unchanged',second)
            self.call('--setup-cli',selected,'--apply','--setup-plan',self.digest(second),project=root)
            self.assertEqual(self.snapshot(root),before)
            script=root/('.claude/hooks/stop_once.py' if selected=='claude' else '.codex/hooks/stop_once.py');self.assertEqual(script.read_text(),ISSUE.HOOK_PROGRAM)
            for cli in ('codex','claude'):
                path=root/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json')
                self.assertEqual(path.exists(),selected in (cli,'both'))
                if path.exists():self.assertEqual(len(json.loads(path.read_text())['hooks']['Stop']),1)
        calls=[json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertTrue(all(cli!='gh' and args==['--version'] for cli,args in calls))
        self.assertEqual(list(self.home.iterdir()),[])

    def test_current_directory_preview_and_apply_need_no_other_arguments(self):
        def call(*args):
            result=subprocess.run([str(self.program),'--init-hooks',*args],cwd=self.project,env=self.env,
                                  capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            return result.stdout
        self.assertFalse(ISSUE.parse_args(['--init-hooks']).apply)
        options=ISSUE.parse_args(['--init-hooks','--apply']);self.assertTrue(options.apply)
        self.assertIsNone(options.setup_plan);self.assertIsNone(options.work_root)
        preview=call();self.assertEqual(list(self.project.iterdir()),[])
        self.assertIn('codex 0.178.0',preview);self.assertIn('claude 2.1.346',preview)
        path=self.settings('codex');path.parent.mkdir();path.write_text('{"changed_after_preview":true}')
        call('--apply');before=self.snapshot();call('--apply');self.assertEqual(self.snapshot(),before)
        self.assertTrue(json.loads(path.read_text())['changed_after_preview'])
        for cli in ('codex','claude'):self.assertTrue(self.settings(cli).exists())
        self.assertEqual([p.name for p in self.dist.iterdir()],['issue']);self.assertEqual(list(self.home.iterdir()),[])

    def test_documented_isolation_setup_runs_from_issue_only_distribution(self):
        section=SCRIPT.with_name('README.md').read_text().split('#### 生成Hookの隔離確認',1)[1]
        block=re.search(r'```sh\n(.*?)\n```',section,re.S)[1]
        (self.tools/'issue').symlink_to(self.program)
        env=dict(self.env,TMPDIR=str(self.base))
        result=subprocess.run(['bash','--noprofile','--norc','-c',block],cwd=self.project,env=env,
                              capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        root=Path(result.stdout.splitlines()[-1]);self.assertTrue(root.is_relative_to(self.base))
        self.assertEqual((root/'.codex/hooks/stop_once.py').read_text(),ISSUE.HOOK_PROGRAM)
        for cli in ('codex','claude'):
            path=root/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json')
            handler=json.loads(path.read_text())['hooks']['Stop'][0]['hooks'][0]
            self.assertEqual(handler['timeout'],15);self.assertEqual(handler['command'],ISSUE.hook_setup_command(cli))
            self.assertNotIn(str(root),handler['command']);self.assertNotIn(sys.executable,handler['command'])
        self.assertEqual([p.name for p in self.dist.iterdir()],['issue'])

    def test_apply_without_plan_still_rechecks_base_permissions_and_locks(self):
        path=self.settings('codex');path.parent.mkdir();path.write_text('{}');path.chmod(0o400)
        before=self.snapshot();self.call('--apply',expected=2);self.assertEqual(self.snapshot(),before)
        path.chmod(0o600);options=ISSUE.parse_args(['--init-hooks','--work-root',str(self.project),'--apply'])
        original=ISSUE.hook_setup_plan
        def changed(*args):
            plan=original(*args);path.write_text('{"external_change":true}');return plan
        with mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(ISSUE,'hook_setup_plan',side_effect=changed),redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ISSUE.Refused,'changed after preview'):ISSUE.run_hook_setup(options)
        self.assertEqual(path.read_text(),'{"external_change":true}');self.assertFalse(self.script().parent.exists())
        fd=os.open(self.project,os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB);self.call('--apply',expected=2)
        finally:os.close(fd)

    def test_matching_references_validate_attributes_without_rewriting_them(self):
        self.apply()
        for cli in ('codex','claude'):
            path=self.settings(cli);original=json.loads(path.read_text())
            for key,value,message in [('timeout',value,'timeout') for value in (0,-1,None,True,1.5,'15',2**80)]+[
                    ('async',True,'async'),('async',0,'async'),('statusMessage',12,'statusMessage'),
                    ('args',[],'args'),('shell','powershell','shell'),('asyncRewake',False,'asyncRewake'),
                    ('if','Read(*)','if'),('unknownAttribute',True,'unknown field')]:
                current=json.loads(json.dumps(original));current['hooks']['Stop'][0]['hooks'][0][key]=value
                path.write_text(json.dumps(current));before=self.snapshot()
                out=self.call('--setup-cli',cli,'--apply',expected=2)
                self.assertIn(message,out);self.assertEqual(self.snapshot(),before)
            for fields in ({'timeout':1},{'timeout':60,'async':False,'statusMessage':'Checking'}):
                current=json.loads(json.dumps(original));current['hooks']['Stop'][0]['hooks'][0].update(fields)
                path.write_text(json.dumps(current));before=self.snapshot();self.call('--setup-cli',cli,'--apply')
                self.assertEqual(self.snapshot(),before)
            path.write_text(json.dumps(original))

    def test_existing_permissions_mcp_other_hooks_and_secret_values_are_preserved(self):
        secret='private-existing-config-never-print'
        original=dict(permissions=dict(allow=['Read']),mcpServers=dict(local=dict(env=dict(API_KEY=secret))),
                      model='existing-model',disableAllHooks=True,
                      hooks=dict(SessionStart=[dict(hooks=[dict(type='command',command='true')])],
                                 Stop=[dict(hooks=[dict(type='command',command='echo other')])]))
        for cli in ('codex','claude'):
            path=self.settings(cli);path.parent.mkdir();path.write_text(json.dumps(original));path.chmod(0o640)
        result=self.apply();self.assertNotIn(secret,result)
        for cli in ('codex','claude'):
            path=self.settings(cli);value=json.loads(path.read_text());own=value['hooks']['Stop'].pop()
            self.assertEqual(value,original);self.assertEqual(path.stat().st_mode & 0o777,0o640)
            self.assertEqual(own['hooks'][0]['timeout'],15)
        self.assertEqual({str(path.relative_to(self.project)) for path in self.project.rglob('*')},
                         {'.codex','.codex/hooks','.codex/hooks/stop_once.py','.codex/hooks.json','.claude','.claude/hooks','.claude/hooks/stop_once.py','.claude/settings.json'})

    def test_custom_profiles_and_check_body_are_preserved_without_rewriting(self):
        self.apply();script=self.script()
        source=script.read_text().replace('"syntax-check": ("candidate.py",),','"syntax-check": ("candidate.py",),\n    "project-docs": ("README.md",),')
        source=source.replace('def check(profile, contents):','def check(profile, contents):\n    if profile == "project-docs":\n        return int(not contents[0].startswith(b"#"))')
        script.write_text(source);before=self.snapshot()
        self.apply();self.assertEqual(self.snapshot(),before)
        script.write_text(source.replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"','CONTROLLER_VERSION = "0.2.17"'))
        before=self.snapshot();text=self.call(expected=2)
        self.assertIn('no overwrite',text);self.assertIn('SHA-256',text)
        self.assertEqual(self.snapshot(),before)

    def test_version_019_hook_controller_is_migrated(self):
        self.apply(); script=self.script()
        source=script.read_text().replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"', 'CONTROLLER_VERSION = "0.2.19"')
        script.write_text(source)
        self.assertTrue(ISSUE.hook_setup_script_valid(script.read_bytes()))
        self.apply()
        self.assertIn('CONTROLLER_VERSION = "0.2.22"',script.read_text())

    def test_version_021_hook_controller_is_migrated(self):
        self.apply(); script=self.script()
        source=script.read_text().replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"', 'CONTROLLER_VERSION = "0.2.21"')
        script.write_text(source)
        self.assertTrue(ISSUE.hook_setup_script_valid(script.read_bytes()))
        self.apply()
        self.assertIn('CONTROLLER_VERSION = "0.2.22"',script.read_text())

    def test_version_020_hook_controller_is_migrated(self):
        self.apply(); script=self.script()
        source=script.read_text().replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"', 'CONTROLLER_VERSION = "0.2.20"')
        script.write_text(source)
        self.assertTrue(ISSUE.hook_setup_script_valid(script.read_bytes()))
        self.apply()
        self.assertIn('CONTROLLER_VERSION = "0.2.22"',script.read_text())

    def test_stale_preview_rejects_all_writes_and_settings_are_not_disclosed(self):
        digest=self.preview();path=self.settings('claude');path.parent.mkdir()
        path.write_text('{"new_setting":"private-updated-config"}')
        before=self.snapshot();text=self.call('--apply','--setup-plan',digest,expected=2)
        self.assertNotIn('private-updated-config',text);self.assertEqual(self.snapshot(),before)
        self.assertFalse(self.script().parent.exists())

    def test_invalid_json_duplicate_keys_types_and_unsafe_paths_are_rejected(self):
        path=self.settings('codex');path.parent.mkdir()
        for content in ('{','{"hooks":{},"hooks":{}}','[]','{"hooks":[]}','{"hooks":{"Stop":{}}}',
                        '{"hooks":{"Stop":[{"hooks":[{"command":1}]}]}}'):
            path.write_text(content);before=self.snapshot()
            self.call('--setup-cli','codex',expected=2);self.assertEqual(self.snapshot(),before)
        path.unlink();outside=self.base/'outside';outside.mkdir();path.parent.rmdir();path.parent.symlink_to(outside,target_is_directory=True)
        self.call('--setup-cli','codex',expected=2);self.assertEqual(list(outside.iterdir()),[])

    def test_merged_settings_size_is_checked_before_any_file_is_written(self):
        path=self.settings('codex');path.parent.mkdir()
        path.write_text(json.dumps(dict(existing=['x']*150000),separators=(',',':')))
        self.assertLess(path.stat().st_size,1_048_576)
        before=self.snapshot()
        self.call('--setup-cli','codex',expected=2)
        self.assertEqual(self.snapshot(),before);self.assertFalse(self.script().parent.exists())

    def test_read_only_sources_directories_and_duplicate_own_hooks_refuse_apply(self):
        path=self.settings('codex');path.parent.mkdir();path.write_text('{}');path.chmod(0o400)
        digest=self.preview('--setup-cli','codex');before=self.snapshot()
        self.call('--setup-cli','codex','--apply','--setup-plan',digest,expected=2);self.assertEqual(self.snapshot(),before)

        path.chmod(0o600);self.apply('--setup-cli','codex')
        value=json.loads(path.read_text());value['hooks']['Stop']*=2;path.write_text(json.dumps(value))
        self.call('--setup-cli','codex',expected=2)
        path.write_text('{}');self.project.chmod(0o500)
        self.addCleanup(self.project.chmod,0o700)
        digest=self.preview('--setup-cli','codex');before=self.snapshot()
        self.call('--setup-cli','codex','--apply','--setup-plan',digest,expected=2);self.assertEqual(self.snapshot(),before)

    def test_existing_file_group_and_permissions_are_preserved(self):
        path=self.settings('claude');path.parent.mkdir();path.write_text('{}');path.chmod(0o640)
        alternate=next((group for group in os.getgroups() if group != path.stat().st_gid),None)
        if alternate is not None:
            try:os.chown(path,-1,alternate)
            except OSError as exc:
                if exc.errno not in (1,22,95):raise
        before=path.stat();self.apply('--setup-cli','claude');after=path.stat()
        self.assertEqual((after.st_uid,after.st_gid,after.st_mode & 0o7777),
                         (before.st_uid,before.st_gid,before.st_mode & 0o7777))

    def test_cli_support_and_setup_only_argument_validation(self):
        valid=ISSUE.parse_args(['--init-hooks']);self.assertEqual(valid.setup_cli,'both')
        for args in (['--init-hooks','1'],['--init-hooks','--server'],['--init-hooks','--hooks','on'],
                     ['--init-hooks','--setup-plan','a'*64],['1','--apply'],
                     ['--init-hooks','--setup-cli','bad'],['--init-hooks','--setup-cli','codex','--setup-cli','claude'],
                     ['--init-hooks','--notify'],['--server','--repo',REPO,'--apply']):
            with self.subTest(args=args),self.assertRaises(ISSUE.Refused):ISSUE.parse_args(args)
        old=self.tools/'codex';old.write_text('#!'+sys.executable+'\nprint("codex-cli 0.177.0")\n')
        self.call('--setup-cli','codex',expected=2);self.assertEqual(list(self.project.iterdir()),[])

    def test_initializers_and_known_server_have_os_only_exclusion(self):
        fd=os.open(self.project,os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.call(expected=2)
        finally:os.close(fd)
        root=make_repo(self.base/'git-project')
        with ISSUE.socket.socket(ISSUE.socket.AF_UNIX) as guard:
            identity=json.dumps([os.getuid(),REPO]).encode()
            guard.bind(b'\0issue-runner-server-'+hashlib.sha256(identity).hexdigest().encode())
            self.call(project=root,expected=2)
        self.assertFalse((root/'.codex/hooks').exists())

    def test_partial_interruption_recovers_by_new_preview_without_duplicate_definitions(self):
        options=ISSUE.parse_args(['--init-hooks','--work-root',str(self.project)])
        with mock.patch.dict(os.environ,self.env,clear=True):
            plan=ISSUE.hook_setup_plan(options,self.project);options.apply=True;options.setup_plan=plan['digest']
            original=ISSUE.write_hook_setup_entry;calls=[]
            def interrupted(root,entry):
                calls.append(entry['path'])
                if len(calls)==2:raise KeyboardInterrupt()
                return original(root,entry)
            with redirect_stdout(io.StringIO()),mock.patch.object(ISSUE,'write_hook_setup_entry',side_effect=interrupted),self.assertRaises(KeyboardInterrupt):
                ISSUE.run_hook_setup(options)
        self.assertTrue((self.script()).exists());self.assertFalse(self.settings('codex').exists())
        self.apply();self.assertFalse(list(self.project.rglob('.issue-hooks-*')))
        for cli in ('codex','claude'):self.assertEqual(len(json.loads(self.settings(cli).read_text())['hooks']['Stop']),1)

    def test_write_rechecks_the_base_and_preserves_extended_attributes(self):
        path=self.settings('claude');path.parent.mkdir();path.write_text('{"old":true}');path.chmod(0o600)
        entry=ISSUE.hook_setup_entry(self.project,'.claude/settings.json');entry['after']=b'{"replacement":true}\n'
        path.write_text('{"changed":true}')
        with self.assertRaises(ISSUE.Refused):ISSUE.write_hook_setup_entry(self.project,entry)
        self.assertEqual(path.read_text(),'{"changed":true}')
        try:os.setxattr(path,'user.issue_runner_fixture',b'attribute-preserved')
        except OSError as exc:
            if exc.errno in (ISSUE.errno.ENOTSUP,ISSUE.errno.EPERM):self.skipTest('Extended attributes unavailable')
            raise
        self.apply('--setup-cli','claude')
        self.assertEqual(os.getxattr(path,'user.issue_runner_fixture'),b'attribute-preserved')

    def test_generated_hook_without_policy_never_checks_or_creates_state(self):
        self.apply('--setup-cli','codex');before=self.snapshot()
        env=dict(self.env);env.pop('ISSUE_RUNNER_HOOK_CONTEXT',None)
        script=self.script()
        for body in (b'not parsed',b'x'*200000,b'{"hook_event_name":"Stop","cwd":"/wrong"}'):
            result=subprocess.run([sys.executable,'-B',str(script)],input=body,env=env,capture_output=True,timeout=5)
            self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stdout,b'{}\n')
        self.assertEqual(self.snapshot(),before)

    def test_standalone_generated_program_retains_finite_terminal_state_for_both_clis(self):
        self.apply();candidate=self.project/'candidate.py'
        for cli in ('codex','claude'):
            script=self.script(cli)
            slot=self.base/(cli+'-state.json')
            context=dict(schema_version=1,issue=REPO+'#1',request_id=str(uuid.uuid4()),body_sha256='a'*64,cli=cli,mode='implement',workspace_root=str(self.project),
                         hook_policy=dict(profile='syntax-check',max_continuations=1,max_elapsed_seconds=1800,max_no_progress=1),
                         state_path=str(slot),started_at=time.time(),started_monotonic_ns=time.monotonic_ns())
            slot.write_text(json.dumps(ISSUE.initial_hook_state(context)));slot.chmod(0o600)
            env=dict(self.env,ISSUE_RUNNER_HOOK_CONTEXT=json.dumps(context))
            def call():
                result=subprocess.run([sys.executable,'-B',str(script)],input=json.dumps(dict(hook_event_name='Stop',cwd=str(self.project),stop_hook_active=False,
                    last_assistant_message='ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true}')).encode(),
                                      env=env,capture_output=True,timeout=5)
                self.assertEqual(result.returncode,0,result.stderr);return json.loads(result.stdout)
            candidate.write_text('def broken(:\n');self.assertEqual(call()['decision'],'block')
            self.assertIs(call()['continue'],False);before=slot.read_bytes()
            candidate.write_text('value = 1\n');self.assertIs(call()['continue'],False);self.assertEqual(slot.read_bytes(),before)
        self.assertEqual([p.name for p in self.dist.iterdir()],['issue'])

    def test_inline_local_conflicts_and_unrelated_toml_values_are_preserved(self):
        directory=self.project/'.codex';directory.mkdir()
        config=directory/'config.toml';config.write_text('custom_date = 2026-12-21\nmodel = "existing"\n')
        before=config.read_bytes();self.apply('--setup-cli','codex');self.assertEqual(config.read_bytes(),before)
        script=str(self.script())
        config.write_text('[hooks]\nStop = [{hooks = [{type = "command", command = '+json.dumps('python3 '+script)+'}]}]\n')
        self.call('--setup-cli','codex',expected=2)
        directory=self.project/'.claude';directory.mkdir()
        local=directory/'settings.local.json';local.write_text(json.dumps(dict(hooks=dict(Stop=[dict(hooks=[dict(type='command',command='python3 '+script)])]))))
        before=local.read_bytes();self.call('--setup-cli','claude',expected=2);self.assertEqual(local.read_bytes(),before)

    def test_program_is_embedded_generated_and_not_duplicated_in_documentation(self):
        doc=SCRIPT.with_name('README.md').read_text();self.apply()
        self.assertEqual((self.script()).read_text(),ISSUE.HOOK_PROGRAM)
        self.assertNotIn(ISSUE.HOOK_PROGRAM,doc);self.assertIn('cat "$ISSUE_HOOK_ROOT/.codex/hooks/stop_once.py"',doc)
        self.assertNotIn('with_name("README.md")',self.program.read_text())


class HookPortability(unittest.TestCase):
    setUp=HookSetup.setUp
    call=HookSetup.call
    digest=HookSetup.digest
    preview=HookSetup.preview
    apply=HookSetup.apply
    snapshot=HookSetup.snapshot
    settings=HookSetup.settings
    script=HookSetup.script

    def context(self,root,cli,profile='report-repair'):
        context=dict(schema_version=1,issue=REPO+'#1',request_id=str(uuid.uuid4()),body_sha256='a'*64,cli=cli,
                     mode='implement',workspace_root=str(root.resolve()),hook_policy=dict(profile=profile,
                     max_continuations=1,max_elapsed_seconds=1800,max_no_progress=1),
                     state_path=str(self.base/(str(uuid.uuid4())+'.json')),started_at=time.time(),started_monotonic_ns=time.monotonic_ns())
        Path(context['state_path']).write_text(json.dumps(ISSUE.initial_hook_state(context)))
        Path(context['state_path']).chmod(0o600)
        return context

    def trigger(self,root,cli,cwd=None,context=True,anchor=None,changes=None,body=None,command=None):
        cwd=cwd or root
        if context is True:context=self.context(root,cli)
        path=root/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json')
        command=command or json.loads(path.read_text())['hooks']['Stop'][0]['hooks'][0]['command']
        env=dict(self.env,CLAUDE_PROJECT_DIR=str(anchor or cwd))
        env.pop('ISSUE_RUNNER_HOOK_CONTEXT',None)
        if context is not False:env['ISSUE_RUNNER_HOOK_CONTEXT']=json.dumps(context)
        for key,value in (changes or {}).items():
            if value is None:env.pop(key,None)
            else:env[key]=value
        event=dict(hook_event_name='Stop',cwd=str(cwd),stop_hook_active=False,
                   last_assistant_message='ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true}')
        result=subprocess.run(['sh','-c',command],cwd=cwd,env=env,input=body or json.dumps(event).encode(),
                              capture_output=True,timeout=8)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stderr,b'')
        self.assertEqual(len(result.stdout.splitlines()),1)
        return json.loads(result.stdout)

    def test_generated_commands_have_no_host_paths_and_survive_relocation(self):
        for selected in ('codex','claude','both'):
            root=self.base/('initial '+selected+" ' 日本語");root.mkdir()
            self.apply('--setup-cli',selected,project=root)
            before={cli:(root/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json')).read_bytes()
                    for cli in ('codex','claude') if selected in (cli,'both')}
            relocated=self.base/('relocated '+selected+" $() '");root.rename(relocated)
            sub=relocated/'src';sub.mkdir()
            for cli,raw in before.items():
                command=json.loads(raw)['hooks']['Stop'][0]['hooks'][0]['command']
                self.assertNotIn(str(self.base),command);self.assertNotIn(sys.executable,command)
                self.assertNotIn(str(self.home),command);self.assertEqual(command,ISSUE.hook_setup_command(cli))
                for cwd in (relocated,sub):
                    context=self.context(relocated,cli)
                    self.assertEqual(self.trigger(relocated,cli,cwd,context)['decision'],'block')
                    self.assertIs(self.trigger(relocated,cli,cwd,context)['continue'],False)
            stable=self.snapshot(relocated);self.apply('--setup-cli',selected,project=relocated)
            self.assertEqual(self.snapshot(relocated),stable)

    def test_git_and_non_git_roots_and_subdirectories_validate_native_anchors(self):
        for git_managed in (False,True):
            root=make_repo(self.base/'git root') if git_managed else self.project
            self.apply(project=root);sub=root/'sub';sub.mkdir()
            for cli in ('codex','claude'):
                for anchor in (root,sub):
                    self.assertEqual(self.trigger(root,cli,sub,anchor=anchor)['decision'],'block')
            # Codexの起点にはClaude固有変数を転用しない。
            self.assertEqual(self.trigger(root,'codex',sub,anchor=self.home)['decision'],'block')
            self.assertEqual(self.trigger(root,'claude',sub,context=False),{})

    def test_confirmed_request_root_precedes_cwd_settings_and_is_never_inferred(self):
        self.apply();sub=self.project/'nested';sub.mkdir();self.apply(project=sub)
        marker=self.base/'wrong-root-executed'
        for cli in ('codex','claude'):
            (sub/('.codex/hooks/stop_once.py' if cli=='codex' else '.claude/hooks/stop_once.py')).write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("wrong")\n')
        for cli in ('codex','claude'):
            context=self.context(self.project,cli)
            self.assertEqual(self.trigger(self.project,cli,sub,context)['decision'],'block')
            self.assertFalse(marker.exists())
            for raw in ('null','{}','{"workspace_root":"/wrong","workspace_root":"/other"}'):
                self.assertIs(self.trigger(self.project,cli,sub,changes={'ISSUE_RUNNER_HOOK_CONTEXT':raw})['continue'],False)
                self.assertFalse(marker.exists())
            self.assertEqual(self.trigger(self.project,cli,sub,context=False),{})
            self.assertFalse(marker.exists())

    def test_known_absolute_commands_migrate_without_changing_custom_controller_or_settings(self):
        script=self.project/'scripts/stop_once.py';script.parent.mkdir()
        custom=ISSUE.HOOK_PROGRAM.replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"','CONTROLLER_VERSION = "0.2.18"')
        custom=custom.replace('"syntax-check": ("candidate.py",),','"syntax-check": ("candidate.py",),\n    "project-docs": ("README.md",),')
        custom=custom.replace('def check(profile, contents):','def check(profile, contents):\n    if profile == "project-docs":\n        return int(not contents[0].startswith(b"#"))')
        custom=re.sub(r'^ROOT =.*$', 'ROOT = Path(__file__).resolve().parents[1]', custom, flags=re.M)
        script.write_text(custom)
        (self.project/'README.md').write_text('needs repair')
        originals={}
        for cli in ('codex','claude'):
            row=dict(permissions=dict(allow=['Read']),model='keep',mcpServers=dict(local=dict(command='keep')),
                     hooks=dict(SessionStart=[dict(hooks=[dict(type='command',command='true')])],
                     Stop=[dict(matcher='*',hooks=[dict(type='command',command=ISSUE.shlex.join(['/previous/venv/bin/python3.11','-B',str(script)]),
                                                      timeout=30,async_=False,statusMessage='Keep')])]))
            handler=row['hooks']['Stop'][0]['hooks'][0];handler['async']=handler.pop('async_')
            self.settings(cli).parent.mkdir();self.settings(cli).write_text(json.dumps(row));originals[cli]=row
        before=self.snapshot();preview=self.call();self.assertIn('Hooks setup migrate:',preview)
        self.assertEqual(self.snapshot(),before)
        self.call('--apply','--setup-plan',self.digest(preview));self.assertEqual(script.read_text(),custom)
        for cli,old in originals.items():
            new=json.loads(self.settings(cli).read_text());old['hooks']['Stop'][0]['hooks'][0]['command']=ISSUE.hook_setup_command(cli)
            self.assertEqual(new,old);self.assertEqual(self.trigger(self.project,cli)['decision'],'block')
            self.assertIn('project-docs',self.script(cli).read_text())
            (self.project/'README.md').write_text('needs repair')
            context=self.context(self.project,cli,profile='project-docs')
            self.assertEqual(self.trigger(self.project,cli,context=context)['decision'],'block')
            (self.project/'README.md').write_text('# fixed')
            self.assertEqual(self.trigger(self.project,cli,context=context),{})
        stable=self.snapshot();self.apply();self.assertEqual(self.snapshot(),stable)

    def test_common_location_dependencies_refuse_migration_without_any_writes(self):
        script=self.project/'scripts/stop_once.py';script.parent.mkdir()
        path=self.settings('codex');path.parent.mkdir()
        path.write_text(json.dumps(dict(hooks=dict(Stop=[dict(hooks=[dict(type='command',
            command=ISSUE.shlex.join([sys.executable,'-B',str(script)]))])]))))
        for body in ('    return int(Path(__file__).is_file())\n','    import local_helper\n    return 1\n'):
            script.write_text(ISSUE.HOOK_PROGRAM.replace('def check(profile, contents):','def check(profile, contents):\n'+body))
            (script.parent/'local_helper.py').write_text('raise AssertionError("must not execute")\n')
            before=self.snapshot();out=self.call('--setup-cli','codex','--apply',expected=2)
            self.assertIn('review dependencies',out);self.assertEqual(self.snapshot(),before)
            self.assertFalse(self.script().exists())

    def test_selected_cli_migration_preserves_other_cli_and_refuses_native_conflicts(self):
        common=self.project/'scripts/stop_once.py';common.parent.mkdir()
        original=ISSUE.HOOK_PROGRAM.replace('CONTROLLER_VERSION = "'+ISSUE.VERSION+'"','CONTROLLER_VERSION = "0.2.18"')
        original=re.sub(r'^ROOT =.*$', 'ROOT = Path(__file__).resolve().parents[1]', original, flags=re.M)
        common.write_text(original)
        for cli in ('codex','claude'):
            path=self.settings(cli);path.parent.mkdir()
            path.write_text(json.dumps(dict(hooks=dict(Stop=[dict(hooks=[dict(type='command',
                command=ISSUE.shlex.join([sys.executable,'-B',str(common)]),timeout=15)])]))))
        native=self.script();native.parent.mkdir()
        native.write_text(ISSUE.HOOK_PROGRAM.replace('"report-repair": (),','"report-repair": (),\n    "custom": ("README.md",),'))
        before=self.snapshot();out=self.call('--setup-cli','codex','--apply',expected=2)
        self.assertIn('Conflicting native',out);self.assertEqual(self.snapshot(),before)
        native.unlink()
        claude=self.settings('claude').read_bytes()
        self.apply('--setup-cli','codex')
        self.assertEqual(self.settings('claude').read_bytes(),claude);self.assertFalse(self.script('claude').exists())
        self.assertEqual(common.read_text(),original);self.assertEqual(self.trigger(self.project,'codex')['decision'],'block')
        codex=self.settings('codex').read_bytes();self.apply('--setup-cli','claude')
        self.assertEqual(self.settings('codex').read_bytes(),codex);self.assertEqual(common.read_text(),original)
        self.assertEqual(self.trigger(self.project,'claude')['decision'],'block')

    def test_foreign_absolute_or_custom_commands_are_not_rewritten(self):
        self.apply()
        for cli in ('codex','claude'):
            script=self.script(cli)
            path=self.settings(cli);original=path.read_bytes()
            for command in (ISSUE.shlex.join([sys.executable,'-B',str(self.base/'other/scripts/stop_once.py')]),
                            'python3 '+ISSUE.shlex.quote(str(script)),
                            ISSUE.shlex.join([sys.executable,'-B',str(script),'custom-argument'])):
                row=json.loads(original);row['hooks']['Stop'][0]['hooks'][0]['command']=command
                path.write_text(json.dumps(row));before=self.snapshot()
                self.call('--setup-cli',cli,'--apply',expected=2);self.assertEqual(self.snapshot(),before)
            path.write_bytes(original)

    def test_runtime_rejects_foreign_root_nested_repository_and_untrusted_sources(self):
        self.apply();sub=self.project/'sub';sub.mkdir()
        foreign=self.base/'foreign';foreign.mkdir();self.apply(project=foreign)
        marker=self.base/'must-not-execute'
        for cli in ('codex','claude'):
            (foreign/('.codex/hooks/stop_once.py' if cli=='codex' else '.claude/hooks/stop_once.py')).write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("wrong")\n')
        for cli in ('codex','claude'):
            context=self.context(self.project,cli)
            self.assertIs(self.trigger(foreign,cli,context=context)['continue'],False)
            self.assertFalse(marker.exists())
            (sub/'.git').mkdir()
            self.assertIs(self.trigger(self.project,cli,sub)['continue'],False);(sub/'.git').rmdir()
            script=self.script(cli);raw=script.read_bytes()
            script.unlink();script.symlink_to(foreign/('.codex/hooks/stop_once.py' if cli=='codex' else '.claude/hooks/stop_once.py'))
            self.assertIs(self.trigger(self.project,cli)['continue'],False);self.assertFalse(marker.exists())
            script.unlink();script.write_bytes(raw)
            path=self.settings(cli);settings=path.read_bytes();path.unlink()
            path.symlink_to(foreign/('.codex/hooks.json' if cli=='codex' else '.claude/settings.json'))
            self.assertIs(self.trigger(self.project,cli)['continue'],False);self.assertFalse(marker.exists())
            path.unlink();path.write_bytes(settings)
            script.chmod(0o666);self.assertIs(self.trigger(self.project,cli)['continue'],False);script.chmod(0o600)
        self.assertEqual(self.trigger(self.project,'claude',changes={'CLAUDE_PROJECT_DIR':None})['decision'],'block')
        for anchor in ('relative',str(foreign)):
            self.assertIs(self.trigger(self.project,'claude',changes={'CLAUDE_PROJECT_DIR':anchor})['continue'],False)

    def test_duplicate_invalid_settings_and_ambient_python_modules_never_run(self):
        self.apply()
        marker=self.base/'imported-untrusted-module'
        (self.project/'json.py').write_text('from pathlib import Path\nPath('+repr(str(marker))+').write_text("wrong")\n')
        for cli in ('codex','claude'):
            self.assertEqual(self.trigger(self.project,cli)['decision'],'block');self.assertFalse(marker.exists())
            path=self.settings(cli);raw=path.read_bytes()
            row=json.loads(raw);row['hooks']['Stop'].append(ISSUE.copy.deepcopy(row['hooks']['Stop'][0]))
            path.write_text(json.dumps(row));before=self.snapshot()
            self.assertIs(self.trigger(self.project,cli)['continue'],False)
            self.call('--setup-cli',cli,'--apply',expected=2);self.assertEqual(self.snapshot(),before)
            path.write_text('{"hooks":null}')
            command=json.loads(raw)['hooks']['Stop'][0]['hooks'][0]['command']
            self.assertIs(self.trigger(self.project,cli,command=command)['continue'],False)
            path.write_bytes(raw)
            self.assertEqual(self.trigger(self.project,cli,context=False,body=b'not JSON'),{})
        self.assertFalse(any(self.project.rglob('__pycache__')))


if __name__ == "__main__":
    unittest.main()

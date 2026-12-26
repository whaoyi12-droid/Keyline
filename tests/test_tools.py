"""Offline native protocol and dispatch tests. No window capture, network or input."""
import json
import unittest
from unittest.mock import Mock, patch

import agent, commands, gateway, planner, screen, toolkit
from desktop import Halt, InvalidTool, Task


def native(tool, ident="id1", **args):
    return dict(id=ident,type="function",function=dict(name=tool,arguments=json.dumps(args)))


def packet(*calls):
    reply=Mock(status_code=200)
    reply.json.return_value=dict(choices=[dict(message=dict(tool_calls=list(calls)))])
    return reply


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.task=Task(0)
        self.task.dialogue=[]
        self.task.step=0
        self.task.inquire=Mock(return_value="是")
        self.task.check=lambda *a:self.task.abort.is_set() and self.fail("unexpected cancellation")
        self.enterContext(patch.object(gateway,"log"))
        self.post=self.enterContext(patch("requests.Session.post",side_effect=AssertionError("unexpected request")))

    def run_plan(self,text,*packets):
        self.post.side_effect=list(packets)
        return planner.run(self.task,text,"offline")

    def test_malformed_and_out_of_scope(self):
        for invalid in [native("click"),native("wait",command="calc"),native("shell"),
                        native("key",key="enter",label="输入",risk="low"),
                        native("click",x=True,y=5,label="联系人",risk="low",field="contact"),
                        native("scroll",x=0,y=1001,label="列表",risk="low",direction="down"),
                        native("type",x=9,y=9,field="draft",label="草稿",risk="high",text="你好")]:
            with self.subTest(call=invalid),self.assertRaises(InvalidTool):
                self.post.side_effect=[packet(invalid)]
                toolkit.request(planner.requests.Session(),[],toolkit.actions(chat=True))
        with self.assertRaises(InvalidTool):
            self.post.side_effect=[packet(native("wait"),native("wait"))]
            toolkit.request(planner.requests.Session(),[],toolkit.actions())
        self.assertEqual({t.name for t in toolkit.actions(point=True)},{"point","pause"})

    def test_ordinary_question_and_explicit_veto(self):
        question="我想知道在QQ里怎么搜索联系人，不要实际操作"
        with patch.object(screen,"respond_text",return_value="点搜索框"),patch.object(screen,"capture") as grab, \
             patch.object(agent,"run") as act,patch.object(commands,"activate") as switch:
            self.assertEqual(self.run_plan(question,packet(native("answer_text",question=question))),"点搜索框")
            body=self.post.call_args.kwargs["json"]
            self.assertEqual(body["messages"][-1]["content"],question)
            self.assertEqual({t["function"]["name"] for t in body["tools"]},{"answer_screen","answer_text","ask_user"})
            with self.assertRaises(InvalidTool):
                self.run_plan(question,packet(native("operate_window",target="QQ",goal="搜索联系人")))
            grab.assert_not_called()
            act.assert_not_called()
            switch.assert_not_called()

    def test_cross_window_only_after_confirmation(self):
        text="在微信搜索小林"
        select=packet(native("operate_window",target="微信",goal=text))
        with patch.object(planner,"app",return_value="qq.exe") as current, \
             patch.object(commands,"activate") as switch,patch.object(agent,"run",return_value="已定位") as act:
            self.task.inquire.return_value="取消"
            with self.assertRaises(Halt):self.run_plan(text,select)
            switch.assert_not_called()
            act.assert_not_called()
            self.task.inquire.return_value="是"
            with self.assertRaises(Halt):self.run_plan(text,select)
            act.assert_not_called()
            current.side_effect=["qq.exe","weixin.exe"]
            self.run_plan(text,select)
            act.assert_called_once_with(self.task,text,"offline",point_only=False)
            self.assertIn("微信",self.task.inquire.call_args.args[0])

    def test_feedback_and_chained_read(self):
        with patch.object(commands,"shortcut",return_value="已发出 · 下一页") as action, \
             patch.object(screen,"respond",return_value="现值约136.36万元") as read:
            self.task.reply_text=""
            result=self.run_plan("翻页再讲解",
                packet(native("perform_action",action="下一页",target="当前窗口",more=True)),
                packet(native("answer_screen","id2",question="这一页讲什么")))
            action.assert_called_once_with(self.task,"下一页")
            read.assert_called_once()
            self.assertIn("现值",result)
            self.assertIn("下一页",self.task.reply_text)
            messages=self.post.call_args.kwargs["json"]["messages"]
            assistant,feedback=messages[-3:-1]
            self.assertEqual(feedback["role"],"tool")
            self.assertEqual(feedback["tool_call_id"],assistant["tool_calls"][0]["id"])
            self.assertEqual(json.loads(feedback["content"])["status"],"dispatched")
            self.assertNotIn("image_url",str(messages))

    def test_ask_then_open_and_no_duplicate_action(self):
        self.task.inquire.side_effect=["Codex","是"]
        with patch("programs.launch",return_value="已切换到 Codex") as launch:
            self.run_plan("打开上次那个程序",packet(native("ask_user",question="哪个应用？")),
                          packet(native("open_app","b",name="Codex")))
            launch.assert_called_once_with(self.task,"Codex")
            self.assertIn("Codex",self.post.call_args.kwargs["json"]["messages"][-2]["content"])
        step=packet(native("perform_action",action="下一页",target="当前窗口",more=True))
        with patch.object(commands,"shortcut",return_value="已发出") as direct,self.assertRaises(Halt):
            self.run_plan("下一页",step,step)
        direct.assert_called_once()

    def test_abort_after_response_and_local_shortcut(self):
        with patch.object(commands,"shortcut",return_value="完成") as direct,patch.object(commands,"cloud_key") as key:
            self.assertEqual(commands.perform(self.task,"本地 PPT 下一页"),"完成")
            key.assert_not_called()
            self.post.assert_not_called()
            self.task.check=lambda *a:Task.check(self.task,False)
            def stop(*args,**kwargs):
                self.task.abort.set()
                return packet(native("perform_action",action="下一页",target="当前窗口"))
            self.post.side_effect=stop
            with self.assertRaises(Halt):planner.run(self.task,"下一页","offline")
            direct.assert_called_once()

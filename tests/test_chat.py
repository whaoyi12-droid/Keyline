"""Offline checks. Never touch an actual chat window or submit a request."""
import unittest
from unittest.mock import patch, Mock
import numpy as np
import agent, commands, gateway
from desktop import Halt

def search():
    return dict(op="type",field="search",x=140,y=90,label="搜索框",text="小林",risk="low")

class ChatTests(unittest.TestCase):
    def test_dispatch(self):
        for command in ("在微信搜索框输入小林","任务 在 QQ 搜索小林","在微信里给小林写个草稿：在吗？",
                        "QQ搜索小林","微信置顶是谁？","打开微信"):
            self.assertEqual(commands.route(command),("plan",None,command))
            with self.assertRaises(Halt),patch.object(commands,"cloud_key") as key,patch.object(gateway,"log"):
                commands.perform(Mock(),command)
            key.assert_not_called()
        self.assertEqual(commands.route("本地 打开微信"),("direct",None,"打开微信"))

    def test_reject_submission_or_missing_position(self):
        for op in [dict(op="key",key="enter"),dict(op="key",key="ctrl+a"),
                   dict(field="password"),dict(text="你好\r\n"),dict(x=None),dict(x=-1),dict(y=True),
                   dict(op="click",field="contact",label="发送"),dict(op="click",field="button")]:
            with self.subTest(op=op),self.assertRaises(Halt):
                gateway.inspect_action(dict(search(),**op),True)

    def test_contact_and_duplicate_guard(self):
        goal="在微信搜索小林，给小林写草稿"
        a=search()
        b=dict(op="click",field="contact",x=130,y=210,label="小林",risk="low")
        c=dict(a,field="draft",label="消息输入框",text="明天见")
        history=[]
        for step in (a,b,c):
            gateway.inspect_action(step,True)
            agent.chat_step(step,history,goal)
            history.append(dict(action=step))
            with self.assertRaises(Halt):agent.chat_step(step,history,goal)
        for step,hist,request in [(b,[],goal),(dict(b,label="小王"),history[:1],goal),
                                   (c,history[:1],goal),(c,[],"在微信搜索框输入小林"),
                                   (b,history[:1],"只搜索小林"),(a,[],"搜索小王")]:
            with self.assertRaises(Halt):agent.chat_step(step,hist,request)

    def test_custom_editor_without_uia(self):
        t=Mock()
        frame=np.zeros((120,200,4),np.uint8)
        stream=Mock(box=(0,0,200,120))
        stream.read.return_value=frame
        with patch.object(agent,"inspect_focus",side_effect=Halt("无节点")),patch.object(agent,"is_chat",return_value=True), \
             patch.object(agent,"keyboard_focus",side_effect=[4,4,4,7,4,4]),patch.object(agent,"hit"), \
             patch.object(agent,"click"),patch.object(agent,"guarded"),patch.object(agent,"send") as dispatch, \
             patch.object(agent,"text_cursor",return_value=True),patch.object(agent,"input_tick",side_effect=[1,1,2,2,3,4]):
            agent.visual_input(t,stream,frame,search(),1)
            self.assertEqual(len(dispatch.call_args.args[0]),4)
            for tick in (2,3):
                with self.assertRaises(Halt):agent.visual_input(t,stream,frame,search(),tick)
            dispatch.assert_called_once()

    def test_no_text_cursor_or_protected_focus(self):
        t=Mock()
        frame=np.zeros((120,200,4),np.uint8)
        stream=Mock(box=(0,0,200,120))
        stream.read.return_value=frame
        def simulate_hover(task,x,y,verify):verify()
        with patch.object(agent,"send") as dispatch,patch.object(agent,"keyboard_focus"), \
             patch.object(agent,"guarded"),patch.object(agent,"click",side_effect=simulate_hover), \
             patch.object(agent,"text_cursor") as cursor,patch.object(agent,"secret_focus",return_value=True):
            for present in (False,True):
                cursor.return_value=present
                with self.assertRaises(Halt):agent.visual_input(t,stream,frame,search(),1)
            dispatch.assert_not_called()

    def test_visible_contact_and_suggestion(self):
        button=dict(op="click",field="contact",x=133,y=674,label="小林",risk="low")
        agent.chat_step(button,[],"从左侧点开小林")
        question=dict(button,op="ask",question="是这里吗？")
        self.assertEqual(agent.question_action(question,True)[1],button)
        for bad in [dict(question,label="发送"),dict(question,x=None),dict(question,risk="high")]:
            with self.assertRaises(Halt):agent.question_action(bad,True)

    def test_feedback_rechecks_target(self):
        frame=np.zeros((230,300,4),np.uint8)
        stream=Mock(box=(0,0,300,230))
        task=Mock()
        ask=dict(op="ask",question="是这里吗？",label="预览",risk="low",x=500,y=500)
        with patch.object(agent,"log"),patch.object(agent,"guarded") as guard:
            task.inquire.return_value="不是，是左上角"
            self.assertIsNone(agent.ask_user(task,stream,frame,ask,False)[0])
            task.inquire.return_value="是"
            stream.read.return_value=frame.copy()
            stream.read.return_value[100:130,140:160]=255
            self.assertIsNone(agent.ask_user(task,stream,frame,ask,False)[0])
            guard.assert_not_called()
            stream.read.return_value=frame
            self.assertEqual(agent.ask_user(task,stream,frame,ask,False)[0]["op"],"click")
            guard.assert_called_once()

    def test_long_task_and_batch(self):
        task=Mock()
        task.abort.is_set.return_value=False
        task.t0=0
        frame=np.zeros((150,230,4),np.uint8)
        task.status=Mock()
        stream=Mock(box=(0,0,230,150))
        stream.read.return_value=frame
        key=dict(op="key",key="down",label="向下",risk="low")
        batch=[key,dict(key,key="right",label="向右")]
        self.assertEqual(agent.unpack_plan({"actions":batch}),batch)
        # Each subsequent distinct frame forces a fresh decision, continuing past 15.
        def update(*args):
            stream.read.return_value=stream.read.return_value+np.uint8(47)
            return stream.read.return_value
        with patch.object(agent,"Stream") as factory,patch.object(agent,"is_chat",return_value=False), \
             patch.object(agent,"propose",side_effect=[key]*18+[dict(op="done",result="完成")]), \
             patch.object(agent,"log"),patch.object(agent,"secret_focus",return_value=False), \
             patch.object(agent,"action",return_value=("按键",1,2)) as send, \
             patch.object(agent,"input_tick",return_value=5),patch.object(agent,"settle",side_effect=update):
            factory.return_value.__enter__.return_value=stream
            self.assertEqual(agent.run(task,"测试","unused"),"完成")
            self.assertEqual(send.call_count,18)
        with self.assertRaises(Halt):agent.progress_guard([{"changed":False}]*4,frame,key)

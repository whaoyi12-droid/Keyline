"""Windows-only UI, prompt and privacy checks. Never use live credentials."""
import secrets
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit
import agent, dashboard, gateway, island, richtext, screen, storage
from desktop import Task
from session import Session, Context


class DesktopAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_dpapi_key_and_text_only_reopen(self):
        import win32crypt
        docs={}
        def replace(temp, final):
            docs[final]=docs.pop(temp)
        def read(path):
            if path not in docs:raise FileNotFoundError
            return docs[path]
        with patch.object(Path,"mkdir"),patch.object(Path,"replace",replace), \
             patch.object(Path,"read_bytes",read),patch.object(Path,"write_bytes",lambda p,b:docs.__setitem__(p,b)):
            key="sk-"+secrets.token_hex(16)
            storage.save_key(key)
            self.assertTrue(storage.cloud_key()==key)
            with self.assertRaises(ValueError):storage.save_key("not a key")
            self.assertTrue(storage.cloud_key()==key)
            s=Session(archive=True)
            t=Task(0)
            t.source="powerpnt.exe"
            t.kind="screen"
            t.question="这页的等值是什么意思"
            t.reply_text="存入本金并获得利息 "+key
            t.jpeg=b"secret-screen"
            s.record(t,True)
            self.assertFalse(s.write_error)
            data=docs[storage.conversation_path(s.tag)]
            plain=win32crypt.CryptUnprotectData(data,None,None,None,1)[1]
            self.assertNotIn(b"secret-screen",plain)
            self.assertTrue(key.encode() not in plain)
            self.assertNotIn("存入本金".encode(),data)
            self.assertTrue(all(key.encode() not in blob for blob in docs.values()))
            again=Session(archive=True)
            self.assertFalse(again.context("继续","").turns)
            again.resume(s.tag)
            ctx=again.context("继续","powerpnt.exe")
            self.assertFalse(ctx.picture)
            self.assertIn("获得利息",ctx.messages()[-1]["content"])
            with self.assertRaises(ValueError):again.resume("../x")
            self.assertEqual(again.tag,s.tag)
            docs[storage.conversation_path(s.tag)]=data[:10]
            with self.assertRaises(OSError):Session.load(s.tag)

    def test_setup_preview_composition_and_tray(self):
        with patch.object(island,"U"),patch.object(island,"front",return_value=0), \
             patch.object(island,"clear_frame"),patch.object(island.programs,"catalog"), \
             patch.object(storage,"preferences",return_value=storage.DEFAULTS.copy()), \
             patch.object(storage,"credential",return_value=(None,"未配置")), \
             patch.object(storage,"write_private") as save,patch.object(storage,"conversation_ids",return_value=[]):
            win=island.Island()
            win.motion.value=0
            win.poll.stop()
            try:
                self.assertEqual(win.state,"setup")
                self.assertFalse(win.autohide.isActive())
                win.configureKey()
                self.assertEqual(win.keyEntry.echoMode(),QLineEdit.EchoMode.Password)
                win.keyEntry.setText("wrong")
                QTest.keyClick(win.keyEntry,Qt.Key.Key_Return)
                save.assert_not_called()
                self.assertEqual(win.state,"key")
                QTest.keyClick(win.keyEntry,Qt.Key.Key_Escape)
                self.assertEqual(win.state,"setup")
                win.configureKey()
                win.keyEntry.setText("sk-"+secrets.token_hex(16))
                QTest.keyClick(win.keyEntry,Qt.Key.Key_Return)
                save.assert_called_once()
                self.assertFalse(win.needs_key or win.keyEntry.text() or win.entry.history or win.authorized)
                win.setState("preview")
                self.assertTrue(win.entry.isReadOnly())
                QTest.mouseClick(win.entry.viewport(),Qt.MouseButton.LeftButton)
                self.assertFalse(win.entry.isReadOnly())
                self.app.sendEvent(win.entry,QInputMethodEvent("hao'de",[]))
                self.assertFalse(win.entry.placeholderText())
                self.app.sendEvent(win.entry,QInputMethodEvent("",[]))
                self.assertTrue(win.entry.placeholderText())
                win.showDashboard()
                d=win.dashboard
                self.assertTrue(d.changeKey.isHidden())
                win.keySaved()
                self.assertTrue(d.secret.isHidden())
                self.assertIn("已配置",d.source.text())
                self.assertEqual(d.changeKey.text(),"更换密钥")
                d.changeKey.click()
                self.assertFalse(d.secret.isHidden())
                d.secret.setText("discard")
                d.changeKey.click()
                self.assertFalse(d.secret.text())
                self.assertTrue(d.secret.isHidden())
                d.changeKey.click()
                self.assertFalse(d.windowIcon().isNull())
                d.apply_theme(Qt.ColorScheme.Dark)
                self.assertIn(dashboard.DARK,d.styleSheet())
                d.apply_theme(Qt.ColorScheme.Light)
                self.assertEqual(d.styleSheet(),dashboard.STYLE)
                d.secret.setText("sk-"+secrets.token_hex(16))
                d.store_key()
                self.assertEqual(save.call_count,2)
                self.assertFalse(d.secret.text())
                d.close()
                self.assertTrue(win.isVisible() and not d.isVisible())
                win.showDashboard(1)
                self.assertEqual(d.selected(),win.session.tag)
                with patch.object(win.session,"resume") as resume:
                    d.use.click()
                    resume.assert_not_called()
                    d.hide()
                    win.open()
                    win.entry.setText("#ab12")
                    win.submit()
                    resume.assert_called_once_with("AB12")
                    win.entry.setText("/resume #bc23")
                    win.submit()
                    resume.assert_called_with("BC23")
                    for command in ("/resume","切换对话"):
                        win.entry.setText(command)
                        win.submit()
                        self.assertTrue(d.isVisible())
                        self.assertEqual(d.pages.currentIndex(),1)
                        d.hide()
                        win.open()
                    old=win.session.tag
                    win.entry.setText("/new")
                    win.submit()
                    self.assertNotEqual(old,win.session.tag)
                    self.assertFalse(win.session.turns)
                    win.showDashboard(1)
                    old=win.session.tag
                    d.createSession.click()
                    self.assertNotEqual(old,win.session.tag)
                    self.assertFalse(d.isVisible())
                win.showDashboard()
                with patch.object(QApplication,"quit") as quit_app:
                    win.prefs["exit_on_close"]=True
                    d.close()
                    quit_app.assert_called_once()
            finally:
                win.tray.hide()
                win.hide()
                self.app.aboutToQuit.disconnect(win.cleanup)
                win.deleteLater()
                self.app.processEvents()

    def test_success_waits_for_the_last_visible_card(self):
        from answer import Answer
        from PySide6.QtCore import QObject

        class Host(QObject):
            onRendered=island.Island.onRendered
            finish=island.Island.finish

        ui=Host()
        ui.answer=Answer(True,0)
        ui.answer.rendered.connect(ui.onRendered,Qt.ConnectionType.QueuedConnection)
        ui.state="busy"
        ui.setState=Mock()
        ui.record=Mock()
        ui.isVisible=lambda:True
        ui.autohide=Mock()
        ui.entry=Mock()
        with patch.object(island,"front",return_value=0),patch("answer.clear_frame"):
            try:
                for motion in (True,False):
                    ui.answer.motion=motion
                    ui.setState.reset_mock()
                    task=ui.task=Task(0)
                    task.kind="text"
                    task.static_overlay=True
                    for part in ("第一个文本框","第二个文本框仍在逐字显示"):
                        ui.answer.append(task,part,())
                    ui.finish(task,"回答结束",True,.12)
                    a,b=ui.answer.cards
                    self.assertIs(ui.task,task)
                    self.assertEqual(ui.setState.call_args.args[0],"busy")
                    for card in (a,b):
                        self.assertIsNotNone(card.started)
                        card.tick.stop()
                        for _ in range(120):
                            if card.finished:break
                            card.started-=.06
                            card.last-=.06
                            if card.finished_at:card.finished_at-=.06
                            card.advance()
                        self.assertTrue(card.finished)
                        self.assertEqual(card.count,len(card.text))
                        self.app.processEvents()
                        if card is a:self.assertEqual(ui.setState.call_args.args[0],"busy")
                    self.assertEqual(ui.setState.call_args.args[0],"ok")
                    self.assertIsNone(ui.task)
                    ui.autohide.start.assert_called()
                    ui.answer.retract(True)
            finally:
                ui.answer.retract(True)

    def test_late_completion_never_replaces_input(self):
        ui=Mock()
        previous=Task(0)
        previous.rendering=True
        ui.task=ui.answer.owner=previous
        ui.answer.done=True
        previous.abort.set()
        island.Island.onRendered(ui,previous)
        previous.abort.clear()
        ui.task=Task(0)
        island.Island.onRendered(ui,previous)
        ui.setState.assert_not_called()
        ui.autohide.start.assert_not_called()

    def test_credential_sources(self):
        with patch.object(storage,"read_private",side_effect=FileNotFoundError), \
             patch.object(storage.os,"getenv",return_value=""):
            self.assertEqual(storage.credential(),(None,"未配置"))
            with patch.object(storage.os,"getenv",return_value="example"):
                self.assertEqual(storage.credential(),("example","环境变量"))

    def test_chinese_subscript_glyphs(self):
        a=richtext.formula(r"A_{\text{初}}",20)
        b=richtext.formula(r"A_{\text{末}}",20)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertNotEqual(a,b)
        self.assertIsNotNone(richtext.formula(r"P=\frac{150}{1.1}\approx136.36\text{ 万元}",20))
        self.assertNotEqual(richtext.formula("A_初",20),richtext.formula("A_{末}",20))

    def test_nested_finance_formulas(self):
        raw=(r"📌 **4.772 是 $(P/A,15\%,9)$**，**0.6575 是 $(P/F,15\%,3)$**。"
             "\n"+r"$$80\times4.772\times0.6575\approx251.0\text{（万元）}$$"
             "\n"+r"## 其中 $i_1=15\%$")
        text,styles,_,eq=richtext.parse(raw,18,{})
        self.assertEqual(len(eq),4)
        self.assertNotIn("$",text)
        self.assertEqual(list(eq),[richtext.units(text[:i]) for i,ch in enumerate(text) if ch=="\u200b"])
        self.assertTrue(styles)
        self.assertIsNone(richtext.formula(r"\input{x}",18))

    def test_tools_and_scene_budgets(self):
        im=np.full((720,1280,3),235,np.uint8)
        surface=screen.Surface(im,(1280,720,0,0,1280,690))
        old=cv2.imencode(".jpg",im)[1].tobytes()
        self.assertTrue(screen.same_scene(im,old))
        im[:200]=30
        self.assertFalse(screen.same_scene(im,old))
        body=screen.request_body("为什么要折现",im,old,Context(),"high",surface,True)
        system=body["messages"][0]["content"]
        for fragment in ("只读","每行约","银行","屏幕","有空白可用","@-"):
            self.assertIn(fragment,system)
        self.assertEqual(body["reasoning_effort"],"high")
        self.assertIn("只指向模式",agent.tool_prompt(False,True))
        self.assertIn(", ".join(gateway.CHAT_KEYS),agent.tool_prompt(True,False))
        self.assertIn(", ".join(gateway.KEYS),agent.tool_prompt(False,False))
        http=Mock()
        http.post.return_value.status_code=200
        http.post.return_value.json.return_value={"choices":[{"message":{"tool_calls":[
            {"id":"opaque","type":"function","function":{"name":"wait","arguments":"{}"}}]}}]}
        task=Task(0)
        with patch.object(task,"check"):
            self.assertEqual(agent.propose(task,http,"向下滚动",[],im),{"actions":[{"op":"wait"}]})
        agent.acknowledge(task,"settled")
        self.assertEqual(task.tool_feedback[-1]["tool_call_id"],"opaque")
        self.assertIn("tools",http.post.call_args.kwargs["json"])
        self.assertEqual(http.post.call_args.kwargs["json"]["thinking"]["type"],"disabled")

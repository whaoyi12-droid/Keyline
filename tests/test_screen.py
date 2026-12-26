"""Local regressions. No real screenshots, application launches, or API requests."""
import unittest
from unittest.mock import patch
import numpy as np
import commands, programs, screen, gateway, guide, cv2, time
from desktop import Task,Halt

class ScreenTests(unittest.TestCase):
    def test_ink_paths_and_obstacles(self):
        from pen import route
        def path(box,seed=4,blocks=()):
            return route((650,240),box,None,blocks,seed)
        broad=(30,200,270,120)
        self.assertEqual(path((30,200,65,35))[0],"circle")
        self.assertEqual(path((300,200,230,80))[0],"arrow")
        self.assertEqual(path(broad)[0],"loop")
        self.assertFalse(np.array_equal(path(broad)[1][0][0],path(broad,5)[1][0][0]))
        self.assertIsNone(path(broad,blocks=[(400,0,420,700)]))
        rgb=np.full((700,900,3),255,np.uint8)
        rgb[:,400:420]=0
        scene=screen.Surface(rgb,(900,700,0,0,900,700))
        self.assertIsNone(route((650,240),broad,scene,[],4))

    def test_guide_paint(self):
        from PySide6.QtWidgets import QApplication,QWidget
        from types import SimpleNamespace
        app=QApplication.instance() or QApplication([])
        card=QWidget()
        card.setGeometry(650,180,110,120)
        card.group=SimpleNamespace(cards=[card],surface=None)
        for box in [(300,200,230,80),(30,200,270,120),(30,200,65,35)]:
            line=guide.Guide(False)
            card.lines=[line]
            line.bind(SimpleNamespace(box=box,light=False),card,0)
            with patch.object(line,"show"):
                line.connect_line()
                image=line.grab().toImage()
                self.assertTrue(any(image.constBits()[3::4]))
            line.stop(True)

    def test_all_cards_before_ink(self):
        from answer import Answer
        from unittest.mock import Mock
        a,b=Mock(finished=True,moving=None),Mock(finished=False,moving=None)
        group=Mock(cards=[a,b],done=False)
        Answer.draw_guides(group)
        group.done=True
        Answer.draw_guides(group)
        b.finished=True
        b.moving=1
        Answer.draw_guides(group)
        a.connect_lines.assert_not_called()
        b.moving=None
        Answer.draw_guides(group)
        a.connect_lines.assert_called_once()
        b.connect_lines.assert_called_once()

    def test_settled_answers_ignore_desktop_echo_and_stable_ink(self):
        from answer import Answer
        from unittest.mock import Mock
        geo=(1000,700,0,0,1000,680)
        def scene(echo=False,obstacle=False):
            image=np.full((700,1000,3),235,np.uint8)
            if echo:image[510:630:4,500:850]=20
            if obstacle:image[280:390:4,350:640]=20
            frame=screen.Surface(image,geo)
            frame.work=(100,120,800,380)
            return frame
        card=Mock(dest=(500,510,350,120,True),lines=[],moving=None,drag=None,manual=False,badge=False)
        group=Mock(cards=[card],surface=scene(),done=True,owner=None)
        group.choose.return_value=(500,510,350,120,True)
        for i in range(6):Answer.relocate(group,scene(bool(i%2)),{})
        group.choose.assert_not_called()
        card.dest=(350,280,290,110,True)
        Answer.relocate(group,scene(obstacle=True),{})
        card.relocate.assert_called_once_with(group.choose.return_value)
        Answer.relocate(group,scene(obstacle=True),{})
        group.choose.assert_called_once()
        card.manual=True
        Answer.relocate(group,scene(),{})
        Answer.relocate(group,scene(obstacle=True),{})
        card.relocate.assert_called_once()

    def test_variable_gaps(self):
        geo=(1707,1067,0,0,1707,1019)
        for x,y,w,h in [(25,560,396,264),(620,761,488,228),(620,350,468,275),
                        (15,115,304,222),(175,600,552,102),(1310,350,375,255)]:
            with self.subTest(x=x,y=y):
                image=np.zeros((1067,1707,3),np.uint8)
                image[::8]=225
                bright=y>365
                image[y:y+h,x:x+w]=255 if bright else 12
                (a,b,c,d,dark),density=screen.place(image,geo)
                self.assertTrue(a>=x and b>=y and a+c<=x+w and b+d<=y+h)
                self.assertEqual(dark,bright)
                self.assertEqual(density,0)

    def test_routes(self):
        for text,expected in [
            ("问屏 帮我理一下这页","screen"),("快速问 这题选哪个","screen"),
            ("屏幕上写了什么","plan"),("这道题怎么做？","plan"),("分别解释左右两图","plan"),
            ("任务 查看网页并翻页","plan"),("QQ 搜索","plan"),("打开新标签页","plan"),
            ("打开计算器","plan"),("打开微信并搜索小王","plan"),
            ("看图 搜索框","point"),("看图解释一下","plan"),("本地文件在哪","plan"),("本地 帮我翻下一页","direct")]:
            self.assertEqual(commands.route(text)[0],expected,text)

    def test_consent_before_capture(self):
        with patch.object(gateway,"log"),patch.object(screen,"capture") as capture:
            with self.assertRaises(Halt):
                commands.perform(Task(0),"问屏 这是什么？")
            capture.assert_not_called()

    def test_stream_header_and_fallback(self):
        t=Task(0)
        t.screen_size=(900,600,0,0,900,580)
        pixels=np.full((600,900,3),255,np.uint8)
        cv2.putText(pixels,"Xc = 1/(2 pi f C)",(280,250),0,1,(0,0,0),2)
        for parts,expected,reference in [
            (["@31","0,370,640,425\n容","抗"],"容抗",True),
            (["@-\n","整页"],"整页",False),
            (["@999,1,30,4\n无效"],"无效",False),
            (["普通回复"],"普通回复",False),
            (["@-\n正文\n","\n","第二段"],"正文\n\n第二段",False),
            (["@-\n`","``text\n@-\n","  ①\n```"],"```text\n@-\n  ①\n```",False)]:
            chunks=[]
            t.partial=chunks.append
            response=screen.Response(t,pixels,time.perf_counter(),time.perf_counter())
            with patch.object(screen,"log"):
                for s in parts:response.feed(s)
                response.feed("",True)
            self.assertEqual("".join(chunks),expected)
            self.assertEqual(bool(t.anchor),reference)

    def test_relocate_or_hide(self):
        geo=(1000,700,0,0,1000,680)
        im=np.full((700,1000,3),255,np.uint8)
        cv2.putText(im,"Xc = 1/(2 pi f C)",(295,270),0,1.1,(0,0,0),2)
        ref=guide.Anchor.create(im,geo,(290,239,350,44))
        self.assertIsNotNone(ref)
        for scale in (1,.8,1.25):
            transform=cv2.getRotationMatrix2D((420,260),0,scale)
            transform[1,2]+=125
            result=ref.locate(guide.gray_frame(cv2.warpAffine(im,transform,geo[:2]),geo))
            self.assertIsNotNone(result)
            self.assertLess(abs(result[1]-(260+125+(ref.box[1]-260)*scale)),4)
        self.assertIsNone(ref.locate(np.full((700,1000),255,np.uint8)))

    def test_shared_targets_in_split_stream(self):
        task=Task(0)
        task.screen_size=(1000,600,0,0,1000,560)
        image=np.full((600,1000,3),255,np.uint8)
        for x in (100,600):cv2.rectangle(image,(x,150),(x+200,297),(0,0,0),3)
        groups=[]
        task.section=lambda refs:groups.append([refs,""])
        def partial(chunk):groups[-1][1]+=chunk
        task.partial=partial
        text="@100,250,300,495\n左图。\n@600,250,800,495\n右图。\n@100,250,300,495;600,250,800,495\n两者相同。"
        with patch.object(screen,"log"):
            response=screen.Response(task,image,time.perf_counter(),time.perf_counter())
            for ch in text:response.feed(ch)
            response.feed("",True)
        self.assertEqual([s for refs,s in groups],["左图。","右图。","两者相同。"])
        self.assertEqual([len(refs) for refs,s in groups],[1,1,2])
        self.assertEqual(groups[2][0],groups[0][0]+groups[1][0])

    def test_ppt_gap_then_rail(self):
        im=np.zeros((800,1300,3),np.uint8)
        im[::7]=255
        im[500:680,400:860]=255
        geo=(1300,800,0,0,1300,775)
        s=screen.Surface(im,geo,True)
        s.slide=(300,150,980,580)
        r,_=s.choose([(385,122,0),(240,156,0)])
        self.assertGreaterEqual(r[0],400)
        self.assertGreaterEqual(r[1],500)
        other,_=s.choose([(385,122,0),(240,156,0)],occupied=[r[:4]])
        self.assertLessEqual(other[0]+other[2],300)
        protected,_=s.choose([(385,122,0),(240,156,0)],protected=[r[:4]])
        self.assertLessEqual(protected[0]+protected[2],300)

    def test_session_and_private_summary(self):
        from session import Session, Context
        first=Session()
        t=Task(0)
        t.kind="screen"
        t.source="powerpnt.exe"
        t.question="比较左右图 不得保存原句 00000000001"
        t.reply_text="左图是串联电路，右图是并联电路。"
        t.jpeg=b"old-frame"
        t.context=Context()
        first.record(t,True)
        ctx=first.context("为什么左图会这样",t.source)
        self.assertEqual(ctx.picture.image,b"old-frame")
        self.assertEqual(len(ctx.turns),1)
        self.assertFalse(first.context("单问 为什么左图会这样",t.source).turns)
        self.assertEqual(len(first.context("微信置顶有谁","weixin.exe").turns),1)
        self.assertIsNone(first.context("微信置顶有谁","weixin.exe").picture)
        self.assertFalse(Session().context("追问 左图",t.source).turns)
        self.assertIn("串并联",first.summary())
        for forbidden in ("old-frame","原句","00000000001","右图是"):
            self.assertNotIn(forbidden,first.summary())
        first.reset()
        self.assertFalse(first.turns)

    def test_pin_shades_and_thinking(self):
        from session import effort,Context
        self.assertEqual(effort("读一遍标题"),"off")
        self.assertEqual(effort("比较两图"),"low")
        self.assertEqual(effort("微信置顶的是谁"),"high")
        self.assertEqual(effort("深入问 容抗"),"max")
        im=np.zeros((640,800,3),np.uint8)
        im[80:144,50:290]=(13,168,105)
        im[144:336,50:290]=(59,59,61)
        im[336:,50:290]=(47,47,48)
        evidence,_=screen.list_detail(im)
        self.assertIn("#3B3B3D",evidence)
        self.assertIn("#2F2F30",evidence)
        body=screen.request_body("置顶的是谁",im,b"sample",Context(),"high")
        self.assertEqual(body["thinking"]["type"],"enabled")
        self.assertEqual(body["reasoning_effort"],"high")
        self.assertEqual(len([a for a in body['messages'][-1]['content'] if a['type']=='image_url']),2)

    def test_existing_codex_window_precedes_apps_folder(self):
        from unittest.mock import Mock
        for request in ("打开codex","任务 打开 Codex","请你帮我打开一下 Codex 吧","把 Codex 打开","可以帮我打开 Codex 吗？"):
            kind,_,goal=commands.route(request)
            self.assertEqual((kind,goal),("plan",request))
        self.assertEqual(commands.route("详细推导图里的公式")[0],"plan")
        self.assertEqual(commands.route("任务 打开QQ然后搜索小王")[0],"plan")
        task=Mock(spec=Task(0))
        with patch.object(programs,"gui") as win,patch.object(programs,"app",return_value="chatgpt.exe"),patch.object(
                programs,"catalog",side_effect=AssertionError("窗口已存在")):
            win.EnumWindows.side_effect=lambda visit,_:[visit(i,None) for i in [10,20,30]]
            win.GetWindow.return_value=win.GetWindowLong.return_value=0
            win.GetWindowText.return_value="ChatGPT"
            win.IsWindowVisible.side_effect=lambda h:h!=10
            win.GetWindowRect.return_value=(10,10,400,300)
            win.IsIconic.side_effect=lambda h:h==20
            programs.launch(task,"Codex")
            task.focus.assert_called_once_with(30)
            win.IsIconic.return_value=True
            win.IsIconic.side_effect=None
            self.assertEqual(programs.find_window("Codex"),(20,"最小化窗口"))

    def test_rich_card_layout_and_manual_lock(self):
        import answer,richtext
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QPointF
        q=QApplication.instance() or QApplication([])
        task=Task(0)
        task.static_overlay=True
        task.presentation=True
        group=answer.Answer(False,0)
        group.begin(task)
        card=answer.Card(group,())
        group.cards.append(card)
        try:
            card.add("**电场**的法向分量\n\n"+r"$\frac{E_1}{E_2}=2.2$"+"\n[资料](https://example.org)\n"+"比较一下两种介质的场强。"*4)
            card.end()
            card.apply_rect((40,40,500,300,True),True)
            self.assertEqual(len(card.equations),1)
            self.assertEqual(len(card.links),1)
            x,y,w,h=next(iter(card.doc.objects.values()))
            k=card.char_at(QPointF(x+18+w/2,y+12+h/2),True)
            card.selection=(k,k+1)
            self.assertIn(r"\frac",card.selected_text())
            px=card.face.pixelSize()
            card.manual=True
            area=card.width()*card.height()
            for mode,dx,dy in [("lt",40,0),("rb",0,55),("lb",-90,0),("rt",0,60),
                               ("rb",0,9000),("rb",8000,0),("rb",0,-9000),("rb",-9000,0)]:
                previous=card.geometry()
                card.drag=(mode,QPointF(),previous)
                card.resize_from(QPointF(dx,dy))
                self.assertLessEqual(abs(card.width()*card.height()-area),card.width()/2)
                self.assertEqual(card.full_h,card.height())
                self.assertEqual(card.height(),24+sum(card.doc.rows[-1]))
                self.assertEqual(previous.right() if "l" in mode else previous.left(),card.geometry().right() if "l" in mode else card.x())
                self.assertEqual(previous.bottom() if "t" in mode else previous.top(),card.geometry().bottom() if "t" in mode else card.y())
                self.assertEqual(card.face.pixelSize(),px)
                for x,y,w,h in card.doc.objects.values():
                    self.assertGreaterEqual(y,0)
                    self.assertLessEqual(y+h,card.height()-24)
                    self.assertLessEqual(x+w,card.width()-35)
            card.dest=(*card.geometry().getRect(),card.dark)
            before=card.geometry()
            group.plan()
            self.assertEqual(card.geometry(),before)
            self.assertIsNone(richtext.safe_url("file:///C:/run.exe"))
            self.assertIsNone(richtext.safe_url("javascript:alert(1)"))
            self.assertIsNone(richtext.safe_url("https://user@host/"))
            self.assertTrue(richtext.safe_url("https://example.org/audio.mp3"))
        finally:
            group.retract(True)
            q.processEvents()

    def test_guide_gestures_and_fixed_area_limits(self):
        import answer
        from unittest.mock import Mock
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QPointF,Qt
        q=QApplication.instance() or QApplication([])
        task=Task(0)
        task.static_overlay=task.force_lines=True
        group=answer.Answer(False,0)
        group.begin(task)
        card=answer.Card(group,())
        group.cards.append(card)
        try:
            card.add("测试长文本的自动换行，保证改变比例时文字始终完整。"*7)
            card.end()
            card.apply_rect((75,60,490,300,True),True)
            card.finished=card.guide_started=group.done=True
            card.lines=[Mock(box=(10,10,20,20)),Mock(box=(650,40,20,20))]
            tracker=group.tracker
            tracker.task=task
            tracker.drag=tracker.due=None
            tracker.keys=False
            tracker.next_poll=time.monotonic()+30
            tracker.reviewing=False
            tracker.navigation=False
            def gesture(x,y,dx,dy,ctrl,transform):
                evt=Mock()
                evt.button.return_value=Qt.MouseButton.LeftButton
                evt.modifiers.return_value=Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier
                evt.position.return_value=QPointF(x,y)
                evt.globalPosition.return_value=QPointF(card.pos())+QPointF(x,y)
                card.mousePressEvent(evt)
                with patch.object(guide,"U") as native:
                    native.GetAsyncKeyState.side_effect=lambda k:32768 if k==1 else 0
                    tracker.observe()
                    evt.position.return_value=evt.position.return_value+QPointF(dx,dy)
                    evt.globalPosition.return_value=evt.globalPosition.return_value+QPointF(dx,dy)
                    card.mouseMoveEvent(evt)
                    if transform:card.connect_lines()
                    for line in card.lines:
                        if transform:line.animate_to.assert_called_once_with(0,True)
                        else:line.animate_to.assert_not_called()
                        line.connect_line.assert_not_called()
                    card.mouseReleaseEvent(evt)
                    native.GetAsyncKeyState.side_effect=None
                    native.GetAsyncKeyState.return_value=0
                    tracker.observe()
                    self.assertIsNone(tracker.due)
                    for line in card.lines:
                        self.assertEqual(line.connect_line.call_count,int(transform))
                        line.stop.assert_not_called()
                        line.reset_mock()
            with patch.object(QApplication,"clipboard") as clip:
                gesture(80,45,45,10,False,True)
                gesture(30,24,95,0,True,False)
                clip.return_value.setText.assert_called_once()
                start=card.geometry()
                gesture(card.width()-4,card.height()-4,0,105,False,True)
                self.assertLess(card.width(),start.width())
                self.assertGreater(card.height(),start.height())
                gesture(card.width()-4,card.height()-4,210,0,False,True)
                self.assertLessEqual(abs(start.width()*start.height()-card.width()*card.height()),card.width()/2)
        finally:
            group.retract(True)
            q.processEvents()

    def test_run_consent_and_cross_window(self):
        from unittest.mock import Mock
        from session import Session
        import island
        ui=Mock()
        ui.state="edit"
        ui.needs_key=False
        ui.authorized=False
        ui.pending=None
        ui.task=None
        ui.entry.composing=False
        ui.entry.text.return_value="问屏 这句话什么意思"
        ui.target=0
        ui.targetPid=0
        ui.hwnd=0
        ui.answer.owner=None
        ui.session=Session()
        with patch.object(island,"U"),patch.object(island,"QTimer") as timer,patch.object(island,"QApplication"):
            island.Island.submit(ui)
            self.assertFalse(ui.authorized)
            self.assertIsNone(ui.task)
            timer.singleShot.assert_not_called()
            ui.state="confirm"
            island.Island.submit(ui)
            self.assertTrue(ui.authorized)
            self.assertEqual(timer.singleShot.call_count,1)
            ui.state="edit"
            ui.task=None
            island.Island.submit(ui)
            self.assertEqual(timer.singleShot.call_count,2)
            ui.task=None
            ui.entry.text.return_value="任务 在 QQ 里滚动列表"
            with patch.object(island.threading,"Thread"):
                island.Island.submit(ui)
            self.assertEqual(ui.task.kind,"plan")
            self.assertTrue(ui.authorized)
            self.assertIn("跨应用另确认","".join(ui.scopeRows))

    def test_multiline_history_and_composition(self):
        from unittest.mock import Mock
        from PySide6.QtWidgets import QApplication,QWidget
        from PySide6.QtGui import QInputMethodEvent
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from island import Entry
        q=QApplication.instance() or QApplication([])
        parent=QWidget()
        parent.fitEntry=Mock()
        parent.submit=Mock()
        e=Entry(parent)
        key=Qt.Key
        ctrl=Qt.KeyboardModifier.ControlModifier
        shift=Qt.KeyboardModifier.ShiftModifier
        e.remember("上一条")
        e.setText("第一行")
        QTest.keyClick(e,key.Key_Return,shift)
        self.assertEqual(e.text(),"第一行\n")
        QTest.keyClick(e,key.Key_Up)
        self.assertLess(e.textCursor().position(),4)
        QTest.keyClick(e,key.Key_Down)
        cur=e.textCursor().position()
        QTest.keyClick(e,key.Key_Left,ctrl)
        QTest.keyClick(e,key.Key_Right,ctrl|shift)
        self.assertFalse(e.textCursor().hasSelection())
        self.assertEqual(e.textCursor().position(),cur)
        QTest.keyClick(e,key.Key_Up,ctrl)
        self.assertEqual(e.text(),"上一条")
        QTest.keyClick(e,key.Key_Down,ctrl)
        self.assertEqual(e.text(),"第一行\n")
        q.sendEvent(e,QInputMethodEvent("gong",[]))
        QTest.keyClick(e,key.Key_Return)
        parent.submit.assert_not_called()
        commit=QInputMethodEvent()
        commit.setCommitString("工")
        q.sendEvent(e,commit)
        QTest.keyClick(e,key.Key_Return)
        parent.submit.assert_called_once()
        parent.deleteLater()

    def test_launch_is_exact(self):
        items={"模拟应用":("模拟应用","app","demo","")}
        with patch.object(programs,"catalog",return_value=items):
            self.assertEqual(programs.resolve("模拟应用")[2],"demo")
            for name in ["模拟","模拟应用 --option","卸载模拟应用"]:
                with self.assertRaises(Halt):programs.resolve(name)
            for name in ["打开 a & b",r"启动 D:\x.exe","打开 https://example.org"]:
                self.assertIsNone(programs.query(name))

    def test_conversation_header_not_body(self):
        rect=(0,0,1400,900)
        def header(text,background):
            im=np.full((900,1400,3),25,np.uint8)
            im[:,389]=52
            im[160:,400:]=background
            cv2.putText(im,text,(420,97),cv2.FONT_HERSHEY_SIMPLEX,.87,(245,245,245),2)
            return guide.conversation_mark(im,rect,144)
        before=header("VR pipe design",0)
        self.assertIsNotNone(before)
        self.assertFalse(guide.title_changed(before,header("VR pipe design",245)))
        self.assertTrue(guide.title_changed(before,header("High voltage",0)))
        self.assertFalse(guide.title_changed(before,None))

    def test_shared_session_mixed_tasks_and_stopped_translation(self):
        from session import Session,history_messages
        session=Session()
        for idx,kind in enumerate(("screen","agent","direct","translate")):
            t=Task(0)
            t.kind=kind
            t.source=("powerpnt.exe","qq.exe","excel.exe","chrome.exe")[idx]
            t.question=("本题代号是紫杉七号","向下滚动一次","下一页","连续翻译")[idx]
            t.context=session.context(t.question,t.source)
            self.assertEqual(len(history_messages(t)),2*idx)
            t.reply_text=("知道了","滚动完成","已翻页","能量守恒")[idx]
            t.jpeg=b"ppt" if idx==0 else b"not-a-screen"
            if kind=="agent":t.dialogue=["追加指令：先看左侧"]
            if kind=="translate":
                t.translated_pages=1
                t.abort.set()
            session.record(t,not t.abort.is_set())
            session.record(t,True)
        ctx=session.context("只回答代号","powerpnt.exe")
        self.assertEqual(len(ctx.turns),4)
        self.assertIn("紫杉七号",ctx.messages()[0]["content"])
        self.assertIn("先看左侧",ctx.messages()[2]["content"])
        self.assertEqual(ctx.messages()[-1]["content"],"能量守恒")
        self.assertEqual(ctx.picture.image,b"ppt")
        self.assertTrue(all(isinstance(m["content"],str) for m in ctx.messages()))
        t=Task(0)
        t.kind="screen"
        t.question="单问 独立问题"
        t.context=session.context(t.question,"powerpnt.exe")
        self.assertFalse(t.context.turns or t.context.picture)
        t.reply_text="隔离回答"
        session.record(t,True)
        self.assertEqual(len(session.turns),4)
        session.reset()
        self.assertFalse(session.context("上题代号","powerpnt.exe").turns)

    def test_numbering_and_search_scope(self):
        for goal in ("给每个视频标序号","帮我识别一下这个游戏","识别画面然后点击按钮",
                     "帮我把QQ的群聊标为已读","任务 搜索微信网页版","在微信里搜索小明","连续翻译这个关于Excel的网页"):
            self.assertEqual(commands.route(goal),("plan",None,goal))
        self.assertTrue(screen.NUMBER.search("每个视频标序号"))

    def test_format_offsets_and_mouse_limits(self):
        from answer import styled
        text,spans=styled("📌**公式** *V* 2*3*4")
        self.assertEqual(text,"📌公式 V 2*3*4")
        self.assertEqual([(s.start,s.length) for s in spans],[(2,2),(5,1)])
        self.assertTrue(spans[1].format.fontItalic())
        act=dict(op="drag",label="滑块",risk="low",x=120,y=500,x2=845,y2=500)
        gateway.inspect_action(act)
        for invalid in [dict(act,x2=1001),dict(act,y2=None),
                        dict(act,op="scroll",direction="down",ticks=99),
                        dict(act,op="key",key="enter")]:
            with self.assertRaises(Halt):gateway.inspect_action(invalid,chat=True)

    def test_drag_releases_button_on_stop(self):
        import agent
        from unittest.mock import Mock
        t=Task(0)
        t.released=Mock()
        stream=Mock()
        frame=stream.read.return_value=np.zeros((90,160,3),np.uint8)
        events=[]
        def send(events_in):
            events.append(events_in[0].p.mouse.flags)
            t.abort.set()
        with patch.object(agent,"point",return_value=(20,30)),patch.object(agent,"U"),patch.object(
                agent,"hit"),patch.object(agent.gui,"GetCursorPos",return_value=(20,30)),patch.object(agent,"send",send):
            with self.assertRaises(Halt):
                agent.drag(t,stream,frame,dict(x=50,y=50,x2=950,y2=50))
        self.assertEqual(events,[2,4])

    def test_idle_motion_does_not_override_real_target_changes(self):
        import agent,reading
        from types import SimpleNamespace
        stream=SimpleNamespace(motion=agent.Motion())
        base=np.full((576,1024,4),40,np.uint8)
        base[260:320,820:920]=225
        for j in range(10):
            active=base.copy()
            active[64:420,64:368]=30+18*j
            stream.motion.sample(active,j*.06)
        point=dict(op="click",x=850,y=500)
        with patch.object(agent.time,"monotonic",return_value=.56):
            self.assertGreater(agent.change(base,active),.045)
            self.assertFalse(agent.stale(stream,base,active,point))
            self.assertFalse(agent.stale(stream,base,active,dict(op="done")))
            self.assertFalse(reading.differs(reading.sample(base),reading.sample(active),stream))
            self.assertTrue(agent.stale(stream,base,active,dict(op="drag",x=850,y=500,x2=200,y2=350)))
            moved=active.copy()
            moved[260:320,820:920]=40
            moved[360:420,820:920]=225
            self.assertTrue(agent.stale(stream,base,moved,point))
            self.assertTrue(agent.stale(stream,base,active,dict(op="click",x=250,y=350)))
            newpage=active.copy()
            newpage[180:480,410:745]=245
            self.assertTrue(agent.stale(stream,base,newpage,point))
            self.assertTrue(reading.differs(reading.sample(base),reading.sample(newpage),stream))
        with patch.object(agent.time,"monotonic",return_value=1.9):
            self.assertTrue(agent.stale(stream,base,active,point))
        stream.motion=agent.Motion()
        for j in range(10):stream.motion.sample(base if j<6 else active,j*.06)
        with patch.object(agent.time,"monotonic",return_value=.56):
            self.assertTrue(agent.stale(stream,base,active,point))

    def test_delayed_frame_after_cancel(self):
        task=Task(0)
        task.abort.set()
        with patch.object(screen,"capture") as capture:
            with self.assertRaises(Halt):screen.respond(task,"读屏","unused")
            capture.assert_not_called()

if __name__=="__main__":unittest.main()

"""Keyline. Run on the Windows desktop with Python 3.12 + PySide6."""
import os, sys, re, math, ctypes as C, time, threading, contextlib
from ctypes import wintypes as W
from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, Signal, QEvent
from PySide6.QtGui import (QPainter,QColor,QPen,QFont,QCursor,QFontMetrics,QTextCursor,QTextOption,QBrush,QLinearGradient)
from PySide6.QtWidgets import QApplication,QWidget,QMenu,QSystemTrayIcon,QPlainTextEdit
from brand import icon, mark, emblem, ramp as gradient, IDLE_PERIOD
from updates import VERSION
TITLE="Keyline v"+VERSION
from desktop import U,BASE,front,pid,gui,Task,Halt,bridge,physical,app
from commands import perform,route,session_control,examples
import gateway, programs, storage
from dashboard import Dashboard,SecretField
from answer import Answer
from session import Session,Context
from guide import clear_frame,is_wheel

HOT=0x4D51
HOTKEY="Ctrl + Alt + 空格"
WID=584
def font(px,bold=False):
    f=QFont("Microsoft YaHei UI")
    f.setPixelSize(px)
    if bold:f.setWeight(QFont.Weight.DemiBold)
    return f

SPLIT={"key","preview","prefill","update","feedback","edit","help","confirm","busy","ok","error"}

class Entry(QPlainTextEdit):
    def __init__(self,parent):
        super().__init__(parent)
        self.composing=False
        self.history=[]
        self.browse=None
        self.draft=""
        self.setFont(font(16))
        self.document().setDocumentMargin(0)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setTabChangesFocus(True)
        self.setPlaceholderText("问屏、打开应用，或描述操作任务")
        self.setAccessibleName("Keyline 指令")
        self.setStyleSheet("QPlainTextEdit{background:transparent;border:none;color:#12181c;selection-background-color:#10786d;selection-color:white;padding:0}")
        self.viewport().setAutoFillBackground(False)
        self.reflow=QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(parent.fitEntry)
        self.document().documentLayout().documentSizeChanged.connect(lambda *_:self.reflow.start(0))
        self.textChanged.connect(self.changed)

    def text(self):return self.toPlainText()

    def setText(self,value):
        self.setPlainText(value)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def changed(self):
        self.browse=None
        self.reflow.start(0)

    def remember(self,value):
        if value and (not self.history or self.history[-1]!=value):
            self.history.append(value)
        self.browse=None
        self.draft=""

    def recall(self,direction):
        if not self.history:return
        index=self.browse
        if index is None:
            if direction>0:return
            self.draft=self.text()
            index=len(self.history)
        index=max(0,min(len(self.history),index+direction))
        self.setText(self.draft if index==len(self.history) else self.history[index])
        self.browse=index if index<len(self.history) else None

    def mousePressEvent(self,e):
        if self.isReadOnly():
            if e.button()==Qt.MouseButton.RightButton:
                self.parent().cancel()
            else:self.parent().revise()
            e.accept()
            return
        super().mousePressEvent(e)
    def setPlaceholderText(self,text):
        self.hint=text
        super().setPlaceholderText("" if self.composing else text)

    def inputMethodEvent(self,e):
        self.composing=bool(e.preeditString())
        super().setPlaceholderText("" if self.composing else self.hint)
        super().inputMethodEvent(e)
        self.viewport().update()

    def focusOutEvent(self,e):
        super().focusOutEvent(e)
        self.composing=False
        super().setPlaceholderText(self.hint)
    def keyPressEvent(self,e):
        if self.composing:
            if e.key() in (Qt.Key.Key_Enter,Qt.Key.Key_Return):
                e.accept()
                return
            return super().keyPressEvent(e)
        if e.key()==Qt.Key.Key_Escape:
            if self.parent().task:self.parent().cancel()
            else:self.parent().collapse(True)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if e.key() in (Qt.Key.Key_Left,Qt.Key.Key_Right):
                e.accept()
                return
            if e.key() in (Qt.Key.Key_Up,Qt.Key.Key_Down):
                self.recall(-1 if e.key()==Qt.Key.Key_Up else 1)
                return
        if e.key() in (Qt.Key.Key_Enter,Qt.Key.Key_Return):
            e.accept()
            if e.isAutoRepeat():return
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
            else:self.parent().submit()
            return
        super().keyPressEvent(e)

class Activity(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Keyline · 操作记录")
        self.setReadOnly(True)
        self.resize(720,500)
        self.setFont(font(14))
        self.setStyleSheet("background:#f6f9ff;color:#192e49;padding:16px;border:none")
        self.timer=QTimer(self);self.timer.setInterval(400)
        self.timer.timeout.connect(self.refresh)
        self.old=None
    def showEvent(self,event):
        self.old=None;self.refresh();self.timer.start()
        super().showEvent(event)
    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)
    def refresh(self):
        rows=gateway.recent()
        if self.old==rows:return
        self.old=rows
        lines=["最近 240 条   /   重启后保留步骤和中止原因","项目中的 steps.jsonl 保留计时、坐标和状态，不保存截图或输入正文。"]
        for row in rows:
            if row["event"]=="开始":
                lines+=["",row["time"]+"    "+row["task"]+"    "+row["app"]+"    "+
                        {"plan":"工具调度","screen":"主屏问答","launch":"打开应用","agent":"DeepSeek 连续","point":"视觉指向","direct":"本机"}.get(row["route"],row["route"])]
                continue
            line=str(row["step"]).rjust(2)+"    "+row["event"]
            if "op" in row:line+="  "+("启动" if row["op"]=="launch" else gateway.KINDS.get(row["op"],row["op"]))
            if row.get("reason") and not row.get("detail"):line+="  "+row["reason"]
            if row.get("winerror"):line+="  Windows "+str(row["winerror"])
            for field in ("target","action","path","key","detail"):
                if row.get(field):line+="  "+row[field]
            if "x" in row:line+="  (%s, %s)"%(row["x"],row["y"])
            if "rounds" in row:line+=f"  历史 {row['rounds']} 轮"+(" · 含旧图" if row.get("previous_image") else "")
            if "frames" in row:line+="  %s 框"%row["frames"]
            if "links" in row:line+="  %s 条线"%row["links"]
            if "width" in row and "height" in row:line+="  %s × %s"%(row["width"],row["height"])
            if "length" in row:line+="  "+str(row["length"])+" 字"
            for field,label in [("grab_ms","截图"),("model_ms","模型"),("check_ms","检查"),("send_ms","执行"),("settle_ms","复查"),("peak_ms","单帧峰值"),("elapsed_ms","总计")]:
                if field in row:line+="   "+label+" "+str(row[field])+" ms"
            lines.append(line)
        self.setPlainText("\n".join(lines))
        bar=self.verticalScrollBar()
        bar.setValue(bar.maximum())

class Island(QWidget):
    preparing=Signal(object,str,str,object)
    translation=Signal(object,float,object,object)
    inquiry=Signal(object,str,object,object)
    partial=Signal(object,object)
    status=Signal(object,str)
    done=Signal(object,str,bool,float)
    def __init__(self):
        super().__init__(None,Qt.WindowType.FramelessWindowHint|Qt.WindowType.Tool|
                         Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.NoDropShadowWindowHint)
        self.setWindowTitle(TITLE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.authorized=False
        self.scopeRows=[]
        self.extra=0
        self.entry=Entry(self);self.entry.hide()
        self.needs_key=not bool(storage.cloud_key())
        self.keyEntry=SecretField(self)
        self.keyEntry.setFont(font(16))
        self.keyEntry.installEventFilter(self)
        self.keyEntry.setStyleSheet("border:0;background:transparent;color:#192940;padding:0")
        self.keyEntry.hide()
        self.keyEntry.returnPressed.connect(self.saveKey)
        self.prefs=storage.preferences()
        # Entry consumes the key, so a confirmation requires a separate press.
        self.state="idle";self.width0=86.;self.height0=12.;self.top0=-3.
        self.dims=(86,12,-3);self.task=None;self.last="";self.label=""
        self.target=0;self.targetPid=0
        self.auto_open=False;self.hover_at=None;self.hover_armed=True;self.outside_at=None
        self.phase=time.perf_counter()
        self.t=0.;self.pending=None
        self.hwnd=int(self.winId())
        self.motion=W.BOOL(1)
        U.SystemParametersInfoW(0x1042,0,C.byref(self.motion),0)
        self.system_motion=bool(self.motion.value)
        self.answer=Answer(self.system_motion,self.hwnd)
        self.applySettings()
        self.answer.dismiss.connect(self.cancel)
        self.answer.rendered.connect(self.onRendered,Qt.ConnectionType.QueuedConnection)
        self.answer.hint.connect(self.cardHint)
        self.answer.open_link.connect(self.openLink)
        self.partial.connect(self.writeAnswer)
        self.preparing.connect(self.prepareTask)
        self.translation.connect(self.paintTranslation)
        self.inquiry.connect(self.presentQuestion)
        clear_frame(self)
        threading.Thread(target=programs.catalog,daemon=True).start()
        self.autohide=QTimer(self);self.autohide.setSingleShot(True)
        self.autohide.timeout.connect(self.collapse)
        self.status.connect(self.progress);self.done.connect(self.finish)
        self.timer=QTimer(self);self.timer.setTimerType(Qt.TimerType.PreciseTimer);self.timer.timeout.connect(self.animate)
        self.poll=QTimer(self);self.poll.timeout.connect(self.observe);self.poll.start(85)
        self.lastTick=time.perf_counter()
        self.registered=bool(U.RegisterHotKey(self.hwnd,HOT,0x4003,0x20))
        self.tray=QSystemTrayIcon(icon(),self)
        self.activity=Activity()
        self.session=Session(archive=True)
        self.dashboard=None
        self.context=Context()
        self.journal=QPlainTextEdit()
        self.journal.setWindowTitle("Keyline · 本地记忆")
        self.journal.setReadOnly(True)
        self.journal.resize(760,480)
        self.journal.setFont(font(14))
        self.menu=QMenu()
        self.menu.addAction("打开工作台",self.showDashboard)
        self.menu.addAction("会话日志",lambda:self.showDashboard(1))
        self.menu.addSeparator()
        self.menu.addAction("键入指令",self.open)
        self.menu.addAction("问屏",self.ask)
        self.menu.addAction("命令示例",self.help)
        self.menu.addAction("操作记录",self.showHistory)
        self.menu.addAction("本地记忆",self.showJournal)
        self.menu.addAction("新对话",self.fresh)
        self.menu.addSeparator()
        self.menu.addAction("停止当前操作",self.cancel)
        self.menu.addAction("退出 Keyline",self.quitSession)
        self.tray.setToolTip("Keyline  "+VERSION+"  ·  "+(HOTKEY if self.registered else "点击顶部短条"))
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.fromTray);self.tray.show()
        self.remember()
        self.geometryNow()
        self.show()
        # Recordable overlay. Agent frames come from the target HWND alone.
        if self.needs_key:self.collapse()
        else:
            self.setState("welcome","Keyline   ·   "+(HOTKEY if self.registered else "点击这里输入"))
            self.autohide.start(3500)
        QApplication.instance().aboutToQuit.connect(self.cleanup)
        QApplication.primaryScreen().availableGeometryChanged.connect(self.geometryNow)
    def showEvent(self,e):
        super().showEvent(e)
        # Qt applies system corners when showing a native tool window.
        QTimer.singleShot(0,lambda:clear_frame(self))

    def eventFilter(self,obj,event):
        if obj is self.keyEntry and event.type()==QEvent.Type.KeyPress and event.key()==Qt.Key.Key_Escape:
            self.collapse(True)
            return True
        return super().eventFilter(obj,event)

    def applySettings(self):
        self.motion.value=int(self.system_motion and self.prefs["motion"])
        self.answer.motion=bool(self.motion.value)
        if hasattr(self,"timer"):self.timer.start(16)

    def showDashboard(self,index=0):
        if self.dashboard is None:
            self.dashboard=Dashboard(self.session,self.prefs,icon())
            self.dashboard.resume.connect(self.resumeSession)
            self.dashboard.newRequested.connect(self.newFromDashboard)
            self.dashboard.changed.connect(self.applySettings)
            self.dashboard.keySaved.connect(self.keySaved)
            self.dashboard.exitRequested.connect(self.quitSession)
            self.dashboard.launchRequested.connect(self.launchUpdate)
        if not self.task:self.collapse()
        self.dashboard.show_page(int(index))
        self.dashboard.showNormal()
        self.dashboard.raise_()
        self.dashboard.activateWindow()

    def launchUpdate(self,exe):
        import subprocess
        if self.task or self.entry.text() or self.keyEntry.text() or self.dashboard.secret.text():
            self.dashboard.updateStatus.setText("请先结束任务和输入，再点击启动新版")
            return
        try:
            subprocess.Popen([str(exe),"--after-update"],cwd=str(exe.parent),
                env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT="1"))
        except OSError:
            self.dashboard.updateStatus.setText("启动失败，请点击启动新版重试")
            return
        self.quitSession()

    def configureKey(self):
        if self.task:return
        self.pending=None
        self.auto_open=False
        self.extra=0
        self.keyEntry.clear()
        self.setState("key","DeepSeek   ·   Enter 加密保存   ·   Esc 返回")
        self.show();self.raise_();self.activateWindow();U.SetForegroundWindow(self.hwnd)
        self.keyEntry.setFocus()

    def saveKey(self):
        if self.state!="key":return
        try:storage.save_key(self.keyEntry.text())
        except ValueError as exc:
            self.setState("key",str(exc));return
        except OSError:
            self.setState("key","未保存，请检查 Windows 用户权限");return
        finally:self.keyEntry.clear()
        self.keySaved()

    def keySaved(self):
        self.needs_key=False
        if self.dashboard:self.dashboard.key_configured("本机加密存储")
        if not self.task:
            self.collapse(True)
            self.setState("tip","密钥已加密保存，下次请求时验证")
            self.autohide.start(2200)

    def newFromDashboard(self):
        if self.task:
            self.dashboard.info.setText("请先完成或停止当前任务")
            return
        self.dashboard.hide()
        self.fresh()
        self.open()
        self.setState("edit","新会话 #"+self.session.tag+"  ·  输入 /resume 继续其他会话")

    def resumeSession(self,tag):
        dash=self.dashboard if self.dashboard and self.dashboard.isVisible() else None
        error=""
        if self.task:error="请先完成或停止当前任务"
        elif not storage.TAG.fullmatch(tag):error="会话编号无效"
        else:
            try:self.session.resume(tag)
            except (ValueError,OSError):error="未找到会话或当前用户无法解密"
        if error:
            if dash:dash.info.setText(error)
            else:self.setState("edit",error)
            return
        if dash:dash.hide()
        self.entry.clear()
        self.entry.history.clear()
        self.entry.draft=""
        self.context=Context()
        self.last=""
        self.open()
        self.setState("edit","已继续 #"+tag+"  ·  后续请求可引用该会话文字")

    def record(self,task,ok):
        self.session.record(task,ok)
        if self.dashboard and self.dashboard.isVisible():self.dashboard.refresh()
        if self.session.write_error:
            self.tray.showMessage("Keyline","会话未能加密写入，仅保留在本次运行中。")

    def quitSession(self):
        self.cancel()
        QApplication.quit()
    def cleanup(self):
        self.cancel()
        if self.session.write_error:self.session.persist()
        with contextlib.suppress(OSError):self.session.save()
        self.session.reset()
        U.UnregisterHotKey(self.hwnd,HOT);U.UnregisterHotKey(self.hwnd,HOT+1)
        self.tray.hide()
        bridge.close()
    def fromTray(self,r):
        if r==QSystemTrayIcon.ActivationReason.Trigger:self.showDashboard()
    def nativeEvent(self,kind,msg):
        m=W.MSG.from_address(int(msg))
        if m.message==0xff and hasattr(self,"answer") and is_wheel(m.lParam):
            if self.task and self.task.kind=="translate":self.task.scroll_time=time.monotonic()
            else:self.answer.tracker.changed()
        if m.message==0x8001:
            QTimer.singleShot(0,self.showDashboard)
            return True,0
        if m.message==0x0312:
            if m.wParam==HOT:QTimer.singleShot(0,self.toggle)
            elif m.wParam==HOT+1:QTimer.singleShot(0,self.cancel)
            return True,0
        if m.message==0x21 and hasattr(self,"state"):self.remember()
        return super().nativeEvent(kind,msg)
    def remember(self):
        h=front()
        if h and gui.IsWindow(h) and pid(h)!=os.getpid() and gui.GetClassName(h) not in ('Shell_TrayWnd','NotifyIconOverflowWindow','#32768'):
            self.target=h;self.targetPid=pid(h)
    def cardHint(self,text):
        if not self.task and self.state in ("idle","hint","ok","tip","welcome"):
            self.setState("tip",text)
            self.autohide.start(2400)

    def openLink(self,raw):
        from richtext import safe_url
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QMessageBox
        url=safe_url(raw)
        if not url:return
        if self.task:
            self.entry.setToolTip("请先结束当前任务，再打开链接")
            return
        owner=self.answer.owner
        if not owner:return
        box=QMessageBox(self)
        box.setWindowTitle("Keyline · 外部内容")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("用默认浏览器访问 "+url.host()+" 吗？")
        box.setInformativeText(bytes(url.toEncoded()).decode("ascii"))
        accept=box.addButton("打开",QMessageBox.ButtonRole.AcceptRole)
        cancel=box.addButton("取消",QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,True)
        U.UnregisterHotKey(self.hwnd,HOT+1)
        box.exec()
        if self.answer.owner is owner:
            U.RegisterHotKey(self.hwnd,HOT+1,0x4000,27)
            if box.clickedButton() is accept and not QDesktopServices.openUrl(url):
                self.cardHint("浏览器未能打开该链接")
        box.deleteLater()

    def hoverInput(self):
        if not self.prefs["hover"]:return
        point=self.mapFromGlobal(QCursor.pos())
        near=self.rect().adjusted(0,-10,0,-8).contains(point)
        now=time.monotonic()
        if not near:
            self.hover_at=None
            self.hover_armed=True
            if self.outside_at is None:self.outside_at=now
            if self.state=="preview" and now-self.outside_at>1.3:
                self.auto_open=False
                self.collapse()
            return
        self.outside_at=None
        if not self.hover_armed:return
        if self.task or self.state not in ("hint","idle","welcome","ok","error","tip"):return
        if self.hover_at is None:self.hover_at=now
        if now-self.hover_at<.13:return
        self.hover_armed=False
        self.remember()
        self.setState("preview","点击输入   ·   "+HOTKEY if self.registered else "点击右侧输入")
        self.auto_open=True

    def observe(self):
        self.hoverInput()
        if self.task and self.task.kind=="translate" and getattr(self.task,"view",0):
            if front()!=self.task.h:
                self.cancel();return
            if any(U.GetAsyncKeyState(k)&0x8000 for k in (33,34,35,36,38,40)):self.task.scroll_time=time.monotonic()
        if self.state in ("feedback","update") and self.task:
            h=front()
            if h and h not in (self.hwnd,self.task.h) and gui.IsWindow(h) and pid(h)!=os.getpid():
                self.cancel()
            return
        watching=self.task or self.answer.owner
        if watching and getattr(watching,"view",0):
            h=front()
            if h and h!=watching.view and gui.IsWindow(h) and pid(h)!=os.getpid():
                self.dismissAnswer()
                if self.task is watching:
                    watching.abort.set()
                    self.record(watching,False)
                    self.task=None
                    U.UnregisterHotKey(self.hwnd,HOT+1)
                    self.show()
                    self.collapse()
                return
        if self.answer.owner and not self.answer.closing:self.answer.tracker.observe()
        if self.state in ("idle","hint","ok","error","welcome","tip"):
            self.remember()
        if self.state=="idle" and self.prefs["hover"]:
            pos=QCursor.pos();g=QApplication.primaryScreen().availableGeometry()
            if abs(pos.x()-g.center().x())<47 and 0<=pos.y()-g.top()<10:
                self.setState("hint",HOTKEY if self.registered else "点击键入指令")
        elif self.state=="hint":
            pos=self.mapFromGlobal(QCursor.pos())
            if not self.rect().adjusted(-10,-10,10,12).contains(pos):
                self.collapse()
        elif self.state in ("edit","confirm","help") and not self.isActiveWindow() and time.perf_counter()-self.opened>.4:
            if front()!=self.hwnd and not self.menu.isVisible():
                self.collapse()
        elif self.state=="busy" and self.task:
            if U.GetAsyncKeyState(27)&0x8000:self.cancel()
    def panelHeight(self):
        return 78+self.extra+(84 if self.state=="help" else 21*(len(self.scopeRows)-1) if self.state=="confirm" else 0)

    def fitEntry(self):
        if self.state not in SPLIT or not self.entry.isVisible():return
        doc=self.entry.document()
        lines=0
        block=doc.begin()
        while block.isValid():
            doc.documentLayout().blockBoundingRect(block)
            lines+=max(1,block.lineCount())
            block=block.next()
        extra=(min(8,max(1,lines))-1)*self.entry.fontMetrics().lineSpacing()
        if extra!=self.extra:
            self.extra=extra
            self.dims=(WID,self.panelHeight(),9)
            self.lastTick=time.perf_counter()
            self.timer.start(16)
        self.entry.ensureCursorVisible()

    def geometryNow(self,*args):
        g=QApplication.primaryScreen().availableGeometry()
        w,h=round(self.width0),round(self.height0)
        self.setGeometry(g.center().x()-w//2-10,g.top()+round(self.top0),w+20,h+14)
        self.keyEntry.setGeometry(122,14,max(10,w-172),31)
        self.entry.setGeometry(122,16,max(10,w-172),max(24,min(27+self.extra,h-47)))
    def setState(self,state,label=""):
        self.autohide.stop()
        if (state!=self.state and {state,self.state}!={"busy","prefill"}
                and not {state,self.state} <= {"preview","edit","help"}):
            self.phase=time.perf_counter()
        self.state=state;self.label=label
        if state!="key":self.keyEntry.hide()
        if state not in SPLIT or state=="key":self.entry.hide()
        editing=state in ("edit","help","feedback","update","prefill")
        self.entry.setReadOnly(not editing)
        self.entry.setFocusPolicy(Qt.FocusPolicy.StrongFocus if editing else Qt.FocusPolicy.NoFocus)
        self.entry.setToolTip(label if state in ("busy","error","confirm","ok") else "")
        hints={"prefill":"可以先写下一问…","update":"修改目标，或追加下一项…",
               "feedback":"回复助手…","busy":"补充指令或安排下一项","confirm":"",
               "ok":"继续输入指令","error":"继续输入指令"}
        self.entry.setPlaceholderText(hints.get(state,"问屏、打开应用，或描述操作任务"))
        if state=="idle":self.dims=(86,12,-3)
        elif state=="hint":self.dims=(222,36,0)
        elif state in SPLIT:
            if not self.entry.text():self.extra=0
            self.dims=(WID,self.panelHeight(),9)
            self.entry.reflow.start(0)
        else:
            w=QFontMetrics(font(14,True)).horizontalAdvance(label)+116
            self.dims=(max(218,min(590,w)),46,8)
        self.lastTick=time.perf_counter()
        self.timer.start(16);self.animate()
    def stage(self):
        if self.state!="busy":
            return {"key":"配置密钥","preview":"点击输入","ok":"已完成","error":"已停止" if self.label=="已停止" else "请接手",
                    "prefill":"正在回答","update":"等你补充","feedback":"等你确认","edit":"等你输入","help":"指令示例","confirm":"回车确认"}.get(self.state,"")
        if getattr(self.task,"rendering",False):return "正在回答"
        if getattr(self.task,"kind","")=="plan":return "选择工具"
        if getattr(self.task,"kind","")=="text":return "正在回答"
        if getattr(self.task,"kind","")=="screen":
            return "正在回答" if "回答" in self.label else "正在读屏"
        if getattr(self.task,"kind","")=="launch":return "正在打开"
        if getattr(self.task,"chat_caption",""):return self.task.chat_caption
        if "输入" in self.label:return "正在输入"
        if "复查" in self.label:return "正在核对"
        if "点击" in self.label:return "正在点击"
        return getattr(self.task,"caption","正在执行")
    def revise(self):
        if self.state=="feedback":
            self.entry.setFocus();return
        if self.state=="preview":return self.open(keep_answer=True)
        if self.task and (self.task.kind in ("screen","text") or getattr(self.task,"rendering",False)):
            if not self.isVisible():return
            self.setState("prefill","正在回答，按 Enter 排入下一问")
            self.activateWindow();U.SetForegroundWindow(self.hwnd)
            self.entry.setFocus()
            return
        if self.task and self.task.kind=="agent":
            if self.state=="feedback":
                self.entry.setFocus();return
            self.task.editing.set()
            self.entry.clear()
            self.setState("update","原任务保留   ·   Enter 补充，留空回车继续   ·   Esc 停止")
            self.show();self.activateWindow();U.SetForegroundWindow(self.hwnd)
            self.entry.setFocus()
            return
        # Detach before any late status/result from the old worker arrives.
        interrupted=self.task
        if interrupted:
            if interrupted.kind=="translate":
                self.cancel()
                self.open()
                return
            interrupted.abort.set()
            self.task=None
            self.record(interrupted,False)
            U.UnregisterHotKey(self.hwnd,HOT+1)
        self.open()
        self.entry.selectAll()
    def animate(self):
        now=time.perf_counter();dt=min(.06,now-self.lastTick);self.lastTick=now
        self.t=now if self.motion.value else 0
        rate=1-math.exp(-dt*20) if self.motion.value else 1
        settled=True
        for attr,goal in zip(("width0","height0","top0"),self.dims):
            current=getattr(self,attr);diff=goal-current
            if abs(diff)>.6 and rate<1:settled=False
            setattr(self,attr,current+diff*rate if abs(diff)>.6 else goal)
        if not settled or self.width()!=self.dims[0]+20 or self.height()!=self.dims[1]+14:
            self.geometryNow()
        if self.state=="key" and self.width0>350 and not self.keyEntry.isVisible():
            self.keyEntry.show()
            self.keyEntry.setFocus()
        elif self.state in SPLIT and self.state!="key" and self.width0>350 and not self.entry.isVisible():
            self.entry.show()
            self.entry.reflow.start(0)
            if self.state in ("edit","help"):self.entry.setFocus()
        live=self.motion.value and (self.state in ("busy","edit","help","confirm","feedback","update","prefill","preview","key") or
            now-self.phase<.6)
        if settled and not live:self.timer.stop()
        elif settled and self.state in SPLIT-{"busy","prefill","ok","error"} and self.motion.value:
            phase=(now-self.phase)%IDLE_PERIOD
            self.timer.setInterval(16 if phase<4.36 else max(16,round(1000*(IDLE_PERIOD-phase))))
        self.update()
    def toggle(self):
        if self.state=="key":return self.collapse(True)
        if self.state=="setup":return self.configureKey()
        if self.state=="feedback":
            self.activateWindow();self.entry.setFocus()
        elif self.task:self.revise()
        elif self.state in ("edit","help","confirm"):self.collapse(True)
        else:self.open()
    def ask(self):
        if not self.task:
            self.open()
            self.entry.setText("问屏 ")
    def open(self,keep_answer=False):
        if self.task:return self.revise()
        self.auto_open=False
        if not keep_answer:self.dismissAnswer()
        self.remember();self.opened=time.perf_counter()
        self.pending=None;self.setState("edit")
        self.show();self.raise_();self.activateWindow();U.SetForegroundWindow(self.hwnd)
        self.entry.setFocus()
    def fresh(self):
        self.cancel()
        self.entry.clear()
        self.last=""
        self.entry.history.clear()
        self.entry.draft=""
        self.context=Context()
        self.session.reset()
        if self.dashboard and self.dashboard.isVisible():self.dashboard.refresh()
        self.collapse(True)
        self.setState("ok","已开始新对话 #"+self.session.tag+" · 不再引用之前的问答")
        self.autohide.start(2000)
    def showJournal(self):
        self.cancel()
        self.collapse()
        try:text=self.session.preview()
        except OSError:text="暂时无法读取本地记忆。"
        self.journal.setPlainText(text)
        self.journal.showNormal();self.journal.raise_();self.journal.activateWindow()
        bar=self.journal.verticalScrollBar()
        bar.setValue(bar.maximum())
    def showHistory(self):
        self.cancel()
        self.collapse()
        self.activity.showNormal();self.activity.raise_();self.activity.activateWindow()
    def help(self):
        if not self.task:
            self.open();self.setState("help")
    def collapse(self,restore=False):
        if self.task:return
        self.pending=None
        self.context=Context()
        if self.needs_key:self.setState("setup","请输入 API 密钥   ·   点击配置 DeepSeek")
        else:self.setState("idle")
        if restore and front()==self.hwnd and gui.IsWindow(self.target) and pid(self.target)==self.targetPid:
            U.SetForegroundWindow(self.target)
    def enterEvent(self,e):
        if self.state=="idle" and self.prefs["hover"]:self.setState("hint",HOTKEY if self.registered else "点击键入指令")
    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            if self.answer.owner:
                self.cancel();return
            self.menu.popup(e.globalPosition().toPoint());return
        if self.state=="setup":return self.configureKey()
        if self.state=="preview":return self.open(keep_answer=True)
        if self.state=="key":
            if e.position().x()>self.width()-64:self.saveKey()
            else:self.keyEntry.setFocus()
            return
        if self.state in ("feedback","update"):
            if e.position().x()<106:self.cancel()
            elif e.position().x()>self.width()-64:self.submit()
            else:self.entry.setFocus()
            return
        if self.task:
            if e.position().x()<106:self.cancel()
            else:self.revise()
            return
        if self.state=="confirm":
            if e.position().x()>self.width()-64:self.submit()
            else:self.revise()
        elif self.state in ("edit","help"):
            if e.position().x()>self.width()-62 and e.position().y()<57:
                self.submit()
            elif e.position().x()<106:
                self.setState("help" if self.state=="edit" else "edit")
            else:self.entry.setFocus()
        elif self.state=="error":self.revise()
        else:self.open()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key.Key_Escape:
            if self.task:self.cancel()
            else:self.collapse(True)
        elif self.state=="confirm" and e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and not e.isAutoRepeat():
            self.submit()
        else:super().keyPressEvent(e)
    def prepareWorker(self,task,kind,goal):
        ready=threading.Event()
        self.preparing.emit(task,kind,goal,ready)
        while not ready.wait(.06):task.check(False)
        task.check()

    def prepareTask(self,task,kind,goal,ready):
        if task is not self.task or task.abort.is_set():return
        task.static_overlay=kind=="text"
        task.view=task.h if kind in ("screen","text","translate") else 0
        task.caption={"point":"正在定位","direct":"正在操作","translate":"正在翻译",
                      "launch":"正在打开"}.get(kind,"正在执行")
        task.buffer=""
        task.next_refs=None
        if kind=="translate":
            from guide import mouse_events
            task.scroll_time=0.
            task.translated=lambda seq,parts,scene:self.translation.emit(task,seq,parts,scene)
            mouse_events(self.hwnd)
        if kind=="screen":
            self.answer.retract(True)
            self.setState("busy","正在读屏")
            if task.h and front()==self.hwnd:U.SetForegroundWindow(task.h)
            QTimer.singleShot(85,ready.set)
        else:
            self.setState("busy",task.caption)
            ready.set()

    def askWorker(self,task,question,target,scene):
        ready=threading.Event()
        task.reply_ready=ready
        task.feedback_text=""
        self.inquiry.emit(task,question,target,scene)
        while not ready.wait(.08):task.check(False)
        task.check()
        return task.feedback_text

    def fromScene(self,task,scene):
        import numpy as np
        from screen import Surface
        screen=QApplication.primaryScreen()
        g=screen.availableGeometry()
        scale=screen.devicePixelRatio()
        geo=(screen.size().width(),screen.size().height(),g.x(),g.y(),g.width(),g.height())
        if scene is None:
            if not task.h or not gui.IsWindow(task.h):return None
            scene=(np.full((2,2,3),125,np.uint8),gui.GetWindowRect(task.h))
        import cv2
        frame,(l,t,r,b)=scene
        sw,sh=geo[:2]
        canvas=np.full((sh,sw,3),128,np.uint8)
        x0,y0,x1,y1=[round(v/scale) for v in (l,t,r,b)]
        x2,y2=max(0,x0),max(0,y0)
        if x2<min(sw,x1) and y2<min(sh,y1):
            scaled=cv2.resize(frame[:,:,:3],(x1-x0,y1-y0),interpolation=cv2.INTER_AREA)
            dest=canvas[y2:min(sh,y1),x2:min(sw,x1)]
            dest[:]=scaled[y2-y0:y2-y0+dest.shape[0],x2-x0:x2-x0+dest.shape[1],::-1]
        surface=Surface(canvas,geo)
        surface.work=(x0,y0,x1-x0,y1-y0)
        return surface

    def paintTranslation(self,task,seq,parts,scene):
        if self.task is not task or seq!=task.scroll_time or front()!=task.h:return
        from guide import Anchor
        self.answer.retract(True)
        task.surface=self.fromScene(task,scene)
        task.surface.inline=True
        task.no_lines=True
        task.static_overlay=True
        x,y,w,h=task.surface.work
        for (l,t,r,b),text in parts:
            mark=Anchor()
            mark.light=True
            mark.box=(x+round(l*w/1000),y+round(t*h/1000),round((r-l)*w/1000),round((b-t)*h/1000))
            self.answer.append(task,text,(mark,))
        if not parts:self.answer.append(task,"这一区域没有可辨认的正文。滚动后我会再看。")
        self.answer.end()

    def presentQuestion(self,task,question,target,scene):
        if task is not self.task or task.abort.is_set():return
        if front()!=task.h:
            self.cancel()
            return
        if scene=="continue":
            self.answer.end()
            self.answer.tracker.stop()
            self.entry.clear()
            self.setState("feedback",question)
            self.show();self.raise_();self.activateWindow()
            U.SetForegroundWindow(self.hwnd)
            self.entry.setFocus()
            return
        from guide import Anchor
        from screen import Surface
        import numpy as np
        screen=QApplication.primaryScreen()
        g=screen.availableGeometry()
        scale=screen.devicePixelRatio()
        geo=(screen.size().width(),screen.size().height(),g.x(),g.y(),g.width(),g.height())
        card_task=Task(task.h)
        card_task.view=task.h
        # Reuse only the authorized window pixels for contrast and placement.
        refs=()
        if target:
            x,y,light=target
            x,y=round(x/scale),round(y/scale)
            if not g.contains(x,y):
                self.cancel()
                return
            mark=Anchor()
            mark.box=(x-11,y-10,22,20)
            mark.light=light
            refs=(mark,)
        card_task.force_lines=True
        card_task.static_overlay=True
        card_task.surface=self.fromScene(task,scene)
        self.answer.append(card_task,question,refs)
        self.answer.tracker.stop()
        self.answer.end()
        self.entry.clear()
        self.setState("feedback","输入「是」确认点击，或补充说明   ·   Esc 停止" if refs else "补充说明后按 Enter 继续   ·   Esc 停止")
        self.show();self.raise_();self.activateWindow()
        U.SetForegroundWindow(self.hwnd)
        self.entry.setFocus()

    def resumeTask(self):
        task=self.task
        if not task or self.entry.composing:return
        text=self.entry.text().strip()
        if not text:return
        if text in ("取消","停止","结束"):
            self.cancel()
            return
        if front()!=self.hwnd or not gui.IsWindow(task.h) or pid(task.h)!=task.owner:
            self.cancel()
            return
        self.entry.remember(text)
        self.entry.clear()
        self.answer.retract(True)
        self.setState("busy","正在复核窗口")
        U.SetForegroundWindow(task.h)
        task.feedback_text=text
        task.reply_ready.set()

    def submit(self):
        self.auto_open=False
        self.hover_armed=False
        if self.state=="key":return self.saveKey()
        if self.entry.composing:return
        if storage.SECRET.search(self.entry.text()):
            self.entry.clear()
            if not self.task:self.configureKey()
            else:self.setState(self.state,"请在工作台设置密钥，未提交")
            return
        if self.task and session_control(self.entry.text().strip())[0] in ("new","sessions","resume","usage"):
            self.entry.clear()
            self.setState(self.state,"请先完成任务或按 Esc 停止，再切换会话")
            return
        if self.state=="prefill" and self.task:
            if not self.entry.composing and self.entry.text().strip():
                self.task.next_text=self.entry.text()
                self.setState("prefill","本轮结束后继续 · 仍可修改")
            return
        if self.state=="update" and self.task:
            if self.entry.composing:return
            task=self.task
            note=self.entry.text().strip()
            if note:self.entry.remember(note)
            self.entry.clear()
            if not gui.IsWindow(task.h) or pid(task.h)!=task.owner:
                self.cancel();return
            self.setState("busy","正在理解补充指令" if note else "继续执行")
            U.SetForegroundWindow(task.h)
            task.updates.put(note)
            task.editing.clear()
            return
        if self.state=="feedback":
            self.resumeTask();return
        if self.task or self.entry.composing:return
        if self.state=="confirm" and self.pending!=self.entry.text().strip():
            self.revise();return
        text=self.entry.text().strip()
        if len(text)>1200:
            self.setState("edit","单条指令最多 1200 字，请缩短后重试")
            return
        control,tag=session_control(text)
        if control=="usage":
            self.setState("edit","/new 新建  ·  /resume 选择  ·  /resume #四位编号")
            return
        if control=="settings":
            self.entry.clear();self.showDashboard();return
        if control=="sessions":
            self.entry.clear();self.showDashboard(1);return
        if tag or (storage.TAG.fullmatch(text.upper()) and storage.conversation_path(text.upper()).exists()):
            self.entry.clear();self.resumeSession(tag or text.upper());return
        if control=="journal":
            self.entry.clear();self.showJournal();return
        if control=="new":
            self.fresh();return
        if control=="events":
            self.entry.clear();self.showHistory();return
        if control=="help":
            self.entry.clear()
            self.setState("edit" if self.state=="help" else "help");return
        if self.state not in ("edit","help","confirm"):return
        if self.answer.owner:self.dismissAnswer()
        kind,target,goal=route(text)
        cloud=kind!="direct"
        if cloud and self.needs_key:
            self.configureKey();return
        if cloud and not self.pending:
            self.context=self.session.context(goal,app(self.target))
            if not self.authorized:
                self.consentTarget=(self.target,self.targetPid)
                self.pending=text
                self.scopeRows=[
                    "本次运行授权 DeepSeek · 普通指令与会话文字用于选工具",
                    "问屏发送主屏和至多一张相关旧图，操作发送目标窗口图",
                    "连续翻译滚动后更新网页图，跨应用另确认。输入「本地」可离线",
                    {"screen":"本次只读问屏","point":"本次只指向，不点击",
                     "plan":"本次先发文字判断，按需读屏或操作"}[kind]]
                self.setState("confirm","\n".join(self.scopeRows))
                self.setFocus()
                return
        if self.pending:
            if self.state!="confirm" or (self.target,self.targetPid)!=self.consentTarget:
                self.collapse()
                return
            self.authorized=True
        approved=cloud and self.authorized
        self.entry.remember(text)
        self.pending=None;self.last=text;self.entry.clear()
        h=self.target if gui.IsWindow(self.target) and pid(self.target)==self.targetPid else 0
        task=Task(h);task.status=lambda msg:self.status.emit(task,msg)
        self.task=task
        task.kind=kind
        task.origin=self.hwnd
        task.prepare=lambda mode,goal:self.prepareWorker(task,mode,goal)
        task.inquire=lambda question,target,scene:self.askWorker(task,question,target,scene)
        task.caption="正在执行"
        if cloud:
            screen=QApplication.primaryScreen()
            g=screen.availableGeometry()
            task.screen_size=(screen.size().width(),screen.size().height(),g.x(),g.y(),g.width(),g.height())
            task.partial=lambda piece:self.partial.emit(task,piece)
            task.section=task.partial
        task.context=self.context if approved else Context()
        task.dialogue=[]
        task.isolated=goal.startswith("单问")
        self.context=Context()
        task.question=text
        task.source=app(h) if kind=="screen" else ""
        task.buffer=""
        task.view=0
        task.step=0
        self.setState("busy","正在处理")
        U.RegisterHotKey(self.hwnd,HOT+1,0x4000,27)
        # Keep foreground permission until the worker selects its target.
        def work():
            started=time.perf_counter()
            try:
                output=perform(task,text,approved);ok=True
            except gateway.NeedVision:
                output="本地定位未命中。去掉「本地」后可用视觉定位。";ok=False
            except Halt as ex:output=str(ex);ok=False
            except Exception as ex:
                output="操作中断 · "+type(ex).__name__;ok=False
            with contextlib.suppress(RuntimeError):
                self.done.emit(task,output,ok,time.perf_counter()-started)
        release_focus=kind=="screen" or (kind=="plan" and not task.h)
        def launch():
            if self.task is not task:return
            if release_focus:
                active=front()
                task.view=h if active==self.hwnd else active
                task.h=task.view
                task.owner=pid(task.h) if task.h else 0
            threading.Thread(target=work,daemon=True).start()
        if release_focus:
            self.answer.retract(True)
            if h and front()==self.hwnd:U.SetForegroundWindow(h)
            QTimer.singleShot(85,launch)
        else:launch()
    def writeAnswer(self,task,piece):
        if self.task is not task:return
        if isinstance(piece,tuple):
            if task.buffer:
                self.answer.append(task,task.buffer,())
                task.buffer=""
                self.progress(task,"正在回答")
            task.next_refs=piece
            return
        refs=getattr(task,"next_refs",None)
        if self.answer.owner is not task:
            task.buffer+=piece
            if not refs and not task.buffer.strip():return
            self.progress(task,"正在回答")
            piece,task.buffer=task.buffer,""
        task.next_refs=None
        self.answer.append(task,piece,refs)
    def dismissAnswer(self):
        if self.state=="tip":self.collapse()
        if not self.answer.closing:self.answer.retract()
        if not self.task:U.UnregisterHotKey(self.hwnd,HOT+1)
    def progress(self,task,label):
        if self.task is task and self.state not in ("update","feedback","prefill"):
            self.setState("busy",label)
            if not self.isVisible():self.show()
    def cancel(self):
        if self.task:
            if self.state in ("feedback","update","prefill"):self.entry.clear()
            self.task.abort.set()
            self.finish(self.task,"已停止",False,0)
        else:self.dismissAnswer()
    def onRendered(self,task):
        # Render completion may arrive after Esc, a new request or a window change.
        if (self.task is not task or self.answer.owner is not task or task.abort.is_set()
                or not getattr(task,"rendering",False) or not self.answer.done):return
        task.rendering=False
        self.task=None
        if self.state=="prefill" and (self.entry.text() or self.entry.composing or self.auto_open):
            self.open(keep_answer=True)
            if (self.entry.text() and self.entry.text()==getattr(task,"next_text",None)
                    and route(self.entry.text())[0] in ("screen","point","plan")):
                self.submit()
            elif not self.entry.text():self.auto_open=True
            return
        rich=any(c.links or c.equations for c in self.answer.cards)
        self.setState("ok","Ctrl 拖选复制或点按公式、链接" if rich else "Esc 收回回答")
        self.autohide.start(2350 if rich else 1700)

    def finish(self,task,msg,ok,elapsed):
        if self.task is not task:return
        if task.kind=="translate":
            from guide import mouse_events
            mouse_events(None)
            self.answer.retract()
        if not getattr(task,"reply_text",""):task.reply_text=msg
        self.record(task,ok)
        if task.kind not in ("screen","text","launch") and front()==self.hwnd and task.h and gui.IsWindow(task.h) and pid(task.h)==task.owner:
            U.SetForegroundWindow(task.h)
        if not self.isVisible():self.show()
        if not ok and msg in ("问屏请求失败 · 401","DeepSeek 请求失败 · 401","未找到 DeepSeek 配置"):
            self.task=None
            self.dismissAnswer()
            self.needs_key=True
            self.setState("setup","密钥不可用   ·   点击重新输入 API 密钥")
            return
        if ok and task.kind in ("agent","screen","text","result"):
            if task.kind in ("agent","result"):
                task.view=task.h
                task.static_overlay=True
                task.surface=self.fromScene(task,getattr(task,"last_scene",None))
                task.last_scene=None
            if self.answer.owner is not task:
                content=task.buffer.strip() if task.kind in ("screen","text") else msg
                self.answer.append(task,content or "没有可显示的内容，请补充要查看的部分。")
            task.rendering=True
            if self.state!="prefill":
                self.setState("busy","正在显示回答   ·   Esc 收回")
                self.entry.setPlaceholderText("可以先写下一问…")
            self.answer.end()
            return
        self.task=None
        self.dismissAnswer()
        if ok:
            msg+="   ·   "+(str(round(1000*elapsed))+" ms" if elapsed<1 else "%.1f s"%elapsed)
        if not ok and not task.abort.is_set():
            fault=any(k in msg for k in ("请求失败","网络","响应格式","配置","服务返回","操作中断"))
            task.view=front()
            task.static_overlay=True
            task.surface=self.fromScene(task,None)
            self.answer.append(task,msg)
            self.answer.end()
            U.RegisterHotKey(self.hwnd,HOT+1,0x4000,27)
            self.setState("error" if fault else "hint","连接异常" if fault else "操作已暂停")
        else:self.setState("ok" if ok else "hint",msg)
        self.autohide.start(2100)
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w=self.width0;h=self.height0;cy=h/2
        p.translate(10,0)
        box=QRectF(.7,.7,w-1.4,h-1.4)
        r=min(h*.5,27)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(8,0,-1):
            p.setBrush(QColor(15,38,37,2+i//2))
            p.drawRoundedRect(box.adjusted(-i*.95,-i*.25,i*.95,4+i),r+i,r+i)
        p.setBrush(gradient(0,0,w,h,"#ffffff","#f7faf9"))
        p.setPen(QPen(QColor("#d7dfde"),1))
        p.drawRoundedRect(box,r,r)
        if h<27:
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(gradient(w/2-23,0,46,0,"#132123","#10b597"))
            p.drawRoundedRect(QRectF(w/2-23,cy-1,46,3.2),2,2);p.end();return
        def label(s,x,y,width,size=14,col="#172123",bold=True):
            if width<35:return
            p.setFont(font(size,bold));p.setPen(QColor(col))
            s=p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,int(width))
            if self.state=="busy" and self.motion.value and s:
                length=p.fontMetrics().horizontalAdvance(s)
                band=max(23,min(55,length*.4))
                center=x-band+((self.t%1.85)/1.48)*(length+2*band)
                shine=QLinearGradient(center-band,0,center+band,0)
                for t,c in ((0,col),(.5,"#12bba4"),(1,col)):
                    shine.setColorAt(t,QColor(c))
                p.setPen(QPen(QBrush(shine),1))
            p.drawText(QRectF(x,y-14,width,28),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,s)
        if self.state in SPLIT and w>220:
            age=time.perf_counter()-self.phase if self.motion.value else 1.
            p.setOpacity(min(1.,(w-220)/160))
            p.setPen(QPen(QColor("#dae2e1"),1))
            p.drawLine(QPointF(95,15),QPointF(95,63))
            emblem(p,self.state,age,self.t)
            p.setFont(font(12,True));p.setPen(QColor("#263638"))
            p.drawText(QRectF(6,45,84,21),Qt.AlignmentFlag.AlignCenter,self.stage())
            sub=self.label
            footer=55+self.extra
            color="#556565"
            if self.state in ("edit","help") and not sub:sub="Shift ↵ 换行   ·   Ctrl ↑↓ 历史   ·   Esc 收起"
            if self.state not in ("confirm","feedback","update"):
                p.setFont(font(11,True));p.setPen(QColor("#54716f"))
                p.drawText(QRectF(w-142,footer-12,121,24),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,
                           f"#{self.session.tag}   ·   {len(self.session.turns)} 轮")
            if self.state=="confirm":color="#08705f"
            if self.state=="error":color="#a33c27"
            if self.state=="confirm":
                for n,row in enumerate(self.scopeRows):
                    label(row,114,footer+21*n,w-130,13,color,n==0)
            else:
                label(sub,114,footer,w-(130 if self.state in ("feedback","update") else 260),13,color,False)
            if self.state in ("key","edit","help","confirm","feedback","update"):
                cx=w-32
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(gradient(cx-16,12,32,32,"#28433f","#10181a"))
                p.drawEllipse(QPointF(cx,29),16,16)
                p.setPen(QPen(QColor("white"),2.3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                for x1,y1,x2,y2 in [(0,6,0,-6),(-5,-1,0,-6),(5,-1,0,-6)]:
                    p.drawLine(QPointF(cx+x1,29+y1),QPointF(cx+x2,29+y2))
            if self.state=="help" and h>90:
                for j,s in enumerate(examples()):
                    label(s,32,90+self.extra+j*26,w-62,13,"#455f5c",False)
        elif self.state not in SPLIT:
            mark(p,29,cy,20)
            label(self.label,54,cy,w-66,14)
        p.end()

if __name__=="__main__":
    physical()
    C.windll.kernel32.CreateMutexW.restype=W.HANDLE
    handoff="--after-update" in sys.argv
    deadline=time.monotonic()+(12 if handoff else 0)
    while True:
        mutex=C.windll.kernel32.CreateMutexW(None,False,"Local\\MiniSkydivePersonal02")
        if C.windll.kernel32.GetLastError()!=183:break
        C.windll.kernel32.CloseHandle(W.HANDLE(mutex))
        if time.monotonic()>=deadline:
            h=gui.FindWindow(None,TITLE)
            if h:gui.PostMessage(h,0x8001,0,0)
            sys.exit(0)
        time.sleep(.12)
    C.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Keyline.Desktop")
    q=QApplication(sys.argv)
    q.setQuitOnLastWindowClosed(False)
    q.setApplicationName("Keyline")
    q.setWindowIcon(icon())
    island=Island()
    if handoff:QTimer.singleShot(100,island.showDashboard)
    sys.exit(q.exec())

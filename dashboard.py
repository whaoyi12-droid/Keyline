"""Modeless settings and per-session history. User text is always plain text."""
from PySide6.QtCore import Qt, QUrl, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QLineEdit,
    QStackedWidget, QPlainTextEdit, QListWidget, QFrame, QButtonGroup,
)
import threading
import storage
import updates
from brand import pixmap
from session import Session

REPOSITORY = updates.REPOSITORY


class SecretField(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setDragEnabled(False)
        self.setMaxLength(512)
        self.setPlaceholderText("请输入 API 密钥")
        self.setAccessibleName("DeepSeek API 密钥")
        self.setInputMethodHints(Qt.InputMethodHint.ImhHiddenText | Qt.InputMethodHint.ImhNoPredictiveText)

    def hideEvent(self, event):
        self.clear()
        super().hideEvent(event)


class Switch(QPushButton):
    def __init__(self, name, enabled):
        super().__init__()
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setChecked(enabled)
        self.setFixedSize(44, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#0f8976"),1) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.setBrush(QColor("#087968" if self.isChecked() else "#929f9e"))
        p.drawRoundedRect(QRectF(2,4,40,22),11,11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(31 if self.isChecked() else 13,15),8,8)
        p.end()


def navigation_icon(index, dark=False):
    pix = QPixmap(40,40)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#84dbca" if dark else "#46645e"),3.2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    if not index:
        for y,x in [(11,14),(28,26)]:
            p.drawLine(4,y,x-5,y)
            p.drawEllipse(QPointF(x,y),5,5)
            p.drawLine(x+5,y,36,y)
    else:
        p.drawRoundedRect(QRectF(6,4,28,32),5,5)
        p.drawLine(13,14,27,14)
        p.drawLine(13,22,23,22)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def label(text, style="body"):
    item = QLabel()
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setText(text)
    item.setObjectName(style)
    return item


def column(parent, margin=0, gap=10):
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(margin,margin,margin,margin)
    layout.setSpacing(gap)
    return layout


def row(gap=10):
    layout = QHBoxLayout()
    layout.setContentsMargins(0,0,0,0)
    layout.setSpacing(gap)
    return layout


STYLE = """
QWidget {color:#172323;font:14px 'Microsoft YaHei UI';}
QWidget#dashboard {background:#f7f9f8;}
QFrame#rail {background:#eef2f1;border-right:1px solid #e0e7e5;}
QFrame#card {background:white;border:1px solid #dfe6e4;border-radius:16px;}
QLabel#title {font-size:25px;font-weight:700;}
QLabel#brand {font-family:'Segoe UI Variable Display','Segoe UI';font-size:25px;font-weight:700;letter-spacing:-0.9px;}
QLabel#lead {font-size:15px;font-weight:600;}
QLabel#muted {font-size:13px;color:#566662;}
QLabel#tag {font-size:12px;font-weight:600;color:#0a675a;background:#e0f5ee;padding:5px 10px;border-radius:10px;}
QLabel#warning {font-size:13px;color:#af452a;}
QPushButton {border:0;border-radius:9px;text-align:left;padding:11px 15px;color:#384d49;background:transparent;}
QPushButton:hover {background:#e4ebe9;}
QPushButton:checked {background:white;color:#096958;font-weight:600;}
QPushButton:focus {border:1px solid #70aa9f;}
QPushButton#primary {text-align:center;background:#087968;color:white;font-weight:600;}
QPushButton#primary:hover {background:#05604e;}
QPushButton:disabled,QPushButton#primary:disabled {background:#e5eaf4;color:#79859b;}
QLineEdit,QPlainTextEdit,QListWidget {background:white;border:1px solid #d6e0de;border-radius:10px;padding:8px;selection-background-color:#c5ede1;selection-color:#16275c;}
QLineEdit:focus {border:1px solid #128875;}
QListWidget::item {padding:10px 5px;border-radius:6px;}
QListWidget::item:selected {background:#def2eb;color:#075e51;}
QPlainTextEdit {padding:15px;}
"""


DARK = """
QWidget {color:#eef4f3;}
QWidget#dashboard {background:#181b1d;}
QFrame#rail {background:#121517;border-color:#2b2e35;}
QFrame#card {background:#212528;border-color:#303638;}
QLabel#muted {color:#abb7b6;}
QLabel#tag {color:#8be3cd;background:#193e36;}
QPushButton {color:#c3cecb;}
QPushButton:hover {background:#292d35;}
QPushButton:checked {background:#213c37;color:#9cead7;}
QPushButton#primary {color:#102420;background:#74dfc6;}
QPushButton#primary:hover {background:#9defd9;}
QPushButton:disabled,QPushButton#primary:disabled {background:#2c3039;color:#a0abc0;}
QLineEdit,QPlainTextEdit,QListWidget {background:#181c1d;color:#ecf1fd;border-color:#3a4242;
    selection-background-color:#216755;selection-color:white;}
QLineEdit:focus {border-color:#61d9bc;}
QListWidget::item:selected {background:#224b42;color:#d4f9ef;}
"""


class Dashboard(QWidget):
    resume = Signal(str)
    newRequested = Signal()
    keySaved = Signal()
    changed = Signal()
    exitRequested = Signal()
    updateReady = Signal(object)
    updateProgress = Signal(int)
    launchRequested = Signal(object)

    def __init__(self, session, prefs, icon):
        super().__init__()
        self.session, self.prefs = session, prefs
        self.setObjectName("dashboard")
        self.setWindowIcon(icon)
        self.setWindowTitle("Keyline · 工作台")
        self.resize(910, 590)
        self.setMinimumSize(790, 535)
        base = row(0)
        self.setLayout(base)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(198)
        base.addWidget(rail)
        side = column(rail, 18, 6)
        brand = row(8)
        self.logo = QLabel()
        self.logo.setFixedSize(32,34)
        brand.addWidget(self.logo)
        brand.addWidget(label("Keyline", "brand"),1)
        side.addSpacing(10)
        side.addLayout(brand)
        side.addSpacing(36)
        self.nav = QButtonGroup(self)
        self.pages = QStackedWidget()
        base.addWidget(self.pages,1)
        for i, title in enumerate(("设置","会话日志")):
            button = QPushButton(navigation_icon(i), "   "+title)
            button.setCheckable(True)
            side.addWidget(button)
            self.nav.addButton(button,i)
            page = QWidget()
            layout = column(page, 32, 15)
            layout.addWidget(label(title,"title"))
            self.pages.addWidget(page)
            (self.settings if i==0 else self.logs)(layout)
        self.nav.idClicked.connect(self.show_page)
        side.addStretch()
        self.current = label("", "muted")
        side.addWidget(self.current,0,Qt.AlignmentFlag.AlignHCenter)
        github = QPushButton(" GitHub                 ↗")
        github.setToolTip(REPOSITORY)
        github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPOSITORY)))
        self.release = self.installed = None
        self.updateButton = QPushButton("检查更新")
        self.updateButton.clicked.connect(self.update_clicked)
        self.updateButton.setToolTip("仅在点击后匿名查询 GitHub Releases")
        self.folderButton = QPushButton("打开安装目录")
        self.folderButton.setToolTip("在资源管理器中打开当前版本所在文件夹")
        self.folderButton.clicked.connect(self.open_install_directory)
        self.updateStatus = label("Keyline  v"+updates.VERSION,"muted")
        self.updateStatus.setWordWrap(True)
        side.addSpacing(12)
        side.addWidget(self.updateStatus,0,Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self.updateButton)
        side.addWidget(self.folderButton)
        side.addWidget(github)
        self.updateReady.connect(self.update_result)
        self.updateProgress.connect(self.update_progress)
        hints=QApplication.styleHints()
        hints.colorSchemeChanged.connect(self.apply_theme)
        self.apply_theme(hints.colorScheme())
        for button in self.findChildren(QPushButton):
            button.setCursor(Qt.CursorShape.PointingHandCursor)

    def open_install_directory(self):
        try:
            directory = updates.install_directory()
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
                return
        except (OSError, RuntimeError):
            pass
        self.updateStatus.setText("无法打开当前安装目录")

    def update_clicked(self):
        if self.installed:
            self.launchRequested.emit(self.installed)
            return
        release=self.release
        if release:
            from PySide6.QtWidgets import QMessageBox
            answer=QMessageBox.question(self,"下载新版 Keyline",
                f"从 GitHub 下载 {release.tag}（{release.size/1048576:.1f} MB）？\n"
                "校验后解压到本机独立目录。旧版本、源码、密钥和会话都会保留。"
                "\n校验通过后将自动重启。若有任务或未完成的输入，会等待你手动切换。")
            if answer!=QMessageBox.StandardButton.Yes:return
        self.updateButton.setEnabled(False)
        self.updateButton.setText("正在下载…" if release else "正在检查…")
        def worker():
            try:
                result=updates.install(release,self.updateProgress.emit) if release else updates.check()
            except updates.UpdateError as exc:result=str(exc)
            except Exception:result="更新失败，请重试" if release else "连接失败，请重试"
            try:self.updateReady.emit(result)
            except RuntimeError:pass  # The application was closed.
        threading.Thread(target=worker,daemon=True).start()

    def update_progress(self,value):
        self.updateButton.setText("正在解压…" if value==100 else f"正在下载  {value}%")

    def update_result(self,result):
        self.updateButton.setEnabled(True)
        self.release=None
        caption="检查更新"
        if isinstance(result,updates.Release):
            self.release=result
            caption="下载 "+result.tag
            message="发现新版本"
        elif isinstance(result,str):
            message=result
            caption="重新检查"
        elif result is None:
            message="已是最新  v"+updates.VERSION
        else:
            self.installed=result
            message="校验通过，正在启动…"
            self.updateButton.setToolTip(str(result))
            caption="启动新版"
        self.updateStatus.setText(message)
        self.updateButton.setText(caption)
        if self.installed:
            self.launchRequested.emit(self.installed)

    def apply_theme(self,scheme):
        dark=scheme==Qt.ColorScheme.Dark
        graphic=pixmap(96,tile=False,dark=dark)
        graphic.setDevicePixelRatio(3)
        self.logo.setPixmap(graphic)
        self.setStyleSheet(STYLE+(DARK if dark else ""))
        for i in range(2):
            self.nav.button(i).setIcon(navigation_icon(i,dark))

    def card(self, outer):
        frame = QFrame()
        frame.setObjectName("card")
        outer.addWidget(frame)
        return column(frame,20,13)

    def settings(self, outer):
        outer.addWidget(label("管理云端连接和桌面交互。","muted"))
        panel = self.card(outer)
        line = row()
        line.addWidget(label("DeepSeek  ·  API 密钥","lead"))
        line.addStretch()
        self.source = label("", "tag")
        line.addWidget(self.source)
        panel.addLayout(line)
        line = row()
        self.keySummary = label("已有密钥，内容已隐藏。","muted")
        line.addWidget(self.keySummary,1)
        self.secret = SecretField()
        self.secret.returnPressed.connect(self.store_key)
        line.addWidget(self.secret,1)
        self.changeKey = QPushButton("更换密钥")
        self.changeKey.clicked.connect(self.toggle_key)
        line.addWidget(self.changeKey)
        self.saveKey = QPushButton("保存密钥")
        self.saveKey.setObjectName("primary")
        self.saveKey.clicked.connect(self.store_key)
        line.addWidget(self.saveKey)
        panel.addLayout(line)
        self.note = label("只在本机加密保存，留空保留原配置。","muted")
        panel.addWidget(self.note)
        self.keySource = None
        self.key_configured(storage.credential()[1])
        panel = self.card(outer)
        for key,title,caption in [
            ("hover","悬停展开灵动岛","移到屏幕上沿预览，点击后输入。"),
            ("motion","界面动效","按 Windows 动画设置播放，关闭后直接显示。"),
            ("exit_on_close","关闭工作台时退出应用","默认保留灵动岛，可从系统托盘彻底退出。")]:
            line = row()
            copy = QVBoxLayout()
            copy.setSpacing(3)
            copy.addWidget(label(title,"lead"))
            copy.addWidget(label(caption,"muted"))
            line.addLayout(copy,1)
            switch = Switch(title,self.prefs[key])
            switch.clicked.connect(lambda on,k=key,b=switch:self.change(k,b,on))
            line.addWidget(switch)
            panel.addLayout(line)
        outer.addStretch()

    def change(self,key,button,on):
        updated = dict(self.prefs, **{key:on})
        try:
            storage.write_private(storage.ROOT/"preferences.dpapi", updated)
        except OSError:
            button.setChecked(not on)
            self.note.setText("无法保存设置，请检查本机写入权限。")
            return
        self.prefs.update(updated)
        self.changed.emit()

    def key_configured(self,source,editing=False):
        self.keySource=source
        configured=source!="未配置"
        editing=editing or not configured
        self.secret.clear()
        self.secret.setPlaceholderText("输入新的 API 密钥" if configured else "请输入 API 密钥")
        self.source.setText("已配置 · "+source if configured else source)
        self.keySummary.setVisible(not editing)
        self.secret.setVisible(editing)
        self.saveKey.setVisible(editing)
        self.changeKey.setVisible(configured)
        self.changeKey.setText("取消" if editing else "更换密钥")
        self.note.setText("保存后使用新密钥，取消将保留当前配置。" if configured and editing
                          else "仅使用一个密钥。本机配置按 Windows 用户加密保存。")

    def toggle_key(self):
        editing=self.secret.isHidden()
        self.key_configured(self.keySource,editing)
        if editing:self.secret.setFocus()

    def store_key(self):
        try:
            storage.save_key(self.secret.text())
        except ValueError as ex:
            self.note.setText(str(ex))
            return
        except OSError:
            self.note.setText("密钥未保存，请检查 Windows 用户权限。")
            return
        finally:
            self.secret.clear()
        self.key_configured("本机加密存储")
        self.keySaved.emit()
        self.note.setText("已保存。下次云端请求时验证密钥。")

    def logs(self,outer):
        top=row()
        top.addWidget(label("/resume 选择历史会话   ·   /new 开始新会话","muted"),1)
        self.createSession=QPushButton("＋ 新会话")
        self.createSession.clicked.connect(lambda:self.newRequested.emit())
        top.addWidget(self.createSession)
        outer.addLayout(top)
        line = row(14)
        self.ids = QListWidget()
        self.ids.setFixedWidth(148)
        self.ids.currentRowChanged.connect(self.preview)
        self.ids.itemActivated.connect(lambda _:self.use.click())
        line.addWidget(self.ids)
        self.content = QPlainTextEdit()
        self.content.setReadOnly(True)
        self.content.setPlaceholderText("选择一条会话查看问答")
        line.addWidget(self.content,1)
        outer.addLayout(line,1)
        footer = row()
        self.info = label("", "muted")
        footer.addWidget(self.info,1)
        self.use = QPushButton("继续此会话")
        self.use.setObjectName("primary")
        self.use.clicked.connect(lambda:self.resume.emit(self.selected()))
        footer.addWidget(self.use)
        outer.addLayout(footer)

    def selected(self):
        item = self.ids.currentItem()
        return item.text()[1:5] if item else ""

    def preview(self,*_):
        tag = self.selected()
        self.use.setEnabled(False)
        if not tag:return
        try:
            turns = self.session.turns if tag==self.session.tag else self.session.load(tag)
        except (OSError,ValueError):
            self.content.setPlainText("当前用户无法读取这条会话。")
            self.info.clear()
            return
        self.content.setPlainText("\n\n".join(
            f"你  ·  {i}\n{t.question}\n\n助手\n{t.answer}\n" for i,t in enumerate(turns,1)
        ) or "本次还没有问答。\n\n在灵动岛输入问题，完成后可在这里查看记录。")
        self.info.setText(f"共 {len(turns)} 轮   ·   继续后，云端任务可引用这些文字")
        self.use.setEnabled(bool(turns))
        self.content.verticalScrollBar().setValue(self.content.verticalScrollBar().maximum())

    def show_page(self,index=0):
        if not self.secret.isHidden():self.key_configured(self.keySource)
        self.pages.setCurrentIndex(index)
        if index==0:self.content.clear()
        self.nav.button(index).setChecked(True)
        self.refresh()

    def refresh(self):
        self.current.setText(f"当前  #{self.session.tag}   ·   {len(self.session.turns)} 轮")
        if self.pages.currentIndex()==0:
            source=storage.credential()[1]
            if source!=self.keySource:self.key_configured(source)
            return
        tag = self.selected()
        try:
            tags = [self.session.tag]+[t for t in storage.conversation_ids() if t!=self.session.tag]
        except OSError:
            tags = [self.session.tag]
        self.ids.clear()
        from datetime import datetime
        for i,t in enumerate(tags):
            caption="当前"
            if i:
                try:
                    stamp=storage.conversation_path(t).stat().st_mtime
                    caption=datetime.fromtimestamp(stamp).strftime("%m-%d %H:%M")
                except OSError:caption="本机记录"
            self.ids.addItem("#"+t+"\n"+caption)
        self.ids.setCurrentRow(tags.index(tag) if tag in tags else 0)
        if self.session.write_error:self.info.setText("当前会话未能写入磁盘")

    def closeEvent(self,event):
        self.secret.clear()
        self.content.clear()
        event.accept()
        if self.prefs["exit_on_close"]:self.exitRequested.emit()

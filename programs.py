"""Resolve user-entered application names against local Windows launch entries."""
import os, re, threading, time, winreg
from pathlib import Path
import pythoncom
import win32com.client
from desktop import Halt, front, gui, app
import gateway

OPEN=re.compile(r"(?:(?:能不能|可以|能否|能|麻烦|请你|请|帮我|给我|帮忙|你|先)\s*)*(?:打开|启动|运行|拉起|切换到|切到|唤醒|调出)\s*(.{1,85}?)\s*[。！]?")
UNSAFE=re.compile(r"卸载|安装程序|移除|恢复出厂|uninstall|unins\d*\.exe|setup\.exe|remove software",re.I)
LOCK=threading.Lock()
CACHE=None
STAMP=0

def norm(value):
    return re.sub(r"[\s_\-·]+","",value.casefold()).removesuffix(".exe")

def query(text):
    m=OPEN.fullmatch(text)
    if not m:
        m=re.fullmatch(r"(?:请|请你|帮我|麻烦)?\s*把\s*(.{1,60}?)\s*(?:打开|调出来|唤醒|切到前台)(?:一下|吧)?[。！]?",text)
    if not m:return None
    name=re.sub(r"^(?:一下|下(?=\s)|应用(?:程序)?[ ：]+)\s*","",m[1]).strip(' “”「」')
    name=re.sub(r"(?:的?窗口|(?:这个)?(?:应用程序|应用|软件|客户端))?(?:吧|一下|好吗|可以吗|吗)?[？?]?$","",name).strip() or name
    if not name or UNSAFE.search(name) or re.search(r'[\\/:*?"<>|&%;，。！；、,]|然后|接着|再帮|并且|并[打查点搜输]|搜索|查找|输入|发送',name):
        return None
    return name

def collect():
    entries={}
    def add(name,kind,dest,exe=""):
        if not name or not dest or UNSAFE.search(name+" "+dest):return
        key=norm(name)
        if not key:return
        if key not in entries:entries[key]=(name,kind,dest,exe)
        elif entries[key][2]!=dest and entries[key][1]==kind:
            entries[key]=(name,"duplicate","",exe)
    pythoncom.CoInitialize()
    try:
        try:
            shell=win32com.client.Dispatch("Shell.Application")
            folder=shell.NameSpace("shell:AppsFolder")
            for item in folder.Items():
                path=item.Path
                exe=Path(path).name.lower() if os.path.isabs(path) and path.lower().endswith(".exe") else ""
                add(item.Name,"app",path,exe)
        except (pythoncom.com_error,AttributeError):pass
        try:
            ws=win32com.client.Dispatch("WScript.Shell")
            for root in ("Desktop","AllUsersDesktop","Programs","AllUsersPrograms"):
                directory=ws.SpecialFolders(root)
                if not directory:continue
                for path in Path(directory).glob("**/*.lnk" if root.endswith("Programs") else "*.lnk"):
                    if norm(path.stem) in entries:continue
                    try:
                        link=ws.CreateShortcut(str(path))
                        dest=Path(link.TargetPath)
                        if (dest.suffix.lower()==".exe" and not link.Arguments and
                            not str(dest).startswith("\\\\") and dest.is_file()):
                            add(path.stem,"exe",str(dest),dest.name.lower())
                    except (OSError,pythoncom.com_error):continue
        except (pythoncom.com_error,AttributeError):pass
    finally:pythoncom.CoUninitialize()
    for root in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",0,winreg.KEY_READ|view) as base:
                    for index in range(winreg.QueryInfoKey(base)[0]):
                        try:
                            key=winreg.EnumKey(base,index)
                            if not key.lower().endswith(".exe") or norm(key) in entries:continue
                            value=Path(os.path.expandvars(winreg.QueryValue(base,key).strip('"')))
                            if value.is_absolute() and value.suffix.lower()==".exe" and not str(value).startswith("\\\\") and value.is_file():
                                add(Path(key).stem,"exe",str(value),value.name.lower())
                        except (OSError,AttributeError):continue
            except OSError:continue
    return entries

def catalog():
    global CACHE,STAMP
    with LOCK:
        if CACHE is None or time.monotonic()-STAMP>300:
            CACHE=collect()
            STAMP=time.monotonic()
        return CACHE

def resolve(name):
    entries=catalog()
    key=norm(name)
    for short,long in {"codex":"chatgpt","solidworks":"solidworksdesign2026","wps":"wpsoffice","calc":"计算器","paint":"画图","notepad":"记事本","weixin":"微信","wechat":"微信"}.items():
        if key==short and key not in entries and long in entries:key=long
    if not key or UNSAFE.search(name):raise Halt("请使用完整的应用名，跳过安装和卸载入口")
    if key in entries:
        entry=entries[key]
        if entry[1]=="duplicate":raise Halt("存在同名应用，请手动选择")
        return entry
    if len(key)>=2:
        choices=[item[0] for k,item in entries.items() if key in k]
        if choices:raise Halt("请用完整名称 · "+"、".join(sorted(choices,key=len)[:3]))
    raise Halt("未找到应用 · 请核对开始菜单名称，操作窗口请加「任务」")

def find_window(name,exes=()):
    """Rank public main windows first. Never surface a hidden helper by its title alone."""
    key=norm(name)
    if not key or UNSAFE.search(name):return None
    aliases={"codex":("chatgpt","codex"),"chatgpt":("chatgpt","codex"),
             "微信":("weixin","wechat"),"浏览器":("chrome","msedge","firefox","slbrowser"),
             "ppt":("powerpnt",),"powerpoint":("powerpnt",),"记事本":("notepad",),
             "word":("winword",),"edge":("msedge",),"谷歌浏览器":("chrome",)}
    valid={norm(exe) for exe in exes}|set(aliases.get(key,()))|{key}
    ranked=[]
    def visit(h,_):
        try:
            if gui.GetWindow(h,4) or not gui.GetWindowTextLength(h):return True
            if gui.GetWindowLong(h,-20)&0x80:return True  # tool window
            visible=gui.IsWindowVisible(h)
            title=norm(gui.GetWindowText(h))
            process=norm(app(h))
            if not process or process in ("pythonw","python") or title.startswith("miniskydive"):return True
            if process not in valid and not (visible and title==key):return True
            if not visible:
                x,y,r,b=gui.GetWindowRect(h)
                if r-x<160 or b-y<100 or not gui.GetWindowLong(h,-16)&0x00c00000:return True
                if title not in valid and not title.endswith(key):return True
            rank=0 if visible and not gui.IsIconic(h) else 1 if visible else 2
            ranked.append((rank,0 if process in valid else 1,len(ranked),h))
        except (gui.error,OSError):pass
        return True
    gui.EnumWindows(visit,None)
    if ranked:
        rank,_,_,h=min(ranked)
        return h,("桌面窗口","最小化窗口","后台主窗口")[rank]

def restore_window(task,match):
    h,source=match
    task.check(False)
    if not gui.IsWindow(h):raise Halt("窗口已关闭，请重试")
    if not gui.IsWindowVisible(h):gui.ShowWindow(h,9)
    task.focus(h)
    if hasattr(task,"trace_id"):gateway.log(task,"切换窗口",path=source)

def launch(task,name):
    task.status("查找应用 · "+name)
    match=find_window(name)
    if match:
        restore_window(task,match)
        return "已切换到 "+name
    task.status("查找开始菜单 · "+name)
    label,kind,dest,exe=resolve(name)
    task.check(False)
    gateway.log(task,"建议",op="launch",detail=label,path="应用目录" if kind=="app" else "注册程序或快捷方式")
    match=find_window(label,(exe,) if exe else ())
    if match:
        restore_window(task,match)
        return "已切换到 "+label
    task.status("正在启动 · "+label)
    previous=front()
    task.check(False)
    try:
        # Use only a resolved entry. Never pass the user's text to a shell.
        os.startfile(dest if kind=="exe" or exe else "shell:AppsFolder\\"+dest)
    except OSError as exc:
        gateway.log(task,"启动失败",winerror=exc.winerror)
        raise Halt("Windows 未能打开该入口")
    deadline=time.monotonic()+2.5
    while time.monotonic()<deadline:
        task.check(False)
        h=front()
        if h and h!=previous and gui.IsWindowVisible(h):
            if (exe and app(h)==exe) or norm(label) in norm(gui.GetWindowText(h)):
                task.focus(h)
                return "已打开 "+label
        time.sleep(.045)
    return "已请求启动 · "+label

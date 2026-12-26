"""Windows desktop primitives. All coordinates here are physical pixels."""
import ctypes as C
from ctypes import wintypes as W
import json, os, queue, subprocess, threading, time, base64
from pathlib import Path
import win32gui as gui
import win32process
import psutil
from PIL import ImageGrab
import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
U = C.WinDLL("user32", use_last_error=True)
U.SetThreadDpiAwarenessContext.argtypes = [C.c_void_p]
U.SetThreadDpiAwarenessContext.restype = C.c_void_p
U.SetForegroundWindow.argtypes = [W.HWND]
U.GetDpiForWindow.argtypes = [W.HWND]
U.GetAsyncKeyState.restype = C.c_short

def physical():
    U.SetThreadDpiAwarenessContext(-4)

def pid(h):
    return win32process.GetWindowThreadProcessId(h)[1]

def app(h):
    try:
        return psutil.Process(pid(h)).name().lower()
    except Exception:
        return ""

def front():
    return gui.GetForegroundWindow()

def windows(exes):
    out = []
    def visit(h, _):
        if gui.IsWindowVisible(h) and not gui.GetWindow(h, 4) and gui.GetWindowTextLength(h) and app(h) in exes:
            out.append(h)
        return True
    gui.EnumWindows(visit, None)
    return out

class Halt(Exception):
    """A safe, user-readable reason to stop."""
    status="blocked"

class Uncertain(Halt):
    status="uncertain"

class Stale(Halt):
    status="stale"

class Takeover(Halt):
    status="user_took_over"

class InvalidTool(Halt):
    status="invalid_call"

class Task:
    def __init__(self, h, status=lambda s: None):
        self.h = h
        self.owner = pid(h) if h and gui.IsWindow(h) else 0
        self.abort = threading.Event()
        self.status = status
        self.t0 = time.monotonic()
        self.editing = threading.Event()
        self.updates = queue.Queue()
        self.step_interval = 2.0

    def check(self, focus=True):
        if self.abort.is_set():
            raise Halt("已停止")
        if focus and (self.editing.is_set() or not self.updates.empty()):raise Takeover("等待补充指令")
        if focus and (front()!=self.h or not gui.IsWindow(self.h) or pid(self.h)!=self.owner):
            raise Takeover("窗口已切换，已停下")

    def focus(self, h=None):
        self.check(False)
        if h is not None:
            self.h, self.owner = h, pid(h)
        if not self.h or not gui.IsWindow(self.h) or pid(self.h)!=self.owner:
            raise Halt("请先选中目标窗口")
        if gui.IsIconic(self.h):
            gui.ShowWindow(self.h, 9)
        if front()!=self.h:
            U.SetForegroundWindow(self.h)
            for _ in range(18):
                if front()==self.h:
                    break
                time.sleep(.01)
        self.check()

    def released(self):
        for _ in range(35):
            self.check()
            if not any(U.GetAsyncKeyState(k)&0x8000 for k in (1,2,13,16,17,18,91,92)):
                return
            time.sleep(.012)
        raise Halt("请松开鼠标或组合键后重试")

class Mouse(C.Structure):
    _fields_=[("x",W.LONG),("y",W.LONG),("data",W.DWORD),("flags",W.DWORD),("t",W.DWORD),("extra",C.c_size_t)]
class Key(C.Structure):
    _fields_=[("vk",W.WORD),("scan",W.WORD),("flags",W.DWORD),("t",W.DWORD),("extra",C.c_size_t)]
class Payload(C.Union):
    _fields_=[("mouse",Mouse),("key",Key)]
class Input(C.Structure):
    _fields_=[("kind",W.DWORD),("p",Payload)]

def send(events):
    buf=(Input*len(events))(*events)
    if U.SendInput(len(events),buf,C.sizeof(Input))!=len(events):
        raise Halt("Windows 未完整接收输入，请检查权限")

def keys(task,*vks):
    task.released()
    send([Input(1,Payload(key=Key(v,0,f,0,0))) for f,seq in [(0,vks),(2,reversed(vks))] for v in seq])

def area(x,y,r=14):
    return np.asarray(ImageGrab.grab((x-r,y-r,x+r,y+r),all_screens=True))

def window_pixels(hwnd,width,height):
    """Print just this window, without reading the surrounding desktop."""
    import win32ui
    dc=gui.GetWindowDC(hwnd)
    src=win32ui.CreateDCFromHandle(dc)
    dst=src.CreateCompatibleDC()
    bitmap=win32ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(src,width,height)
    original=dst.SelectObject(bitmap)
    try:
        if not U.PrintWindow(W.HWND(hwnd),W.HDC(dst.GetSafeHdc()),2):return None
        rgb=np.frombuffer(bitmap.GetBitmapBits(True),np.uint8).reshape(height,width,4)
        return rgb.copy()
    finally:
        dst.SelectObject(original)
        dst.DeleteDC()
        src.DeleteDC()
        gui.ReleaseDC(hwnd,dc)
        gui.DeleteObject(bitmap.GetHandle())

def hit(task,x,y,popup=None):
    task.check()
    h=gui.WindowFromPoint((x,y))
    if popup and (not gui.IsWindow(popup) or gui.GetWindow(popup,4)!=task.h or pid(popup)!=task.owner):
        raise Halt("搜索浮层已关闭")
    if not h or gui.GetAncestor(h,2)!=(popup or task.h):
        raise Halt("目标被遮挡，未点击")
    return h

def click(task,x,y,verify=None,popup=None):
    task.released()
    old=hit(task,x,y,popup)
    l,t,w,h=[U.GetSystemMetrics(i) for i in range(76,80)]
    if not(l<=x<l+w and t<=y<t+h):
        raise Halt("坐标不在屏幕内")
    event=lambda fl,dx=0,dy=0:Input(0,Payload(mouse=Mouse(dx,dy,0,fl,0,0)))
    send([event(0xC001,int((x-l+.5)*65536/w),int((y-t+.5)*65536/h))])
    time.sleep(.028)
    if verify and not verify():
        raise Stale("落点已改变，未点击")
    if hit(task,x,y,popup)!=old or gui.GetCursorPos()!=(x,y):
        raise Takeover("检测到接管，未点击")
    task.released()
    send([event(2),event(4)])

class Bridge:
    """Read-only lookups may time out. Never retry a submitted action."""
    def __init__(self):
        self.proc=None
        self.lock=threading.Lock()

    def close(self):
        p,self.proc=self.proc,None
        if p and p.poll() is None:
            p.stdin.close()
            try: p.wait(.2)
            except subprocess.TimeoutExpired: p.terminate()

    def ask(self,task,op,**kw):
        with self.lock:
            task.check()
            if not self.proc or self.proc.poll() is not None:
                self.proc=subprocess.Popen([str(BASE/"controls.exe")],stdin=-1,stdout=-1,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            p=self.proc
            q=queue.Queue()
            p.stdin.write(json.dumps(dict(op=op,hwnd=task.h,**kw)).encode()+b"\n")
            p.stdin.flush()
            threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start()
            try:
                deadline=time.monotonic()+2
                while True:
                    try:
                        data=json.loads(q.get(timeout=.03))
                        break
                    except queue.Empty:
                        task.check(False)
                        if time.monotonic()>deadline:
                            raise Halt("控件响应超时，请检查窗口")
            except Exception:
                self.close()
                raise
            if op!="invoke": task.check()
            if data.get("error"):
                raise Halt("控件不可用或被遮挡")
            return data

bridge=Bridge()

def center(c):
    return (int(c["x"]+c["width"]/2), int(c["y"]+c["height"]/2))

def operate(task,c,force=False,point=False):
    x,y=center(c)
    hit(task,x,y)
    a=bridge.ask(task,"probe",x=x,y=y)
    item=a["item"]
    if item["name"]!=c["name"] or ("id" in c and item["id"]!=c["id"]):
        raise Halt("落点与原控件不同")
    if point:
        U.SetCursorPos(x,y)
        return "已指向 · "+item["name"]
    token=dict(x=x,y=y,id=item["id"],window=a["window"])
    if not force and item["role"]=="button" and not a["pointerOnly"]:
        if bridge.ask(task,"invoke",**token).get("ok"):
            return "已调用 · "+item["name"]
        raise Halt("调用未确认，不重复点击")
    click(task,x,y,lambda:bridge.ask(task,"probe",**token)["item"]["name"]==item["name"])
    return "已点击 · "+item["name"]

# Local feature masks from this PC's QQ chrome. No chat content is stored.
QQ_MASKS={
"搜索":(71,28,"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA4AAOAwAAwAAP+AAcPgABgAA4OAA7//P//4DAGAB3GOAGAAMAGAP+McAMAAYAMAHcY7///AgAIAO//3DgODAAYAdxjuOGcGAAwA7jHA4cAMABgB3GODhgAIACAD//8P+wAYAMAPcY4BxwAwAYA+AwAHBwAwBgAd//A5/wA4PAA44cH/gwA//ABww4AHBgAPHADhzgHO4AAAHAHB+A+d8AAAGAOD4HgweAAAAAc+cefgOAAAAD3gPgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"),
"消息":(36,36,"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP/AAAB//4AAH//8AAP//+AAf///AAf///gA////gA////wB////wB////wB////wB////wB////wB////wB////wA////gA////gAf///AAP///AAP//8AAD//4AAB//gAAAf/AAAAH/AAAAA/AAAAAPAAAAACAAAAAAAAAAAAAAAAAAAA"),
"联系人":(36,36,"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAfgAAAA/8AAAA/+AAAA4HAAAA4DgAAA4BgAABwBwAABwBwAABwBgAAAwBgAAA4DgAAAcHAAAAf/AAAAH8AAAABwAAAAAAAAAB//wAAD//4AAPwB+AAPAAeAAcAAHAAcAAHAA4AADgA4AADgA4AADgA////gA////gAAAAAAAAAAAAAAAAAAAAAAAA")
}

OTHER={"消息":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAf/AAAB//wAAH8H8AAPAAeAAeAAPAAcAAHAA4AADgA4AABgBwAABwBwAABwBwAABwBgAABwBwAABwBwAABwBwAABwBwAABgA4AADgA4AAHgAcAAHAAOAAeAAHgA+AAD4B4AAB+DgAAAfzAAAAD/AAAAA/AAAAAOAAAAAAAAAAAAAAAAAAAA","联系人":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA/4AAAA/+AAAAf/AAAAf/AAAA//gAAA//gAAA//gAAA//gAAA//gAAA//AAAAf/AAAAP+AAAAH8AAAAAAAAAAAAAAAAf/AAAB//wAAH//8AAP//+AAP//+AAf///AAf///AAf///AA////gAf///AAP//+AAAAAAAAAAAAAAAAAAAAAAAAA"}

def qq_find(task,name):
    task.check()
    if app(task.h)!="qq.exe" or name not in QQ_MASKS:
        raise Halt("未找到 QQ 控件")
    l,t,_,_=gui.GetWindowRect(task.h)
    s=U.GetDpiForWindow(task.h)/144
    w,h,mask=QQ_MASKS[name]

    x1,y1,x2,y2=(70,38,300,185) if name=="搜索" else (0,45,85,245)
    box=(l+round(x1*s),t+round(y1*s),l+round(x2*s),t+round(y2*s))
    shot=np.asarray(ImageGrab.grab(box,all_screens=True).convert("L"),dtype=np.float32)
    def locate(m):
        templ=np.unpackbits(np.frombuffer(base64.b64decode(m),dtype=np.uint8))[:w*h].reshape(h,w)
        templ=cv2.resize(templ.astype('float32'),(round(w*s),round(h*s)))
        heat=cv2.matchTemplate(shot,templ,cv2.TM_CCOEFF_NORMED)
        _,score,_,loc=cv2.minMaxLoc(heat)
        return score,loc,templ
    score,loc,templ=max((locate(m) for m in [mask,OTHER.get(name)] if m),key=lambda it:it[0])
    if score<(.67 if name=="搜索" else .58):
        raise Halt("QQ 当前界面未匹配，未点击")
    return box[0]+loc[0]+templ.shape[1]//2,box[1]+loc[1]+templ.shape[0]//2

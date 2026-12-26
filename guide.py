"""Read-only, local tracking of one visible reference on the primary display."""
import ctypes as C
from ctypes import wintypes as W
import math, threading, time, secrets
from pen import route
import cv2
import numpy as np
from PIL import ImageGrab
from PySide6.QtCore import Qt,QObject,QPointF,QRectF,QTimer,Signal
from PySide6.QtGui import QPainter,QColor,QPolygonF
from PySide6.QtWidgets import QWidget
from desktop import U,physical,front,pid,gui

FLAGS=(Qt.WindowType.FramelessWindowHint|Qt.WindowType.Tool|Qt.WindowType.WindowStaysOnTopHint|
       Qt.WindowType.WindowDoesNotAcceptFocus|Qt.WindowType.NoDropShadowWindowHint)

def clear_frame(widget):
    hwnd=W.HWND(int(widget.winId()))
    for attr,value in ((2,1),(33,1),(34,0xfffffffe),(38,1)):
        data=W.DWORD(value)
        C.windll.dwmapi.DwmSetWindowAttribute(hwnd,attr,C.byref(data),4)

class Device(C.Structure):
    _fields_=[("page",W.USHORT),("usage",W.USHORT),("flags",W.DWORD),("target",W.HWND)]

def mouse_events(hwnd):
    # Background wheel notifications only. Do not take control of the mouse.
    dev=Device(1,2,0x100 if hwnd else 1,hwnd)
    return bool(U.RegisterRawInputDevices(C.byref(dev),1,C.sizeof(dev)))

def is_wheel(handle):
    data=C.create_string_buffer(80)
    size=W.UINT(len(data))
    header=8+2*C.sizeof(C.c_void_p)
    n=U.GetRawInputData(W.HANDLE(handle),0x10000003,data,C.byref(size),header)
    return n>=header+8 and W.DWORD.from_buffer(data).value==0 and bool(W.USHORT.from_buffer(data,header+4).value&0xc00)

def gray_frame(rgb,geo):
    return cv2.resize(cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY),geo[:2],interpolation=cv2.INTER_AREA)

class Anchor:
    @classmethod
    def create(cls,rgb,geo,box):
        gray=gray_frame(rgb,geo)
        x,y,w,h=box
        # Trim empty margins while retaining the entire expression.
        top=max(0,y-6);left=max(0,x-5)
        patch=gray[top:y+h+6,left:x+w+5]
        mask=cv2.morphologyEx(patch,cv2.MORPH_GRADIENT,np.ones((3,3),np.uint8))>36
        rows,cols=np.nonzero(mask)
        if len(rows)<24:return None
        x=left+int(cols.min());y=top+int(rows.min())
        w=int(cols.max()-cols.min()+1);h=int(rows.max()-rows.min()+1)
        if w<5 or h<5:return None
        obj=cls()
        obj.geo=geo
        obj.box=(x,y,w,h)
        obj.light=float(np.median(patch))>135
        l=max(0,x-12);t=max(0,y-9)
        obj.tile=gray[t:y+h+9,l:x+w+12].copy()
        obj.offset=(x-l,y-t)
        return obj

    def locate(self,gray):
        # Match the original template at multiple scales to avoid accumulating drift.
        small=cv2.resize(gray,None,fx=.6,fy=.6,interpolation=cv2.INTER_AREA)
        def attempt(f):
            ratio=.6*f
            tile=cv2.resize(self.tile,None,fx=ratio,fy=ratio,interpolation=cv2.INTER_AREA)
            th,tw=tile.shape
            if th<8 or tw<12 or th>=small.shape[0] or tw>=small.shape[1] or tile.std()<5:return (-1,0,0,f)
            match=cv2.matchTemplate(small,tile,cv2.TM_CCOEFF_NORMED)
            _,score,_,(x,y)=cv2.minMaxLoc(match)
            match[max(0,y-th//2):y+th//2+1,max(0,x-tw//2):x+tw//2+1]=-1
            other=cv2.minMaxLoc(match)[1]
            return (score if score-other>.045 else -1,x,y,f)
        best=attempt(1.)
        if best[0]<.91:
            for f in (.9,1.1,1.25,.8,1.2,1.5,.75,2.,.67,1.33,.5,1.75,.95,1.05,1.4,1.6,.6,1.15,.85):
                best=max(best,attempt(f))
                if best[0]>.91:break
            if best[0]>.44 and best[0]<.91:
                f=best[3]
                for d in (-.04,-.02,-.01,.01,.02,.04):
                    best=max(best,attempt(f+d))
        score,x,y,f=best
        if score<.72:return None
        dx,dy=self.offset
        _,_,w,h=self.box
        return (round(x/.6+dx*f),round(y/.6+dy*f),round(w*f),round(h*f))


def ppt_page():
    """Only inspect the active slide ID. Never open a file or start PowerPoint."""
    import pythoncom,win32com.client
    pythoncom.CoInitialize()
    try:
        ppt=win32com.client.GetActiveObject("PowerPoint.Application")
        if ppt.SlideShowWindows.Count:
            return ("show",int(ppt.SlideShowWindows(1).View.Slide.SlideID))
        return ("edit",int(ppt.ActiveWindow.View.Slide.SlideID))
    except (pythoncom.com_error,AttributeError,ValueError,TypeError):return None
    finally:pythoncom.CoUninitialize()

def local_frame(hwnd):
    """Read the foreground application without the layered answer/line windows."""
    from desktop import window_pixels
    if not hwnd or not gui.IsWindow(hwnd) or gui.IsIconic(hwnd):return None
    l,t,r,b=gui.GetWindowRect(hwnd)
    width,height=r-l,b-t
    sw,sh=U.GetSystemMetrics(0),U.GetSystemMetrics(1)
    x,y=max(0,l),max(0,t)
    right,bottom=min(r,sw),min(b,sh)
    if x>=right or y>=bottom or width*height>35000000:return None
    rgb=window_pixels(hwnd,width,height)
    if rgb is None:return None
    inside=rgb[y-t:bottom-t,x-l:right-l,2::-1]
    if inside[::8,::8].std()<1:return None
    if inside.shape[:2]==(sh,sw):return inside.copy()
    desktop=np.array(ImageGrab.grab(all_screens=False,include_layered_windows=False))
    desktop[y:bottom,x:right]=inside
    return desktop

def conversation_mark(rgb,rect,dpi):
    """Local Codex header fingerprint. Ignore body scroll, sidebar selection and status icons."""
    l,t,r,b=rect
    scale=dpi/96
    x0=max(0,l+round(132*scale))
    x1=min(rgb.shape[1],r-round(115*scale),l+round(448*scale))
    top=t+round(50*scale)
    bottom=min(b,rgb.shape[0],t+round(161*scale))
    if top<0 or bottom-top<48 or x1-x0<30:return None
    scan=cv2.cvtColor(rgb[top:bottom,x0:x1],cv2.COLOR_RGB2GRAY)
    lines=np.flatnonzero((abs(np.diff(scan.astype(np.int16),axis=1))>=5).mean(axis=0)>.75)
    if lines.size==0:return None
    divider=x0+int(lines[-1])
    left=divider+round(14*scale)
    right=min(rgb.shape[1],r,left+round(335*scale))
    y0=t+round(46*scale)
    y1=t+round(74*scale)
    if y0<0 or right-left<100:return None
    band=cv2.cvtColor(rgb[y0:y1,left:right],cv2.COLOR_RGB2GRAY)
    band=cv2.resize(band,(round(band.shape[1]/scale),28),interpolation=cv2.INTER_AREA)
    mask=(np.abs(band.astype(np.int16)-np.median(band))>64).astype(np.uint8)
    columns=np.flatnonzero(mask.sum(axis=0)>=2)
    if len(columns)<12 or columns[0]>32:return None
    gaps=np.flatnonzero(np.diff(columns)>10)
    end=columns[gaps[0] if gaps.size else -1]+1
    if end-columns[0]<18:return None
    mark=np.zeros((28,340),np.uint8)
    mark[:,:end-columns[0]]=mask[:,columns[0]:end]
    return mark

def title_changed(original,current):
    if original is None or current is None:return False
    padded=cv2.copyMakeBorder(current,2,2,2,2,cv2.BORDER_CONSTANT,value=0)
    score=cv2.matchTemplate(padded,original,cv2.TM_CCORR_NORMED).max()
    return score<.78

def different_page(old,new):
    # Ignore app chrome. Check whether most of the original body edges disappeared.
    masks=[]
    for surface in (old,new):
        region=surface.sample[57:179,69:306]
        masks.append(cv2.Canny(region,45,110))
    a,b=masks
    if np.count_nonzero(a)<120:return False
    retained=np.count_nonzero(a & cv2.dilate(b,np.ones((3,3),np.uint8)))/np.count_nonzero(a)
    return retained<.32

class Tracker(QObject):
    checked=Signal(int,object,object,object)
    def __init__(self,group):
        super().__init__()
        self.group=group
        self.generation=0
        self.task=None
        self.registered=False
        self.working=False
        self.checked.connect(self.accept)

    def start(self,task,hwnd):
        self.stop()
        if not getattr(task,"surface",None):return
        self.task=task
        self.surface=task.surface
        self.page=getattr(task,"page",None)
        self.title=getattr(task,"conversation_mark",None)
        self.registered=mouse_events(hwnd)
        self.reviewing=False
        self.keys=False
        self.drag=None
        self.due=None
        self.next_poll=time.monotonic()+.48
        self.last_frame=time.monotonic()
        self.navigation=False

    def stop(self):
        self.generation+=1
        if self.registered:mouse_events(None)
        self.registered=False
        self.task=None
        self.surface=None

    def verify(self):
        self.reviewing=True
        self.generation+=1
        self.due=time.monotonic()

    def changed(self,navigation=False):
        if not self.task:return
        self.generation+=1
        self.navigation|=navigation
        self.due=time.monotonic()+.24
        self.group.hide_lines()

    def observe(self):
        if not self.task:return
        now=time.monotonic()
        key=lambda v:bool(U.GetAsyncKeyState(v)&0x8000)
        nav=any(key(k) for k in (33,34,35,36,37,38,39,40,32))
        pressed=nav or (key(17) and any(key(v) for v in (187,189,107,109,48)))
        if pressed or self.keys:self.changed(nav)
        self.keys=pressed
        # Qt owns gestures inside answer cards. Never classify their release
        # as page navigation, which would clear unrelated guides and anchors.
        if any(card.drag is not None for card in self.group.cards):
            self.drag=None
            return
        if key(1):
            self.drag=gui.GetCursorPos()
        elif self.drag:
            self.drag=None
            self.changed(True)
        if self.working or self.drag:return
        if self.due is not None:
            if now>=self.due:self.scan(True)
        elif self.reviewing and now-self.last_frame>.45:self.scan(True)
        elif now>=self.next_poll:
            self.next_poll=now+.46
            frame=self.title is not None or now-self.last_frame>1.35
            if frame or self.surface.ppt:self.scan(frame)

    def scan(self,frame):
        from screen import Surface
        task=self.task
        old=self.surface
        refs=self.group.references()
        generation=self.generation
        triggered=self.due is not None or self.reviewing
        self.due=None
        self.working=True
        page=self.page
        title=self.title
        if frame:self.last_frame=time.monotonic()
        def valid():
            return generation==self.generation and (not task.view or front()==task.view)
        def worker():
            current=None
            result=None
            value=None
            try:
                physical()
                if not valid():return
                if old.ppt:
                    value=ppt_page()
                    if page and value and value!=page:return
                if not frame:return
                prev=previous_mark=None
                for _ in range(5):
                    if not valid():return
                    rgb=local_frame(task.view)
                    if rgb is None:return
                    if title is not None:
                        mark=conversation_mark(rgb,gui.GetWindowRect(task.view),U.GetDpiForWindow(task.view))
                        if title_changed(title,mark):
                            if previous_mark is not None and not title_changed(previous_mark,mark):
                                result="conversation"
                                return
                            previous_mark=mark
                            time.sleep(.11)
                            continue
                        previous_mark=None
                    thumb=cv2.cvtColor(cv2.resize(rgb,(320,200),interpolation=cv2.INTER_AREA),cv2.COLOR_RGB2GRAY)
                    if prev is None and not triggered and (cv2.absdiff(old.sample,thumb)>12).mean()<.0006:return
                    if prev is not None and (cv2.absdiff(prev,thumb)>14).mean()<.0018:break
                    prev=thumb
                    time.sleep(.085)
                else:return
                if not valid():return
                current=Surface(rgb,old.geo,old.ppt)
                current.work=getattr(old,"work",None)
                current.inline=old.inline
                if task.view and current.work:
                    l,t,r,b=gui.GetWindowRect(task.view)
                    sx,sy=old.geo[0]/rgb.shape[1],old.geo[1]/rgb.shape[0]
                    current.work=(round(l*sx),round(t*sy),round((r-l)*sx),round((b-t)*sy))
                gray=gray_frame(rgb,old.geo)
                result={}
                for ref in refs:
                    if not valid():return
                    result[ref]=ref.locate(gray)
            except (OSError,RuntimeError,gui.error,cv2.error):pass
            finally:
                try:self.checked.emit(generation,value,current,result)
                except RuntimeError:pass
        threading.Thread(target=worker,daemon=True).start()

    def accept(self,generation,page,current,result):
        self.working=False
        if generation!=self.generation or not self.task:return
        if result=="conversation":
            self.group.expire("会话标题已变化")
            return
        if self.page and page and page!=self.page:
            self.group.expire("切换幻灯片")
            return
        if page:self.page=page
        if current is None or result is None:return
        original=self.task.surface
        matched=any(result.values())
        same_slide=bool(self.page and page==self.page)
        if not same_slide and not matched:
            different=different_page(original,current)
            delta=(cv2.absdiff(original.sample[36:182,28:306],current.sample[36:182,28:306])>32).mean()
            if (different and (self.navigation or self.surface.ppt or delta>.17 or self.reviewing)) or delta>.57:
                self.group.expire("页面已变化")
                return
            if self.reviewing and (delta>.18 or (result and delta>.04)):
                self.group.expire("原回答已无明确依据")
                return
        if self.reviewing:
            self.reviewing=False
            self.group.verified()
        self.navigation=False
        self.surface=current
        self.group.relocate(current,result)

class Guide(QWidget):
    def __init__(self,motion):
        super().__init__(None,FLAGS|Qt.WindowType.WindowTransparentForInput)
        self.setWindowTitle("Keyline · 引导")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        clear_frame(self)
        self.motion=motion
        self.seed=secrets.randbits(32)
        self.anchor=None
        self.box=None
        self.phase=0.
        self.target=0.
        self.clock=QTimer(self)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock.timeout.connect(self.advance)
    def showEvent(self,e):
        super().showEvent(e)
        # Qt applies system corners when showing a native tool window.
        QTimer.singleShot(0,lambda:clear_frame(self))

    def bind(self,ref,card,index):
        self.anchor=ref
        self.card=card
        self.index=index
        self.box=ref.box

    def stop(self,instant=False):
        self.box=None
        self.animate_to(0,instant)

    def connect_line(self):
        if not self.box or not self.anchor:return
        card=QRectF(self.card.geometry())
        box=QRectF(*self.box)
        if card.adjusted(-6,-6,6,6).intersects(box):
            self.animate_to(0)
            return
        def edge(rect,toward,pad):
            c=rect.center()
            v=toward-c
            t=min(rect.width()/2/max(.001,abs(v.x())),rect.height()/2/max(.001,abs(v.y())))
            return c+v*(t+pad/max(1,v.manhattanLength()))
        a=edge(card,box.center(),0)
        spread=(self.index-(len(self.card.lines)-1)/2)*14
        if abs(a.y()-card.center().y())>card.height()/2-1:
            a.setX(max(card.left()+16,min(card.right()-16,a.x()+spread)))
        else:
            a.setY(max(card.top()+14,min(card.bottom()-14,a.y()+spread)))
        other=[c.geometry() for c in self.card.group.cards if c is not self.card]
        obstacles=[(r.left(),r.top(),r.right(),r.bottom()) for r in other]
        # Reject routes that turn back through their own answer.
        obstacles.append((card.left()+4,card.top()+4,card.right()-4,card.bottom()-4))
        scene=self.card.group.surface
        key=(a.x(),a.y(),self.box,tuple(obstacles),id(scene))
        if getattr(self,"route_key",None)!=key:
            plan=route((a.x(),a.y()),self.box,scene,obstacles,self.seed)
            if not plan:
                self.animate_to(0,True)
                self.route_key=None
                return
            self.style,self.strokes=plan
            points=np.vstack([s[0] for s in self.strokes])
            lo=np.floor(points.min(axis=0)).astype(int)-5
            hi=np.ceil(points.max(axis=0)).astype(int)+5
            for xy,_,_ in self.strokes:xy-=lo
            self.setGeometry(int(lo[0]),int(lo[1]),int(hi[0]-lo[0]),int(hi[1]-lo[1]))
            self.route_key=key
        self.dark=self.anchor.light
        self.animate_to(1)
        self.update()

    def animate_to(self,target,instant=False):
        self.target=target
        if self.phase==target:
            if not target:self.hide()
            return
        if target:self.show()
        if instant or not self.motion:
            self.phase=target
            self.clock.stop()
            if not target:self.hide()
            self.update()
        elif not self.clock.isActive():
            self.last=time.perf_counter()
            self.clock.start(16)

    def advance(self):
        now=time.perf_counter()
        dt=now-self.last
        self.last=now
        self.phase=min(1.,self.phase+dt/.54) if self.target else max(0.,self.phase-dt/.19)
        if self.phase==self.target:
            self.clock.stop()
            if not self.target:self.hide()
        self.update()

    def paintEvent(self,event):
        if not self.phase:return
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(min(1,self.phase*3))
        t=self.phase
        distance=(t-.075*math.sin(2*math.pi*t))*sum(length for _,_,length in self.strokes)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#087d71" if self.dark else "#67e3cc"))
        for xy,width,length in self.strokes:
            k=min(len(xy),round(len(xy)*distance/length))
            if k<2:break
            xy,width=xy[:k],width[:k]
            outline=np.vstack((xy+width,(xy-width)[::-1]))
            p.drawPolygon(QPolygonF([QPointF(float(x),float(y)) for x,y in outline]),Qt.FillRule.WindingFill)
            distance-=length
        p.end()

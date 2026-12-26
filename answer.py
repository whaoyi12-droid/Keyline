"""A non-activating answer that grows with the visible text."""
import math,time,re
from richtext import parse,layout,tinted,fit_height
from PySide6.QtCore import Qt,QObject,QPointF,QRectF,QTimer,Signal
from PySide6.QtGui import QColor,QFont,QPainter,QPainterPath,QPen,QTextLine,QFontMetricsF
from PySide6.QtWidgets import QWidget,QApplication
from guide import Guide,Tracker,FLAGS,clear_frame,is_wheel
from desktop import W
from screen import text_metrics
import gateway

WIPE=.40

def styled(raw):
    return parse(raw)[:2]

def spark(p,x,y,color,alpha,breath=0.):
    if alpha<=0:return
    p.save()
    p.setOpacity(p.opacity()*alpha)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.translate(x,y)
    p.rotate(45)
    size=6.6+breath*1.3
    p.drawRoundedRect(QRectF(-size/2,-size/2,size,size),2,2)
    p.restore()

class Card(QWidget):
    def __init__(self,group,refs):
        super().__init__(None,FLAGS)
        self.setWindowTitle("Keyline · 问屏")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        clear_frame(self)
        self.group=group
        self.badge=bool(refs and getattr(group.owner,"numbering",False))
        self.motion=group.motion
        self.lines=[]
        for index,ref in enumerate(refs):
            line=Guide(self.motion)
            line.bind(ref,self,index)
            self.lines.append(line)
        self.face=QFont("Microsoft YaHei UI")
        self.tick=QTimer(self)
        self.tick.setTimerType(Qt.TimerType.PreciseTimer)
        self.tick.timeout.connect(self.advance)
        self.owner=None
        self.drag=self.selection=None
        self.frame=QTimer(self)
        self.frame.setSingleShot(True)
        self.frame.setTimerType(Qt.TimerType.PreciseTimer)
        self.frame.timeout.connect(self.apply_pointer)
        self.pointer=None
        self.manual=False
        self.resize_area=None
        self.rejected=set()
        self.drag_moved=False
        self.links=[]
        self.equations={}
        self.images={}
        self.math_cache={}
        self.closing=False

        self.owner=group.owner
        self.started=None
        self.raw=""
        self.formats=[]
        self.text=""
        self.stream=True
        self.finished=False
        self.moving=None
        self.count=0.
        self.marker=1. if self.motion else 0.
        self.reveal=0. if self.motion else 1.
        self.line_pause=0.
        self.body=28. if self.badge else 49.
        self.draw_w=36. if self.badge else 58.
        self.finished_at=None
        g=QApplication.primaryScreen().availableGeometry()
        presentation=getattr(self.owner,"presentation",False)
        pixels,_=text_metrics(g.width(),g.height(),presentation)
        if self.badge:pixels=16
        self.step=round(pixels*1.52)
        self.face.setPixelSize(pixels)
        self.w=0
        self.dest=None

    def showEvent(self,e):
        super().showEvent(e)
        # Qt applies system corners when showing a native tool window.
        QTimer.singleShot(0,lambda:clear_frame(self))

    def start(self):
        if self.started is not None:return
        self.started=self.last=time.perf_counter()
        self.show()
        self.tick.start(16)

    def add(self,text):
        self.raw+=text
        self.text,self.formats,self.links,self.equations=parse(self.raw,self.face.pixelSize(),self.math_cache)
        if self.stream:self.text=self.text.rstrip("*")
        self.count=min(self.count,len(self.text))

    def sizes(self,final):
        g=QApplication.primaryScreen().availableGeometry()
        maxw=g.width()-24
        maxh=g.height()-24
        sizes=[]
        # Reserve enough space during streaming without painting empty rows.
        estimate=self.text if final else self.text+"宽"*max(0,86-len(self.text))
        natural=math.ceil(max(QFontMetricsF(self.face).horizontalAdvance(s) for s in estimate.split("\n")))+40
        preferred=math.ceil(max((img.width()/2 for img,_ in self.equations.values()),default=0))+46
        if "```" in self.raw:
            wide,_=layout(self.text,self.face,maxw,self.step,self.formats,self.equations)
            preferred=max(preferred,math.ceil(max((wide.lineAt(j).naturalTextWidth() for j in range(wide.lineCount())),default=0))+42)
        natural=max(preferred,natural)
        long_form=(len(estimate)>=80 or estimate.count("\n")>=4 or len(self.equations)>=3)
        ideal=text_metrics(g.width(),g.height(),False)[1] if long_form else 416
        candidates=[ideal,416,340,510,275,616,740,890,1080,234,maxw]
        if final:
            for part in estimate.splitlines()[:6]:
                width=math.ceil(QFontMetricsF(self.face).horizontalAdvance(part))+40
                if 290<width<670:candidates.append(width)
        for width in dict.fromkeys(min(maxw,max(132,natural),n) for n in candidates):
            if width<min(maxw,preferred):continue
            doc,h=layout(estimate,self.face,width,self.step,self.formats,self.equations)
            if h<=maxh:
                cost=abs(width-ideal)*.0016+max(0,h-190)*.001
                if long_form:
                    # Outweigh minor edge preferences, never a protected figure or another card.
                    cost+=min(21,9*max(0,h/width-.8)+max(0,min(480,natural)-width)*.014)
                for j in range(1,doc.lineCount()):
                    if doc.lineAt(j).naturalTextWidth()<min(80,(width-36)*.18):cost+=.075
                sizes.append((width,h,cost))
        if not sizes:
            # Keep the full text and formula offsets, including blank lines.
            _,height=layout(estimate,self.face,maxw,self.step,self.formats,self.equations)
            sizes=[(maxw,height,0)]
        return sizes

    def apply_rect(self,rect,whole=False):
        x,y,self.w,self.reserved,self.dark=rect
        self.pos0=QPointF(x,y)
        self.refresh()
        if whole:
            self.draw_w=self.w
            self.body=self.full_h
            self.count=len(self.text)
        self.setGeometry(x,y,round(self.draw_w),round(self.body))

    def relocate(self,rect,correction=False):
        if self.manual:return
        if self.moving is not None and rect==self.dest:return
        self.dest=rect
        if self.started is None or self.count==0:
            self.apply_rect(rect)
        elif self.finished and (self.x(),self.y(),self.w,self.full_h,self.dark)!=rect:
            if not self.motion:
                self.apply_rect(rect,True)
                self.connect_lines()
            else:
                self.correction=correction
                self.moving=time.perf_counter()
                self.suspend_lines()
                self.from_pos=QPointF(self.pos())
                self.applied=False
                self.tick.start(16)

    def suspend_lines(self):
        # Unlike stop(), this preserves the known anchor while only the card moves.
        for line in self.lines:line.animate_to(0,True)

    def connect_lines(self):
        if self.drag_moved or any(c.moving is not None for c in self.group.cards):return
        if not self.group.done or not self.finished or self.closing or self.badge or getattr(self.owner,"no_lines",False):return
        for index,line in enumerate(self.lines):
            if not line.box:continue
            x,y,w,h=line.box
            dist=math.hypot(max(0,self.x()-x-w,x-self.x()-self.width()),max(0,self.y()-y-h,y-self.y()-self.height()))
            if getattr(self.owner,"force_lines",False) or (dist>150 and index==0):line.connect_line()
            elif line.target:line.animate_to(0)

    def refresh(self):
        self.doc,self.full_h=layout(self.text,self.face,max(64,self.w),self.step,self.formats,self.equations)
        if self.badge:self.full_h=28
        if self.manual:
            self.ensure_bounds()
            self.dest=(round(self.pos0.x()),round(self.pos0.y()),self.w,self.full_h,self.dark)
        self.units=[0]
        for ch in self.text:self.units.append(self.units[-1]+1+(ord(ch)>65535))

    def end(self):
        self.stream=False
        self.text,self.formats,self.links,self.equations=parse((self.raw or self.text).rstrip(),self.face.pixelSize(),self.math_cache)
        self.refresh()

    def ensure_bounds(self):
        g=QApplication.primaryScreen().availableGeometry()
        self.pos0.setX(max(g.left()+4,min(g.right()-self.w-4,self.pos0.x())))
        self.pos0.setY(max(g.top()+4,min(g.bottom()-self.full_h-4,self.pos0.y())))

    def retract(self,instant=False):
        if not self.owner:return
        if not self.closing:
            self.closed_at=time.perf_counter()
            self.erase_duration=min(.55,.315+.041*(getattr(self,"row",0)+1))
            self.erase=0.
        self.closing=True
        for line in self.lines:line.stop(instant)
        if instant or not self.motion or self.started is None:
            self.hide()
            self.tick.stop()
            self.owner=self.doc=None
            for line in self.lines:line.deleteLater()
            self.group.leaving.discard(self)
            self.deleteLater()
            self.text=self.raw=""
            self.images.clear();self.math_cache.clear();self.equations.clear();self.links.clear()
        else:self.tick.start(16)

    def advance(self):
        now=time.perf_counter()
        dt=min(.05,now-self.last)
        age=now-self.started
        self.last=now
        if self.closing:
            self.erase=min(1.,(now-self.closed_at)/self.erase_duration)
            if self.erase>=1:
                self.retract(True)
                return
            self.update()
            return
        self.reveal=min(1.,self.reveal+dt/.23)
        if self.moving is not None:
            t=min(1,(now-self.moving)/(2*WIPE if self.correction else .29))
            p=t*t*(3-2*t)
            if t>=.5 and not self.applied:
                self.apply_rect(self.dest,True)
                self.applied=True
            if not self.correction:
                self.move((self.from_pos*(1-p)+QPointF(*self.dest[:2])*p).toPoint())
                self.reveal=1-.38*math.sin(t*math.pi)
            if t>=1:
                self.moving=None
                self.tick.stop()
                self.group.draw_guides()
            self.update()
            return
        if self.badge:
            self.count=len(self.text)
            self.setGeometry(round(self.pos0.x()),round(self.pos0.y()),self.w,28)
            if not self.stream and (age>.085 or not self.motion):
                self.finished=True
                self.reveal=1.
                self.tick.stop()
                self.group.next_card()
            self.update()
            return
        length=len(self.text)
        if not self.motion or getattr(self.owner,"kind","")=="translate":self.count=length
        elif age>=.50 and now>=self.line_pause and self.count<length:
            before=self.doc.lineForTextPosition(self.units[int(self.count)])
            rate=min(73,44+max(0,length-self.count-36)*.16)
            self.count=min(length,self.count+rate*dt)
            if before.isValid() and self.units[int(self.count)]>=before.textStart()+before.textLength() and self.count<length:
                self.line_pause=now+.05
        self.count=min(self.count,length)
        if self.count==length and not self.stream:
            if self.finished_at is None:self.finished_at=now
            self.marker=max(0,1-(now-self.finished_at)/.17) if self.motion else 0
        self.shown=self.units[int(self.count)]
        current=self.doc.lineForTextPosition(self.shown)
        self.row=max(0,current.lineNumber())
        if self.count==length:self.row=max(0,self.doc.lineCount()-1)
        height=24+sum(self.doc.rows[self.row]) if self.doc.rows else 24+self.step
        width=self.w
        if self.motion and self.row==0 and self.marker and current.isValid():
            width=min(self.w,max(60,current.cursorToX(self.shown)[0]+78))
            if self.count==length and not self.stream:width=self.w
        ease=1-math.exp(-dt*34) if self.motion else 1
        self.body+=(height-self.body)*ease
        self.draw_w+=(width-self.draw_w)*ease
        if abs(height-self.body)<.5:self.body=height
        if abs(width-self.draw_w)<.5:self.draw_w=width
        self.setGeometry(round(self.pos0.x()),round(self.pos0.y()),round(self.draw_w),round(self.body))
        if not self.stream and self.reveal==1 and self.count==length and not self.marker and self.body==height and self.draw_w==width:
            self.tick.stop()
            self.finished=True
            self.group.next_card()
        self.update()

    def corner(self,pos):
        if self.badge or self.stream:return ""
        horizontal="l" if pos.x()<19 else "r" if self.width()-pos.x()<19 else ""
        vertical="t" if pos.y()<19 else "b" if self.height()-pos.y()<19 else ""
        return horizontal+vertical if horizontal and vertical else ""

    def enterEvent(self,e):
        if self.finished and not self.badge and not self.closing:self.group.hint.emit("拖动移位 · Ctrl 拖选复制 · 四角缩放")
        super().enterEvent(e)

    def char_at(self,pos,hit=False):
        y=pos.y()-12
        for k,(x,top,width,height) in self.doc.objects.items():
            if x<=pos.x()-18<x+width and top<=y<top+height:
                return k if hit or pos.x()-18<x+width/2 else k+1
        for i,(top,height) in enumerate(self.doc.rows):
            if y>=top+height:continue
            line=self.doc.lineAt(i)
            if hit and (y<top or not 0<=pos.x()-18<line.naturalTextWidth()):return -1
            mode=QTextLine.CursorPosition.CursorOnCharacter if hit else QTextLine.CursorPosition.CursorBetweenCharacters
            return line.xToCursor(pos.x()-18,mode)
        return -1 if hit else self.units[-1]

    def link_at(self,pos):
        char=self.char_at(pos,True)
        return next((url for start,end,url in self.links if start<=char<end),None)

    def selected_text(self):
        start,end=sorted(self.selection)
        return "".join(self.equations.get(self.units[i],(None,ch))[1]
                       for i,ch in enumerate(self.text) if start<=self.units[i]<end)

    def resize_from(self,point):
        corner,origin,rect=self.drag
        left,top="l" in corner,"t" in corner
        dx=(point.x()-origin.x())*(-1 if left else 1)
        dy=(point.y()-origin.y())*(-1 if top else 1)
        g=QApplication.primaryScreen().availableGeometry().adjusted(4,4,-4,-4)
        maxw=rect.right()-g.left()+1 if left else g.right()-rect.left()+1
        maxh=rect.bottom()-g.top()+1 if top else g.bottom()-rect.top()+1
        if self.resize_area is None:
            self.resize_area=self.w*self.full_h
            wide,_=layout(self.text,self.face,g.width(),self.step,self.formats,self.equations)
            natural=math.ceil(max((wide.lineAt(j).naturalTextWidth() for j in range(wide.lineCount())),default=0))+38
            formula=math.ceil(max((img.width()/2 for img,_ in self.equations.values()),default=0))+42
            minimum=max(36+8*self.face.pixelSize(),formula)
            if "```" in self.raw:minimum=max(minimum,natural)
            self.width_limits=min(self.w,minimum),max(self.w,natural)
        area=self.resize_area
        low=max(self.width_limits[0],math.ceil(area/max(1,maxh)))
        high=min(self.width_limits[1],maxw,area//max(1,self.step+20))
        # Moving either axis changes the ratio. Use the dominant
        # axis, keeping the original area even after multiple drags.
        dw=dx/rect.width()
        dh=dy/rect.height()
        if abs(dw)>=abs(dh):desired=rect.width()+dx
        else:desired=area/max(1,rect.height()+dy)
        target=max(low,min(high,round(desired)))
        # Try the pointer first, then search back towards the last fitting width.
        # Cache rejected widths for this text so repeated edge drags stay cheap.
        direction=1 if target<self.w else -1
        stride=max(1,math.ceil(abs(target-self.w)/10))
        candidates=range(target,self.w,direction*stride)
        for width in candidates:
            if width in self.rejected:continue
            height=round(area/width)
            if not (0<height<=maxh and width<=maxw):continue
            doc,_=layout(self.text,self.face,width,self.step,self.formats,self.equations)
            if not fit_height(doc,height,self.step):
                self.rejected.add(width)
                continue
            self.w,self.full_h,self.doc=width,height,doc
            break
        else:return
        x=rect.right()+1-self.w if left else rect.left()
        y=rect.bottom()+1-self.full_h if top else rect.top()
        self.pos0=QPointF(x,y)
        self.draw_w=self.w
        self.reserved=self.body=self.full_h
        self.row=max(0,self.doc.lineCount()-1)
        self.shown=self.units[-1]
        self.setGeometry(x,y,self.w,self.full_h)
        self.update()

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.RightButton:
            self.group.dismiss.emit()
            return
        if self.closing or e.button()!=Qt.MouseButton.LeftButton:return
        p=e.position()
        ctrl=bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        mode=self.corner(p) or ("select" if ctrl and not self.badge else "move")
        self.drag_start=time.perf_counter()
        self.pointer=None
        self.max_frame=0.
        self.frame.stop()
        self.press_at=p
        self.selection=None
        if mode=="select":
            k=self.char_at(p)
            self.selection=(k,k)
        self.drag_moved=False
        self.drag=(mode,e.globalPosition(),self.geometry())
        self.update()

    def mouseReleaseEvent(self,e):
        if not self.drag:return
        mode,origin,rect=self.drag
        self.frame.stop()
        if self.pointer is not None:self.apply_pointer()
        self.drag=None
        moved=self.drag_moved
        self.drag_moved=False
        click=not moved and (e.globalPosition()-origin).manhattanLength()<5
        if moved and mode!="select" and hasattr(self.owner,"trace_id"):
            gateway.log(self.owner,"移动回答框" if mode=="move" else "缩放回答框",
                        elapsed_ms=gateway.ms(self.drag_start),peak_ms=round(self.max_frame*1000,1))
        if mode=="select" and click:
            self.selection=None
            url=self.link_at(self.press_at)
            if url:
                self.group.open_link.emit(url)
                return
            hit=self.char_at(self.press_at,True)
            if hit in self.equations:self.selection=(hit,hit+1)
        if mode=="select" and not click and self.selection:
            self.selection=(self.selection[0],self.char_at(e.position()))
            self.update()
        if self.selection:
            value=self.selected_text()
            if value:
                QApplication.clipboard().setText(value)
                self.group.hint.emit("选中内容已复制")
            self.update()
        elif moved:
            self.connect_lines()
            if self.finished and not self.group.done:self.group.next_card()

    def mouseMoveEvent(self,e):
        if self.closing:return
        corner=self.corner(e.position())
        if corner:cursor=Qt.CursorShape.SizeFDiagCursor if corner in ("lt","rb") else Qt.CursorShape.SizeBDiagCursor
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier and not self.badge:
            cursor=Qt.CursorShape.PointingHandCursor if self.link_at(e.position()) else Qt.CursorShape.IBeamCursor
        else:cursor=Qt.CursorShape.OpenHandCursor
        self.setCursor(cursor)
        if self.drag is None:return
        mode,origin,rect=self.drag
        delta=e.globalPosition()-origin
        if mode=="select":
            self.selection=(self.selection[0],self.char_at(e.position()))
            self.update()
            return
        if not self.drag_moved:
            if delta.manhattanLength()<3:return
            self.drag_moved=True
            self.suspend_lines()
        self.pointer=e.globalPosition()
        if not self.frame.isActive():self.frame.start(16 if mode=="move" else 32)

    def apply_pointer(self):
        point,self.pointer=self.pointer,None
        if self.closing or not self.drag or point is None:return
        start=time.perf_counter()
        mode,origin,rect=self.drag
        delta=point-origin
        self.manual=True
        self.moving=None
        if self.finished:
            self.tick.stop()
            self.reveal=1.
        if mode=="move":
            self.pos0=QPointF(rect.topLeft())+delta
            self.ensure_bounds()
            self.move(self.pos0.toPoint())
        else:
            self.finished=True
            self.marker=0.
            self.reveal=1.
            self.count=len(self.text)
            self.tick.stop()
            self.resize_from(point)
        self.max_frame=max(self.max_frame,time.perf_counter()-start)
        self.dest=(self.x(),self.y(),self.w,self.full_h,self.dark)

    def paintEvent(self,e):
        if not self.owner:return
        p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.TextAntialiasing)
        ease=1-(1-self.reveal)**3 if not self.closing else self.reveal**1.35
        w,h=self.width(),self.height()
        if self.closing:
            ease=self.reveal*(1-self.erase**2) if self.badge else self.reveal
        p.setOpacity(ease)
        if not self.closing and self.moving is not None and self.correction:
            progress=min(1.,(time.perf_counter()-self.moving)/(2*WIPE))
            frac=(2*progress-1) if self.applied else (1-2*progress)
            frac=max(0.,min(1.,frac))
            frac=frac*frac*(3-2*frac)
            p.setClipRect(QRectF(0,0,w*frac,h))
            p.setOpacity(ease*min(1.,frac*3))
        if self.badge:
            p.setBrush(QColor("#ed111721"));p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0,0,w,h),13,13)
            p.setPen(QColor("#ffffff"));p.setFont(self.face)
            p.drawText(QRectF(0,0,w,h),Qt.AlignmentFlag.AlignCenter,self.text.strip())
            p.end()
            return
        p.translate(w/2,h/2)
        p.scale(.96+.04*ease,.89+.11*ease)
        p.translate(-w/2,-h/2)
        p.setBrush(QColor("#181e28" if self.dark else "#f9fbff"))
        p.setPen(Qt.PenStyle.NoPen)
        shown=self.units[min(len(self.text),int(self.count))]
        if self.closing and self.doc.lineCount():
            # A single clip boundary erases ink and backing together.
            rows=min(self.doc.lineCount(),getattr(self,"row",0)+1)
            n=self.erase*rows
            row=min(rows-1,int(n))
            u=n-int(n)
            line=self.doc.lineAt(row)
            start=min(shown,line.textStart())
            finish=min(shown,line.textStart()+line.textLength())
            if u<.84:
                pos=start+(finish-start)*u/.84
                left=line.cursorToX(int(pos))[0]
                right=line.cursorToX(math.ceil(pos))[0]
                edge=(18+left+(right-left)*(pos-int(pos)))*min(1.,u/.07)
            else:
                right=18+line.cursorToX(finish)[0]
                edge=right+(w-right)*(u-.84)/.16
            top=0 if row==0 else 12+self.doc.rows[row][0]
            bottom=h if row==rows-1 else min(h,12+sum(self.doc.rows[row]))
            path=QPainterPath()
            edge=max(0.,min(w,edge))
            radius=min(12.,(w-edge)/2,(bottom-top)/2)
            path.moveTo(edge,top+radius)
            path.quadTo(edge,top,edge+radius,top)
            path.lineTo(w-radius,top)
            path.quadTo(w,top,w,top+radius)
            path.lineTo(w,h)
            if bottom<h:
                path.lineTo(0,h)
                corner=min(radius,edge/2)
                path.lineTo(0,bottom+corner)
                path.quadTo(0,bottom,corner,bottom)
                path.lineTo(edge-corner,bottom)
                path.quadTo(edge,bottom,edge,bottom-corner)
            else:
                path.lineTo(edge+radius,h)
                path.quadTo(edge,h,edge,h-radius)
            path.closeSubpath()
            p.setClipPath(path,Qt.ClipOperation.IntersectClip)
        p.drawRoundedRect(QRectF(0,0,w,h),min(17,h/2),min(17,h/2))
        color=QColor("#f4f6fa" if self.dark else "#172438")
        p.translate(18,12)
        p.setClipRect(QRectF(-3,-3,w-27,h-16),Qt.ClipOperation.IntersectClip)
        x=y=0
        for i in range(self.doc.lineCount()):
            line=self.doc.lineAt(i)
            if line.textStart()>shown:break
            y=line.y()
            x=line.cursorToX(shown)[0]
            p.save()
            p.setPen(color)
            top,height=self.doc.rows[i]
            if self.selection:
                a,b=sorted(self.selection)
                left=max(a,line.textStart())
                right=min(b,line.textStart()+line.textLength())
                if left<right:
                    lx=line.cursorToX(left)[0]
                    p.fillRect(QRectF(lx,top,line.cursorToX(right)[0]-lx,height),QColor(61,143,247,95))
            if shown<line.textStart()+line.textLength():
                p.setClipRect(QRectF(-1,top,x+1,height),Qt.ClipOperation.IntersectClip)
            line.draw(p,QPointF())
            p.restore()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for pos,rect in self.doc.objects.items():
            if pos>=shown:continue
            mask=self.equations[pos][0]
            key=(mask.cacheKey(),self.dark)
            if key not in self.images:self.images[key]=tinted(mask,self.dark)
            p.drawImage(QRectF(*rect),self.images[key])
        if self.marker and not self.closing and self.started is not None:
            age=time.perf_counter()-self.started
            spark(p,x+6,y+self.step*.48,color,self.marker,math.sin(age*7))
        p.end()

class Answer(QObject):
    """One lifetime, one observer and one placement pass for all related cards."""
    rendered=Signal(object)
    dismiss=Signal()
    hint=Signal(str)
    open_link=Signal(str)
    def __init__(self,motion,hwnd):
        super().__init__()
        self.motion=motion
        self.hwnd=hwnd
        self.tracker=Tracker(self)
        self.owner=None
        self.closing=False
        self.cards=[]
        self.leaving=set()
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda:self.expire("五分钟兜底"))
        self.review=QTimer(self)
        self.review.setSingleShot(True)
        self.review.setTimerType(Qt.TimerType.PreciseTimer)
        self.review.timeout.connect(self.verify)
        self.deadline=QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(lambda:self.expire("画面复核无响应"))

    def arm(self,delay=0):
        self.timer.start(300000+delay)
        self.review.start(150000+delay)

    def verify(self):
        if self.owner is None:return
        if getattr(self.owner,"static_overlay",False):return
        if not self.tracker.task:
            self.expire("缺少可复核画面")
            return
        self.deadline.start(9000)
        self.tracker.verify()

    def verified(self):
        self.deadline.stop()
        if self.owner and hasattr(self.owner,"trace_id"):gateway.log(self.owner,"画面复核通过")

    def begin(self,task):
        self.retract(True)
        self.closing=False
        self.owner=task
        self.ended=False
        self.done=False
        self.surface=getattr(task,"surface",None)
        if not getattr(task,"static_overlay",False):self.tracker.start(task,self.hwnd)

    def brief(self,task,text):
        self.begin(task)
        self.done=True
        self.arm(round(700+len(text)*1000/42))

    def references(self):
        return list(dict.fromkeys(line.anchor for c in self.cards for line in c.lines))

    def hide_lines(self):
        for card in self.cards:
            for line in card.lines:line.stop()

    def append(self,task,piece,refs=None):
        if self.owner is not task:self.begin(task)
        if not self.cards or refs is not None:
            if self.cards:self.cards[-1].end()
            card=Card(self,refs or ())
            self.cards.append(card)
            card.add(piece)
            taken=[c.dest[:4] for c in self.cards[:-1]]
            card.relocate(self.choose(card,taken,False))
            if getattr(task,"kind","")=="translate":card.start()
            else:self.next_card()
        else:
            card=self.cards[-1]
            card.add(piece)
            card.refresh()

    def choose(self,card,taken,final):
        if card.badge:
            anchor=card.lines[0].anchor
            x,y,w,h=getattr(anchor,"corner",anchor.box)
            g=QApplication.primaryScreen().availableGeometry()
            return (max(4,min(x+5,g.right()-40)),max(4,min(y+5,g.bottom()-34)),36,28,True)
        sizes=card.sizes(final)
        if not self.surface:
            g=QApplication.primaryScreen().availableGeometry()
            w,h,_=min(sizes,key=lambda s:s[2])
            return g.center().x()-w//2,min(g.top()+108,g.bottom()-h-10),w,h,True
        targets=[line.box for c in self.cards for line in c.lines if line.box]
        own=[line.box for line in card.lines if line.box]
        target=own[0] if len(own)==1 else None
        if len(own)>1:
            target=(round(sum(x+w/2 for x,y,w,h in own)/len(own)),
                    round(sum(y+h/2 for x,y,w,h in own)/len(own)),1,1)
        g=QApplication.primaryScreen().availableGeometry()
        island=(g.center().x()-302,g.top(),604,104)
        return self.surface.choose(sizes,target,taken+[island],targets)[0]

    def plan(self):
        taken=[c.dest[:4] for c in self.cards if c.manual]
        for c in self.cards:
            if c.manual:continue
            rect=self.choose(c,taken,True)
            taken.append(rect[:4])
            if self.done and rect!=c.dest and hasattr(self.owner,"trace_id"):
                gateway.log(self.owner,"整体避让",x=rect[0],y=rect[1],width=rect[2],height=rect[3])
            c.dest=rect
            if c.started is None or c.count==0 or self.done:c.relocate(rect)
            elif c.y()+c.full_h>QApplication.primaryScreen().availableGeometry().bottom() and not c.finished:
                c.apply_rect(rect)

    def end(self):
        self.ended=True
        self.cards[-1].end()
        # Assign stable reading order even if the usable gaps are scattered.
        if len(self.cards)>1 and getattr(self.owner,"kind","")!="translate":
            for i,c in enumerate(self.cards,1):
                if c.badge:continue
                prefix=f"{chr(0x245f+i)}  " if i<=20 else f"{i}. "
                c.raw=prefix+c.raw
                if c.count:c.count+=len(prefix)
                c.end()
                c.update()
        self.plan()
        self.next_card()

    def next_card(self):
        for c in self.cards:
            if not c.finished:
                c.start()
                return
        if not self.ended or self.done:return
        self.done=True
        if any(c.links or c.equations for c in self.cards):self.hint.emit("按 Ctrl 拖选复制或单击链接、公式")
        for c in self.cards:
            c.relocate(c.dest,correction=True)
            if hasattr(self.owner,"trace_id"):
                x,y,w,h,dark=c.dest
                gateway.log(self.owner,"选位",x=x,y=y,width=w,height=h,links=len(c.lines),
                            path="深色框" if dark else "浅色框")
        self.arm(round(2000*WIPE) if any(c.moving for c in self.cards) else 0)
        self.draw_guides()
        self.rendered.emit(self.owner)

    def draw_guides(self):
        if not self.done or any(c.moving is not None or not c.finished for c in self.cards):return
        for c in self.cards:c.connect_lines()

    def relocate(self,surface,found):
        previous=self.surface
        if not self.cards:return
        for card in self.cards:
            for line in card.lines:
                if line.anchor in found:
                    line.box=found[line.anchor]
                    if card.badge:
                        if line.box:
                            line.anchor.corner=line.box
                            card.show()
                        else:card.hide()
                if not line.box:line.animate_to(0)
        # Never feed our own partially typed cards back into the final layout.
        if not self.done or any(c.moving is not None or c.drag is not None for c in self.cards):return
        boxes=[c.dest[:4] for c in self.cards]
        targets=[r for r in found.values() if r]
        def hits(first,second):
            return QRectF(*first).adjusted(-4,-4,4,4).intersects(QRectF(*second))
        def obstruction(scene,rect):
            # Only the target window capture is guaranteed free of our overlays.
            # Outside it, a visible answer can otherwise chase its own pixels.
            area=QRectF(*rect)
            if scene.work:area=area.intersected(QRectF(*scene.work))
            if area.isEmpty():return 0.
            return scene.density(area.toRect().getRect())*area.width()*area.height()/(rect[2]*rect[3])
        fixed=[r for c,r in zip(self.cards,boxes) if c.manual]
        for i,card in enumerate(self.cards):
            if card.manual:continue
            rect=boxes[i]
            occupied=fixed+[r for j,r in enumerate(boxes) if j!=i and not self.cards[j].manual]
            conflict=any(hits(rect,b) for b in targets+occupied)
            if not card.badge and not conflict:
                old=obstruction(previous,rect) if previous else 0.
                now=obstruction(surface,rect)
                if now<=old+.003:continue
            self.surface=surface
            candidate=self.choose(card,occupied,True)
            if not card.badge:
                if any(hits(candidate[:4],b) for b in targets+occupied):continue
                if not conflict and obstruction(surface,candidate[:4])>=now-.003:continue
            if candidate!=card.dest:
                card.relocate(candidate)
                boxes[i]=candidate[:4]
                if hasattr(self.owner,"trace_id"):
                    gateway.log(self.owner,"整体避让",x=candidate[0],y=candidate[1],width=candidate[2],height=candidate[3])
        self.surface=surface
        self.draw_guides()

    def expire(self,reason):
        if self.owner and not self.closing:
            if hasattr(self.owner,"trace_id"):gateway.log(self.owner,"收回",path=reason)
            self.dismiss.emit()

    def retract(self,instant=False):
        self.timer.stop()
        self.review.stop()
        self.deadline.stop()
        self.tracker.stop()
        self.closing=True
        self.leaving.update(self.cards)
        for card in tuple(self.leaving):card.retract(instant)
        self.cards=[]
        if self.owner:
            self.owner.anchor=self.owner.surface=None
        self.surface=None
        self.owner=None

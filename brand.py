"""Keyline vector identity. One set of folds for Qt, SVG and the Windows launcher."""
import math
from functools import lru_cache
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPolygonF, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

# Upright, forward stroke, hinge, and the return which forms the foot of the L.
FOLDS=(
    (("M",5,1),("L",10,3.8),("Q",13,5.5,13,9),("L",13,36),
     ("L",8,33.2),("Q",5,31.5,5,28)),
    (("M",15,20),("L",15,15.6),("Q",15,12.4,18,10.7),("L",35,1),
     ("L",35,5.4),("Q",35,8.6,32,10.3)),
    (("M",15,22),("L",21.1,18.5),("Q",22.7,17.6,24.3,18.5),
     ("L",35,24.7),("L",27.3,29.1)),
    (("M",15,39),("L",15,34.6),("Q",15,31.4,18,29.7),("L",23,26.85),
     ("L",27.3,29.1),("L",35,24.7),("L",35,26.1),("Q",35,27.65,32,29.3)),
)
INK="#12181c"
MINT="#61e5c2"
SIZES=(16,20,24,28,32,40,48,64,96,128,256)


def ramp(x,y,w,h,first,last):
    g=QLinearGradient(x,y,x+w,y+h)
    g.setColorAt(0,QColor(first))
    g.setColorAt(1,QColor(last))
    return g


@lru_cache(maxsize=1)
def paths():
    result=[]
    for outline in FOLDS:
        path=QPainterPath()
        for op,*xy in outline:
            {"M":path.moveTo,"L":path.lineTo,"Q":path.quadTo}[op](*xy)
        path.closeSubpath()
        result.append(path)
    return result


def smooth(u):
    u=max(0.,min(1.,u))
    return u*u*(3-2*u)


def mark(p,cx,cy,size,*,dark=False,time=0.,fold=0.):
    """The two arms pivot at the K. During handoff the pieces gather into three points."""
    p.save()
    p.translate(cx,cy)
    p.scale(size/40,size/40)
    p.translate(-20,-20)
    p.setPen(Qt.PenStyle.NoPen)
    ink=QColor("#f7faf9" if dark else INK)
    jade=ramp(15,36,20,-10,"#26b2ab" if dark else "#147c80",MINT if dark else "#08b792")
    wave=(1-math.cos(time*math.tau/2.65))*.5 if time else 0.
    for i,path in enumerate(paths()):
        p.save()
        if i:
            p.translate(15,21)
            p.rotate((-10 if i==1 else 5)*wave)
            p.translate(-15,-21)
        if fold:
            a=path.boundingRect().center()
            b=QPointF((7,20,33,33)[i],20)
            p.translate(a+(b-a)*fold)
            p.scale(1-.77*fold,1-.77*fold)
            p.translate(-a)
            p.setOpacity(p.opacity()*(1-smooth((fold-.42)/.58)))
        p.setBrush(jade if i==3 else ink)
        p.drawPath(path)
        p.restore()
    p.restore()


P=QPointF
TAU=math.tau
NONE=Qt.PenStyle.NoPen
JADE="#09b594"

def mix(a,b,t):
    return a+(b-a)*t

def color(a,b,t):
    a,b=QColor(a),QColor(b)
    return QColor(*[round(mix(i,j,max(0,min(1,t)))) for i,j in zip(a.getRgb(),b.getRgb())])

def pillar(p):
    p.fillPath(paths()[0],QColor(INK))

def draw_k(p,lo,hi):
    # Sliding length in material coordinates, from the upper tip to the jade tip.
    for i,(start,stop,x0,x1) in enumerate(((0,23,35,15),(23,39,15,35),(39,62,35,15)),1):
        a=max(start,lo)
        b=min(stop,hi)
        if b<=a:continue
        p.save()
        def pos(d):return x0+(x1-x0)*(d-start)/(stop-start)
        left,right=sorted((pos(a),pos(b)))
        p.setClipRect(QRectF(left,-5,right-left,52),Qt.ClipOperation.IntersectClip)
        g=QLinearGradient(pos(start),0,pos(stop),0)
        for j in range(21):
            d=start+(stop-start)*j/20
            gap=hi-d
            c=color("#087d79",JADE,min(1,gap/17))
            g.setColorAt(j/20,color(c,INK,smooth((gap-20)/3)))
        p.fillPath(paths()[i],g)
        p.restore()

@lru_cache(maxsize=1)
def course():
    # Two turns about a real depth axis. Front faces cross over the post.
    pts=[]
    def add(x,y,z,half):
        d=0 if not pts else pts[-1][0]+math.hypot(x-pts[-1][1],y-pts[-1][2],z-pts[-1][3])
        pts.append((d,x,y,z,half))
    for j in range(25):
        f=j/25
        add(-3-2*math.sin(math.pi*f),-10+12*f,0,2.3)
    for j in range(241):
        f=j/240
        theta=TAU*2*f
        z=math.sin(theta)
        x=9-12*math.cos(theta)
        y=2+28*f+-.42*z
        add(x,y,z*9,2.6+.49*z)
    for j in range(1,101):
        t=j/100
        r=1-t
        x=-3*r**3-9*r*r*t+3*27*r*t*t+34*t**3
        y=30*r**3+3*44*r*r*t+3*13*r*t*t+5*t**3
        add(x,y,9*math.sin(t*math.pi),2.45+.95*t)
    out=[]
    for i,(d,x,y,z,w) in enumerate(pts):
        a,b=pts[max(0,i-1)],pts[min(i+1,len(pts)-1)]
        dx,dy=b[1]-a[1],b[2]-a[2]
        l=max(.001,math.hypot(dx,dy))
        # Edge-on twists attenuate the strip's thickness at the turns.
        w*=.58+.42*min(1,abs(dx)/l) if 25<=i<265 else 1.
        out.append((d,P(x,y),P(-dy*w/l,dx*w/l),z))
    return out

def ribbon(p,rows,head,behind):
    # Draw short sections rather than one self-intersecting path. The painter's
    # depth partition hides back crossings exactly under the fixed upright.
    lo=head-62
    for a,b in zip(rows,rows[1:]):
        if b[0]<=lo or a[0]>=head or ((a[3]+b[3]<0)!=behind):continue
        span=b[0]-a[0]
        u=max(0.,(lo-a[0])/span)
        v=min(1.,(head-a[0])/span)
        s=mix(a[1],b[1],u)
        t=mix(a[1],b[1],v)
        m=mix(a[2],b[2],u)
        n=mix(a[2],b[2],v)
        gap=head-(a[0]+b[0])*.5
        depth=(a[3]+b[3])/18
        tip=color("#00887f","#20cba6",.5+.5*depth)
        body=color("#59696c","#10191d",.5+.5*depth)
        if depth>.76:body=color(body,"#2c5d5a",(depth-.76)*2.7)
        col=color(tip,body,smooth((gap-18)/5))
        col.setAlphaF(smooth((s.y()+5)/6) if (s.y()<1 and a[0]<18) else 1.)
        p.setBrush(col)
        p.setPen(NONE)
        t=t+(t-s)*.55
        p.drawPolygon(QPolygonF([s+m,t+n,t-n,s-m]))
        if v<1 or u>0 or a[0]==lo or b[0]==head:
            c,w=(t,n) if v<1 or b[0]==head else (s,m)
            r=math.hypot(w.x(),w.y())
            p.drawEllipse(c,r,r)
    p.setPen(NONE)

def silk(p,t):
    if t<.62 or t>=3.98:
        mark(p,20,20,40)
        return
    p.save()
    p.setClipRect(QRectF(-12,-5,55,51),Qt.ClipOperation.IntersectClip)
    if t<1.04:
        # Peel away from the tail as the leading end dives below the baseline.
        f=(t-.62)/.42
        s=75*(.48*f+.52*f*f)
        pillar(p)
        draw_k(p,s,62+s)
        q=QPainterPath(P(17.45,36.45))
        q.cubicTo(12.5,40,16,45,7,49)
        p.setClipRect(QRectF(-10,36,65,20),Qt.ClipOperation.IntersectClip)
        for i in range(19 if s>0.35 else 0):
            a=i/19*14
            if a>s or a+1<s-62:continue
            c=color("#0aa98c",INK,smooth((s-a-17)/5))
            c.setAlphaF(1-smooth((a-4)/6))
            p.setPen(QPen(c,5.0,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(q.pointAtPercent(i/19),q.pointAtPercent((i+1)/19))
        p.restore()
        return
    rows=course()
    total=rows[-1][0]
    if t<1.27:head=rows[25][0]*smooth((t-1.04)/.23)
    elif t<3.12:head=mix(rows[25][0],rows[265][0],(t-1.27)/1.85)
    elif t<3.60:head=mix(rows[265][0],total,(t-3.12)/.48)
    else:head=total+62*smooth((t-3.60)/.38)
    ribbon(p,rows,head,True)
    pillar(p)
    ribbon(p,rows,head,False)
    if head>total:draw_k(p,0,head-total)
    p.restore()

@lru_cache(maxsize=205)
def idle_frame(index):
    # Cache only visited phases. A frame is 81 KiB at 3x scale.
    pm=QPixmap(144,144)
    pm.fill(Qt.GlobalColor.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(72,72)
    p.scale(2.4,2.4)
    p.translate(-20,-20)
    p.setPen(NONE)
    silk(p,index/60)
    p.end()
    return pm


IDLE_PERIOD=18.

def waiting(p,age):
    t=age%IDLE_PERIOD
    if t<.62 or t>=3.98:
        mark(p,0,0,32)
    else:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(-24,-24,48,48),idle_frame(int(t*60)),QRectF(0,0,144,144))
    if 3.69<t<4.34:
        # A narrow specular band tracks the returning tip down the three folds.
        y=-7+56*(t-3.69)/.65
        gleam=QLinearGradient(20,y-7,22.4,y+7)
        for at,alpha in ((0,0),(.30,35),(.49,192),(.59,128),(.82,22),(1,0)):
            gleam.setColorAt(at,QColor(220,255,248,alpha))
        p.save()
        p.scale(.8,.8)
        p.translate(-20,-20)
        if t<3.98:p.setClipRect(QRectF(14,-1,24,1+40*smooth((t-3.60)/.38)))
        for path in paths()[1:]:p.fillPath(path,gleam)
        p.restore()

def emblem(p,state,age,time):
    p.save()
    p.translate(48,28)
    def stroke(points,fraction,color,weight):
        if fraction<=0:return
        path=QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:path.lineTo(*pt)
        length=path.length()*fraction
        trace=QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:
            delta=QPointF(*pt)-trace.currentPosition()
            segment=math.hypot(delta.x(),delta.y())
            trace.lineTo(trace.currentPosition()+delta*min(1,length/segment))
            length-=segment
            if length<=0:break
        p.setPen(QPen(QColor(color),weight,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(trace)
    def dots(amount,join=0.):
        p.setPen(Qt.PenStyle.NoPen)
        for i,color in enumerate((INK,"#207b80","#0aaf8e")):
            y=-3.7*math.sin(time*6.6-i*1.4) if time else 0.
            x=(i-1)*10.5
            radius=amount*(3.35-y*.08)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x+(-10-x)*join,y*(1-join)),radius,radius)
    if state=="ok":
        gather=smooth(age/.14)
        if gather<1:dots(1-gather*.4,gather)
        u=smooth((age-.11)/.42)
        pop=1+.085*math.sin(u*math.pi)
        p.scale(pop,pop)
        stroke([(-10,0),(-3,7),(11,-8)],u,"#00916b",4.9)
    elif state=="error":
        stroke([(0,-10),(0,2)],smooth(age/.29),"#db513a",5.4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#db513a"))
        v=smooth((age-.235)/.18)
        p.drawEllipse(QPointF(0,10),v*2.9,v*2.9)
    elif state in ("busy","prefill"):
        u=smooth(age/.26)
        if u<1:mark(p,0,0,32,time=time,fold=u)
        dots(smooth((u-.38)/.62))
    else:
        waiting(p,age if time else 0.)
    p.restore()


def pixmap(size,*,tile=True,dark=True):
    pm=QPixmap(size,size)
    pm.fill(Qt.GlobalColor.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if tile:
        p.setPen(QPen(QColor("#465053"),max(.65,size/90)))
        p.setBrush(QColor(INK))
        p.drawRoundedRect(QRectF(.5,.5,size-1,size-1),size*.24,size*.24)
    mark(p,size/2,size/2,size*(.86 if size<=24 else .77) if tile else size,dark=dark)
    p.end()
    return pm


def icon():
    result=QIcon()
    for size in SIZES:result.addPixmap(pixmap(size))
    return result


if __name__=="__main__":
    # Generate redistributable vector artwork and a PNG-backed multi-resolution ICO.
    import struct
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QBuffer, QIODevice
    app=QApplication([])
    dest=Path(__file__).parent
    data=bytearray()
    header=bytearray(struct.pack("<HHH",0,1,len(SIZES)))
    for n in SIZES:
        buf=QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        if not pixmap(n).save(buf,"PNG"):raise RuntimeError("Icon export failed")
        png=bytes(buf.data())
        header.extend(struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(png),6+16*len(SIZES)+len(data)))
        data.extend(png)
    (dest/"Keyline.ico").write_bytes(header+data)
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" fill="'+INK+'">',
         '<title>Keyline</title>',
         '<defs><linearGradient id="line" gradientUnits="userSpaceOnUse" x1="15" y1="36" x2="35" y2="26"><stop stop-color="#147c80"/><stop offset="1" stop-color="#08b792"/></linearGradient></defs>']
    for i,outline in enumerate(FOLDS):
        d=" ".join(op+" ".join(map(str,xy)) for op,*xy in outline)+" Z"
        svg.append('<path '+('fill="url(#line)" ' if i==3 else '')+'d="'+d+'"/>')
    (dest/"Keyline.svg").write_text("\n".join(svg+["</svg>",""]),encoding="utf-8")

"""Screen-space ink strokes. Route once, then reveal by distance."""
import math
import random
import numpy as np


def route(start,box,surface,obstacles,seed):
    x,y,w,h=box
    origin=np.array(start,float)
    center=np.array((x+w/2,y+h/2))
    delta=center-origin
    length=np.linalg.norm(delta)
    if length<16:return None
    direction=delta/length
    normal=np.array([-direction[1],direction[0]])
    rng=random.Random(seed)
    gap=length-min((w/2+9)/max(.001,abs(direction[0])),
                   (h/2+9)/max(.001,abs(direction[1])))
    if gap<12:return None
    small=w<=155 and h<=78
    ink=surface.ink if surface is not None else None

    def clear(points):
        xs,ys=points.T
        for l,t,r,b in obstacles:
            if ((xs>l-2)&(xs<r+2)&(ys>t-2)&(ys<b+2)).any():return False
        if ink is not None:
            ix,iy=np.floor(points.T/4).astype(int)
            if ix.min()<1 or iy.min()<1 or ix.max()+2>=ink.shape[1] or iy.max()+2>=ink.shape[0]:return False
            count=ink[iy+2,ix+2]+ink[iy-1,ix-1]-ink[iy-1,ix+2]-ink[iy+2,ix-1]
            if (count>0).any():return False
        return True

    def stroke(points):
        s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
        ss=np.linspace(0,s[-1],max(6,int(s[-1]*.8)))
        a=np.array([np.interp(ss,s,col) for col in points.T]).T
        t=ss/s[-1]
        tangent=np.gradient(a,axis=0)
        n=tangent[:,::-1]*[-1,1]/np.maximum(.001,np.linalg.norm(tangent,axis=1)[:,None])
        a+=n*(.17*np.sin(ss*.15+seed%7)*np.sin(np.pi*t))[:,None]
        radius=(.86+.26*np.sin(12*t+seed%5)+.22*np.sin(22*t))*np.minimum(1,np.minimum(t,1-t)*10)**.55
        return a,n*radius[:,None],ss[-1]

    sign=rng.choice([-1,1])
    styles=(["circle"] if small else [])+(["loop"] if gap>185 and not small and max(w,h)<420 else [])+["arrow"]
    for style in styles:
        end=center-direction*(1/np.linalg.norm(direction/(np.array([w,h])*.65+12))) if style=="circle" else origin+gap*direction
        span=np.linalg.norm(end-origin)
        if span<10 or np.dot(end-origin,direction)<=0:continue
        for bend in (1,-1,.5,-.5,.12,-.12):
            t=np.linspace(0,1,max(90,int(span*1.25)))
            offset=np.sin(math.pi*t)*(1+.33*np.cos(math.pi*t))*min(65,span*.18)*bend*sign
            u=t*span
            if style=="loop":
                radius=min(span*.106,rng.uniform(22,36))
                theta=(t-rng.uniform(.42,.62))*span/radius
                weight=np.exp(-.34*theta**2)
                u=u-radius*rng.uniform(2.15,2.55)*theta*weight
                offset+=math.copysign(radius*rng.uniform(1.35,1.85),bend*sign)*weight
            points=origin+u[:,None]*direction+offset[:,None]*normal
            if not clear(points):continue
            if style=="circle":
                axes=np.array([w,h])*.65+12
                v=(end-center)/axes
                angle=math.atan2(v[1],v[0])
                z=np.linspace(0,1,320)
                a=angle+np.sign(bend)*z*math.tau*1.06
                ring=center+axes*np.array([np.cos(a),np.sin(a)-.09*np.cos(a)]).T*(1-.07*z[:,None])
                points=np.vstack((points,ring))
                if not clear(ring):continue
            if style=="arrow":
                axis=end-points[-6]
                axis/=np.linalg.norm(axis)
                wing=axis[::-1]*[-1,1]
                head=np.array([end-axis*13+wing*6,end,end-axis*11-wing*7])
                head=np.vstack([np.linspace(a,b,16) for a,b in zip(head,head[1:])])
                if not clear(head):continue
                return style,[stroke(points),stroke(head)]
            return style,[stroke(points)]
    return None

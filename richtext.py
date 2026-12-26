"""Local, inert inline objects for the desktop answer layout."""
import re
from contextlib import nullcontext
from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QFont,QTextCharFormat,QTextLayout,QImage,QColor,QPainter

TOKEN=re.compile(
    r"(?P<code>\x60{3}[^\n]*\n[\s\S]*?(?:\x60{3}|\Z)|\x60[^\n\x60]+\x60)"
    r"|(?P<math>\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|(?<![\d$])\$(?![$\s])[^$\n]+?\$(?!\$))"
    r"|(?P<link>!?\[[^\]\n]{0,150}\]\(https?://[^)\s]+\)|https?://[^\s<>，。；！、（））\]「」]+)"
    r"|(?P<bold>\*\*[^*\n]{1,250}\*\*)|(?P<italic>(?<![\w*])\*[^*\n]{1,100}\*)"
    r"|(?P<heading>^#{1,4} +[^\n]+)",re.M)

def units(value):
    return len(value.encode("utf-16-le"))//2

def safe_url(raw):
    if len(raw)>2048 or re.search(r"[\x00-\x20\\\u202a-\u202e\u2066-\u2069]",raw):return None
    url=QUrl(raw,QUrl.ParsingMode.StrictMode)
    if not url.isValid() or not url.host() or url.userInfo() or url.scheme() not in ("https","http"):return None
    return url

def formula(source,px):
    # MathText interprets a bounded mathematical subset without running TeX or a shell.
    if len(source)>550 or re.search(r"\\(?:hspace|input|write|include|file|href|url|rule|kern|def|newcommand)",source):return None
    import numpy as np
    from matplotlib.mathtext import MathTextParser
    from matplotlib.font_manager import FontProperties
    source=source.replace(r"\boxed{","{")
    source=re.sub(r"\\[dt]frac",r"\\frac",source)
    source=re.sub(r"\\(?:display|text)style\b","",source)
    source=re.sub(r"\\begin\{(?:aligned|align\*?|gathered)\}|\\end\{(?:aligned|align\*?|gathered)\}","",source)
    import matplotlib as mpl
    cjk=r"[\u3400-\u9fff\u3000-\u303f\uff01-\uff60]+"
    if re.search(cjk,source):
        # Do not nest \mathrm inside MathText's literal \text parser.
        source=re.sub(r"\\text\{([^{}]*)\}",
                      lambda m:r"\mathrm{"+m[1].strip().replace(" ",r"\ ")+"}"
                      if re.search(cjk,m[1]) else m[0],source)
        source=re.sub(cjk,lambda m:r"{\mathrm{"+m[0]+"}}",source)
        fonts=mpl.rc_context({"mathtext.fontset":"custom","mathtext.rm":"Microsoft YaHei",
                              "mathtext.it":"DejaVu Sans:italic","mathtext.cal":"DejaVu Sans"})
    else:fonts=nullcontext()
    rows=re.split(r"\\\\",source.replace("&",""))
    with fonts:return render_rows(rows,px,MathTextParser,FontProperties,np)

def render_rows(rows,px,MathTextParser,FontProperties,np):
    try:
        parser=MathTextParser("agg")
        images=[]
        for row in rows:
            if not row.strip():continue
            alpha=np.asarray(parser.parse("$"+row.strip()+"$",dpi=144,prop=FontProperties(size=px)).image)
            h,w=alpha.shape
            if w==0 or h==0 or w*h>2500000:return None
            images.append(alpha)
        if not images:return None
        a=np.zeros((sum(len(v)+8 for v in images),max(v.shape[1] for v in images)+8),np.uint8)
        y=3
        for v in images:
            a[y:y+len(v),4:4+v.shape[1]]=v
            y+=len(v)+8
        return QImage(a.data,a.shape[1],a.shape[0],a.strides[0],QImage.Format.Format_Alpha8).copy()
    except (ValueError,RuntimeError,TypeError,OverflowError,RecursionError,IndexError):return None

def tinted(mask,dark):
    img=QImage(mask.size(),QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#f4f6fa" if dark else "#172438"))
    painter=QPainter(img)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.drawImage(0,0,mask)
    painter.end()
    return img

def span(start,length,fmt):
    item=QTextLayout.FormatRange()
    item.start=start
    item.length=length
    item.format=fmt
    return item

def parse(raw,px=18,cache=None):
    chunks=[]
    styles=[]
    links=[]
    equations={}
    offset=last=0
    def put(value,fmt=None):
        nonlocal offset
        n=units(value)
        if fmt and n:styles.append(span(offset,n,fmt))
        offset+=n
        chunks.append(value)
    for token in TOKEN.finditer(raw):
        put(raw[last:token.start()])
        last=token.end()
        value=token[0]
        fmt=QTextCharFormat()
        kind=token.lastgroup
        if kind=="math":
            block=value.startswith(("$$",r"\["))
            size=2 if block or value.startswith(r"\(") else 1
            source=value[size:-size].strip()
            if cache is not None:
                key=(source,px)
                if key not in cache:cache[key]=formula(source,px)
                mask=cache[key]
                if mask is not None:
                    if block and token.start() and raw[token.start()-1]!="\n":put("\n")
                    equations[offset]=(mask,value)
                    put("\u200b")
                    if block and raw[last:last+1] not in ("","\n"):put("\n")
                    continue
            put(value)
            continue
        if kind=="link":
            match=re.fullmatch(r"(!?)\[([^\]]*)\]\((.+)\)",value)
            url=match[3] if match else value.rstrip(".,;:!?")
            if not safe_url(url):
                put(value)
                continue
            if match:
                name=match[2] or safe_url(url).host()
                prefix="图片 · " if match[1] else ""
                if re.search(r"\.(?:mp3|ogg|m4a|wav|flac)(?:[?#]|$)",url,re.I):prefix="音频 · "
                value=prefix+name
            links.append((offset,offset+units(value),url))
            fmt.setFontUnderline(True)
        elif kind=="code":
            value=value.partition("\n")[2].removesuffix("\x60\x60\x60").removesuffix("\n") if value.startswith("\x60\x60\x60") else value[1:-1]
            fmt.setFontFamilies(["Consolas","NSimSun"])
            fmt.setFontFixedPitch(True)
        elif kind in ("bold","heading","italic"):
            if kind=="heading":inner=value.lstrip("# ").strip("*")
            elif kind=="italic":inner=value[1:-1]
            else:inner=value[2:-2]
            if kind=="italic":fmt.setFontItalic(True)
            else:fmt.setFontWeight(QFont.Weight.Bold)
            # Nested objects use Qt UTF-16 offsets, also after emoji.
            value,nested,urls,math=parse(inner,px,cache)
            base=offset
            put(value,fmt)
            for item in nested:
                item.start+=base
                styles.append(item)
            links.extend((i+base,j+base,url) for i,j,url in urls)
            equations.update((i+base,v) for i,v in math.items())
            continue
        put(value,fmt)
    put(raw[last:])
    return "".join(chunks),styles,links,equations

def layout(text,face,width,step,formats=(),equations=None):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QTextOption
    doc=QTextLayout(text.replace("\n","\u2028"),face)
    styles=list(formats)
    objects={}
    for pos,(mask,_) in (equations or {}).items():
        ratio=min(.5,(width-42)/mask.width())
        w,h=mask.width()*ratio,mask.height()*ratio
        fmt=QTextCharFormat()
        fmt.setFontLetterSpacingType(QFont.SpacingType.AbsoluteSpacing)
        fmt.setFontLetterSpacing(w)
        styles.append(span(pos,1,fmt))
        objects[pos]=(w,h)
    if styles:doc.setFormats(styles)
    opt=QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setTextOption(opt)
    doc.beginLayout()
    doc.rows=[]
    doc.objects={}
    y=0
    while True:
        line=doc.createLine()
        if not line.isValid():break
        line.setLineWidth(width-36)
        start=line.textStart()
        items=[k for k in objects if start<=k<start+line.textLength()]
        height=max([step]+[round(objects[k][1])+6 for k in items])
        if line.textLength()<=1 and line.naturalTextWidth()<1 and not items:height=round(step*.46)
        line.setPosition(QPointF(0,y+(height-step)/2))
        for pos in items:
            w,h=objects[pos]
            doc.objects[pos]=(line.cursorToX(pos)[0],y+(height-h)/2,w,h)
        doc.rows.append((y,height))
        y+=height
    doc.endLayout()
    return doc,24+max(y,step)

def fit_height(doc,height,step):
    """Distribute small rounding differences between baselines without scaling glyphs."""
    from PySide6.QtCore import QPointF
    rows=doc.rows
    if not rows:return False
    delta=height-24-sum(rows[-1])
    if not delta:return True
    # A new line changes the required height in a single jump. Reject shapes
    # that would squash a line, stretch a paragraph, or add a blank bottom row.
    limit=max(2,round(step*.12))
    if abs(delta)>limit*len(rows):return False
    edges=[round(i*delta/len(rows)) for i in range(len(rows)+1)]
    for i,(y,h) in enumerate(rows):
        line=doc.lineAt(i)
        new_h=h+edges[i+1]-edges[i]
        if h>=step and new_h<min(h,line.height()):return False
        offset=(edges[i]+edges[i+1])/2
        line.setPosition(QPointF(0,line.y()+offset))
        rows[i]=(y+edges[i],new_h)
        if doc.objects:
            for k,(x,top,w,img_h) in doc.objects.items():
                if line.textStart()<=k<line.textStart()+line.textLength():
                    doc.objects[k]=(x,top+offset,w,img_h)
    return True

"""In-process question context and a local, fixed-vocabulary session journal."""
from dataclasses import dataclass
from datetime import datetime
import storage
from collections import Counter
import re, secrets
from desktop import app

JOURNAL=storage.ROOT / "会话记忆.md"
FOLLOW=re.compile(r"^(追问|接着|继续|那|再说|再讲|为什么|为何|换个说法|说简单|举个例|能不能再|没看懂|还是不懂)|上[一个次轮]|刚才|前面|之前|你说的|它们|这个结论|这一步|这样|左图|右图|上图|下图|左边那|右边那|同理|呢[？?]?$")
DETAIL=re.compile(r"置顶|未读|角标|徽标|小图标|选中状态|细微|找不同")
TOPICS=[
    ("置顶会话","置顶"),("未读标记","未读"),("电桥","电桥"),("介质损耗","介质损耗|介损"),
    ("气体击穿","气体击穿|空气击穿|击穿电压"),("绝缘","绝缘"),("电场","电场"),
    ("容抗","容抗"),("电容","电容"),("串并联","串联|并联"),("电路","电路|电阻"),
    ("公式","公式|方程"),("波形","波形"),("图表","图表|左右图|左图|右图|示意图"),
    ("课件","课件|PPT|幻灯片"),("界面状态","按钮|图标|选中|界面"),("程序错误","报错|异常|错误"),
    ("文档","文档|文件"),("网页","网页|网址"),("翻译","翻译"),("计算","计算|算式"),("原理","原理|成因")]
APPS={"powerpnt.exe":"PowerPoint","weixin.exe":"微信","wechat.exe":"微信","qq.exe":"QQ",
      "chrome.exe":"Chrome","msedge.exe":"Edge","chatgpt.exe":"ChatGPT","winword.exe":"Word",
      "excel.exe":"Excel","calculatorapp.exe":"计算器","notepad.exe":"记事本"}
MODES={"plan":"任务规划","result":"综合任务","text":"文字问答","ask":"询问","translate":"连续翻译","launch":"启动应用","direct":"快捷操作","point":"指向控件","agent":"连续任务","screen":"问屏"}

def effort(goal):
    if goal.startswith("快速问"):return "off"
    if goal.startswith("深入问") or re.search("严格证明|完整推导|逐步推导|深入推理",goal):return "max"
    if DETAIL.search(goal) or re.search("推导|为什么|为何|解题|证明|计算过程|分析原因|判断依据|怎么算|纠错|仔细检查",goal):return "high"
    if re.search("读一遍标题|只读出|只抄录|逐字抄",goal):return "off"
    if re.search("解释|理解|看不懂|没懂|不懂|怎么|为啥|区别|推理|求解|多少|解答|题|举例",goal):return "high"
    return "low"

def topics(text):
    return [title for title,pattern in TOPICS if re.search(pattern,text,re.I)]

@dataclass
class Turn:
    question:str
    answer:str
    image:bytes
    source:str
    parent:int

@dataclass(frozen=True)
class Context:
    turns:tuple=()
    parent:int=-1

    previous:object=None

    @property
    def picture(self):
        return self.previous

    def messages(self):
        return [dict(role=role,content=text) for turn in self.turns
                for role,text in (("user",turn.question),("assistant",turn.answer))]

def history_messages(task):
    ctx=getattr(task,"context",None)
    return ctx.messages() if isinstance(ctx,Context) else []

def safe_history(text):
    text=storage.SECRET.sub("[密钥已省略]",text)
    return re.sub(r"(?i)(password|api[_ -]?key|bearer|密码|验证码|密钥|token)[：:= ]*[^\s，。；、]{3,}",r"\1[已省略]",text)

class Session:
    def __init__(self,path=JOURNAL,*,archive=False):
        self.archive=archive
        self.write_error=False
        self.path=path
        self.start=datetime.now()
        self.turns=[]
        self.tag=self.new_tag()
        self.entries=[]
        self.saved=0

    def new_tag(self):
        while True:
            tag=secrets.token_hex(2).upper()
            if not self.archive or not storage.conversation_path(tag).exists():return tag

    @staticmethod
    def load(tag):
        data=storage.read_private(storage.conversation_path(tag))
        if not isinstance(data,list) or not data:raise ValueError("无记录")
        turns=[]
        for i,row in enumerate(data):
            if not isinstance(row,list) or len(row)!=3 or not all(isinstance(x,str) for x in row):
                raise ValueError("格式异常")
            turns.append(Turn(row[0],row[1],b"",row[2],i-1))
        return turns

    def resume(self,tag):
        if self.tag==tag:return
        turns=self.load(tag)
        self.tag,self.turns=tag,turns
        self.write_error=False

    def persist(self):
        if not self.archive or not self.turns:return
        try:
            storage.write_private(storage.conversation_path(self.tag),
                                  [[t.question,t.answer,t.source] for t in self.turns])
            self.write_error=False
        except OSError:self.write_error=True

    def reset(self):
        self.write_error=False
        self.turns.clear()
        self.tag=self.new_tag()

    def context(self,goal,source):
        if not self.turns or goal.startswith("单问"):return Context()
        # Preserve chronology across topics and applications. The topic heuristic
        # only decides whether a prior screenshot helps, never which text to keep.
        chosen=[]
        budget=200000
        for turn in reversed(self.turns):
            size=len(turn.question)+len(turn.answer)
            if chosen and size>budget:break
            chosen.append(turn)
            budget-=size
        explicit=bool(FOLLOW.search(goal))
        picture=next((t for t in chosen if t.image and
                      (t.source==source or explicit)),None)
        if not explicit and re.search("换个话题|新问题|仅看当前|另一张",goal):picture=None
        return Context(tuple(reversed(chosen)),len(self.turns)-1,picture)

    def record(self,task,ok):
        if getattr(task,"noted",False) or not hasattr(task,"question"):return
        task.noted=True
        goal=task.question
        answer=getattr(task,"reply_text","")
        ctx=getattr(task,"context",Context())
        source=getattr(task,"source","") or app(task.h)
        has_translation=task.kind=="translate" and getattr(task,"translated_pages",0)>0
        if not getattr(task,"isolated",False) and not goal.startswith("单问") and (not task.abort.is_set() or has_translation) and answer:
            notes=getattr(task,"dialogue",[])
            if notes:goal+="\n"+"\n".join(notes)
            self.turns.append(Turn(safe_history(goal),safe_history(answer),getattr(task,"jpeg",b"") if task.kind=="screen" else b"",source,ctx.parent))
            self.persist()
            # Bound resident image memory independently of text history.
            remaining=48*1024*1024
            for turn in reversed(self.turns):
                remaining-=len(turn.image)
                if remaining<0:turn.image=b""
        task.jpeg=b""
        task.context=Context()
        task.reply_text=""
        task.question=""
        action=MODES.get(task.kind,"任务")
        if task.kind=="screen":
            action="追问" if ctx.turns else "问屏"
            for pattern,verb in (("为什么|为何|原因","分析原因"),("比较|对比|区别|左右","比较"),("总结|概括","概括"),("推导|证明","推导"),("置顶|辨认|识别","识别"),("解释|讲解","解释")):
                if re.search(pattern,goal):
                    action+=" · "+verb
                    break
        name=APPS.get(source,"桌面")
        labels=topics(goal+" "+answer)
        if not labels and ctx.turns:labels=topics(ctx.turns[-1].question)
        status="完成" if ok else ("取消" if task.abort.is_set() else "中止")
        # Only these predefined labels are allowed into the file. No user/model prose.
        self.entries.append((datetime.now().strftime("%H:%M"),name,action,"、".join(labels[:3]),status))

    def summary(self):
        items=self.entries[self.saved:]
        if not items:return ""
        counts=Counter(e[4] for e in items)
        stamp=self.start.strftime("%Y-%m-%d %H:%M")
        head=f"## {stamp} 至 {datetime.now():%H:%M}　共 {len(items)} 项"
        rows=[head,"","，".join(f"{key} {value} 项" for key,value in counts.items()),""]
        for clock,name,action,labels,status in items:
            rows.append("- "+" · ".join(x for x in (clock,name,action,labels,status) if x))
        return "\n".join(rows)+"\n\n"

    def preview(self):
        history=""
        if self.path.exists():
            with self.path.open("rb") as f:
                f.seek(max(0,self.path.stat().st_size-64000))
                history=f.read().decode("utf8",errors="ignore")
        return history+(self.summary() or "本次还没有新任务。")

    def save(self):
        summary=self.summary()
        if not summary:return
        if self.path==JOURNAL:self.path.parent.mkdir(exist_ok=True,parents=True)
        with self.path.open("a",encoding="utf-8") as f:
            if f.tell()==0:f.write("# Keyline 会话记忆\n\n")
            f.write(summary)
        self.saved=len(self.entries)

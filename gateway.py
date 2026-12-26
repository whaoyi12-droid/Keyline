"""A process-local Windows action gateway. No listener, no phone connection."""
import time, json, os, threading, re, uuid
from collections import deque
from pathlib import Path
from desktop import Halt, InvalidTool, app

import sys
from storage import ROOT
TRACE=(ROOT if getattr(sys,"frozen",False) else Path(__file__).parent)/"steps.jsonl"
LOCK=threading.Lock()
RECENT=deque(maxlen=240)
def restore():
    try:
        with TRACE.open(encoding="utf-8") as f:
            for line in deque(f,maxlen=RECENT.maxlen):
                try:row=json.loads(line)
                except ValueError:continue
                if isinstance(row,dict) and {"event","task","step","time","app"}<=row.keys():
                    RECENT.append(row)
    except (OSError,UnicodeError):pass
restore()
class NeedVision(Halt):
    """Only used before any click, with no write effect to retry."""
PROTECTED={"cmd.exe","powershell.exe","pwsh.exe","windowsterminal.exe","conhost.exe",
           "regedit.exe","taskmgr.exe","credentialuibroker.exe","consent.exe","keepass.exe",
           "keepassxc.exe","1password.exe","bitwarden.exe","python.exe","pythonw.exe",
           "code.exe","devenv.exe","wezterm-gui.exe","mmc.exe","systemsettings.exe"}
RISK=re.compile(r"发送|发出消息|发帖|支付|付款|转账|购买|订单|提交|删除|清空|保存|覆盖|发布|上传|安装|下载|同意|授权|权限|启用编辑|登录|登陆|注销|密码|口令|验证码|密钥|关闭窗口|退出|重置|移除|拨打|呼叫|运行程序|执行命令|终端|共享|确认|确定|"
                r"\b(?:yes|ok|run|allow|send|share|pay|buy|post|purchase|submit|upload|download|delete|remove|reset|install|login|log in|sign in|password|secret|token|save|accept|confirm|transfer|authorize|checkout|close)\b",re.I)
KEYS={"tab":(9,),"shift+tab":(16,9),"down":(40,),"up":(38,),"left":(37,),"right":(39,),
      "pagedown":(34,),"pageup":(33,),"home":(36,),"end":(35,),"ctrl+f":(17,70),
      "ctrl+l":(17,76),"ctrl+t":(17,84),"ctrl+a":(17,65),"enter":(13,)}
KEYS.update({"backspace":(8,),"ctrl+z":(17,90),"shift+left":(16,37),"shift+right":(16,39),"ctrl+home":(17,36),"ctrl+end":(17,35),"ctrl+g":(17,71)})
CHAT_KEYS=("pagedown","pageup","up","down","home","end")
KINDS={"drag":"拖动","click":"点击","type":"输入","scroll":"滚动","key":"按键","wait":"稍候","done":"完成","pause":"交给你"}
def ms(start):
    return round((time.perf_counter()-start)*1000)

def recent():
    with LOCK:
        return list(RECENT)

def log(task,event,detail="",**fields):
    # Never log user/model prose, page titles, typed content, keys or images.
    row={"time":time.strftime("%m-%d %H:%M:%S"),"task":task.trace_id,
         "step":task.step,"app":app(task.h),"event":event,**fields}
    with LOCK:
        task.stage=event
        RECENT.append(dict(row,detail=detail[:220]))
        try:
            TRACE.parent.mkdir(parents=True,exist_ok=True)
            if TRACE.exists() and TRACE.stat().st_size>512000:
                with TRACE.open("r",encoding="utf-8") as f:
                    tail=deque(f,maxlen=600)
                TRACE.write_text("".join(tail),encoding="utf-8")
            with TRACE.open("a",encoding="utf-8") as f:
                f.write(json.dumps(row,ensure_ascii=False)+"\n")
        except OSError:
            pass

def begin(task,mode):
    task.trace_id=uuid.uuid4().hex[:8]
    task.stage="开始"
    task.step=0
    log(task,"开始",route=mode)

def stop(task,exc):
    reason=str(exc).split(" · ")[0][:55] if isinstance(exc,Halt) else task.stage+"后 "+type(exc).__name__
    log(task,"中止",path=getattr(exc,"status","error"),detail=str(exc) if isinstance(exc,Halt) else "",reason=reason)

def screen_allowed(task):
    task.check()
    exe=app(task.h)
    if not exe or exe in PROTECTED:
        raise Halt("此窗口不开放给云端，请手动操作")

def inspect_action(a,chat=False):
    if type(a)!=dict or not isinstance(a.get("op"),str) or a["op"] not in KINDS:
        raise InvalidTool("模型动作格式无效")
    op=a["op"]
    if op in ("done","pause","wait"):return
    if a.get("risk")!="low":
        raise Halt("操作需要你接手")
    if chat:
        if op=="key" and a.get("key") not in CHAT_KEYS:raise Halt("聊天窗口仅支持导航键")
        if op=="type" and a.get("field") not in ("search","draft"):
            raise Halt("只允许搜索框或消息草稿")
        if op=="click" and a.get("field") not in ("contact","navigation"):
            raise InvalidTool("请指明会话或列表导航控件")
    if op=="drag":
        if not all(type(a.get(k)) is int and 0<=a[k]<=1000 for k in ("x2","y2")):
            raise InvalidTool("拖动终点不明确")
    if op=="scroll" and (type(a.get("ticks",3)) is not int or not 1<=a.get("ticks",3)<=12):
        raise Halt("滚动幅度不明确")
    if op in ("click","scroll","drag") or (chat and op=="type"):
        if not all(type(a.get(k)) is int and 0<=a[k]<=1000 for k in ("x","y")):
            raise InvalidTool("模型坐标无效")
    label=a.get("label")
    if not isinstance(label,str) or not label.strip() or len(label)>100:
        raise InvalidTool("操作对象不明确")
    # Return still has its own context gate in agent.action (search / Excel only).
    edit_return=op=="key" and a.get("key")=="enter" and label.strip() in ("确认输入","确认编辑","回车确认","确认单元格输入","确认单元格编辑","提交搜索")
    search_return=op=="key" and a.get("key")=="enter" and "搜索" in label and not RISK.search(label.replace("提交",""))
    if RISK.search(label) and not (edit_return or search_return):raise Halt("敏感操作，已停下等你接手")
    if op=="scroll" and a.get("direction") not in ["up","down"]:
        raise InvalidTool("滚动方向无效")
    if op=="key" and (not isinstance(a.get("key"),str) or a["key"] not in KEYS):
        raise Halt("组合键不在允许范围")
    if op=="type":
        text=a.get("text")
        if not isinstance(text,str) or not 1<=len(text)<=400 or not text.isprintable() or re.search(
            r"(?:javascript|data|file|powershell|vbscript|shell|ms-settings):|^(?:cmd|powershell|pwsh)\b",text,re.I):
            raise Halt("只允许输入一段普通文本")

def check_control(name):
    if RISK.search(name):
        raise Halt("实际控件涉及敏感操作，已暂停")

"""Local shortcuts and natural-language task dispatch."""
import re, subprocess, time, winreg
from pathlib import Path
from storage import cloud_key
import numpy as np
from desktop import (Task,Halt,app,physical,front,windows,bridge,keys,qq_find,
                     hit,click,operate,gui,area,U)
import gateway
import programs

BROWSERS=("chrome.exe","msedge.exe","slbrowser.exe","firefox.exe")
PPT=("powerpnt.exe",)
QQ=("qq.exe",)
WECHAT=("weixin.exe","wechat.exe")
CHAT=QQ+WECHAT
PROGRAMS={"Excel":("excel.exe",),"Word":("winword.exe",),"QQ":QQ,"微信":WECHAT, "浏览器":BROWSERS, "Chrome":("chrome.exe",), "Edge":("msedge.exe",),
          "PPT":PPT,"记事本":("notepad.exe",)}
ALIAS={"excel":"Excel","word":"Word","qq":"QQ","微信":"微信","ppt":"PPT","powerpoint":"PPT","幻灯片":"PPT","chrome":"Chrome",
       "谷歌浏览器":"Chrome","edge":"Edge","浏览器":"浏览器","记事本":"记事本","演示文稿":"PPT"}
SHORT={
 "新建标签页": (BROWSERS,[17,84]), "下一个标签页":(BROWSERS,[17,9]),
 "上一个标签页":(BROWSERS,[17,16,9]), "地址栏":(BROWSERS,[17,76]),
 "后退":(BROWSERS,[18,37]),"前进":(BROWSERS,[18,39]),"刷新":(BROWSERS,[116]),
 "放大":(BROWSERS,[17,187]),"缩小":(BROWSERS,[17,189]),"恢复缩放":(BROWSERS,[17,48]),
 "下一页": (PPT+BROWSERS,[34]), "上一页": (PPT+BROWSERS,[33]),
 "第一页": (PPT,[36]),"最后一页": (PPT,[35]),
 "从当前页放映":(PPT,[16,116]),"开始放映":(PPT,[116]), "结束放映":(PPT,[27]),
 "查找": (PPT+BROWSERS+("notepad.exe",),[17,70]),
}
SYN={"新标签页":"新建标签页","新建标签":"新建标签页","打开新标签页":"新建标签页","聚焦地址栏":"地址栏",
     "切换到下一个标签页":"下一个标签页","下一张":"下一页","上一张":"上一页","下翻一页":"下一页",
     "下一个标签":"下一个标签页","上一个标签":"上一个标签页","返回":"后退","搜索框":"搜索",
     "点搜索框":"搜索","点击搜索框":"搜索","打开搜索框":"搜索","打开联系人":"联系人","打开消息":"消息"}


def executable(name):
    home=Path.home()
    candidates={"Excel":[],"Word":[],"微信":[],"QQ":[r"C:\Program Files\Tencent\QQNT\QQ.exe"],
       "Chrome":[home/r"AppData\Local\Google\Chrome\Application\chrome.exe",r"C:\Program Files\Google\Chrome\Application\chrome.exe"],
       "Edge":[r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
       "PPT":[r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE"],
       "记事本":[r"C:\Windows\System32\notepad.exe"]}
    if name=="浏览器":
        return executable("Chrome") or executable("Edge")
    for root in [winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE]:
        try:
            with winreg.OpenKey(root,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"+"\\"+PROGRAMS[name][0]) as k:
                candidates[name].insert(0,winreg.QueryValueEx(k,None)[0].strip('"'))
        except OSError: pass
    return next((str(p) for p in candidates[name] if Path(p).is_file()),None)

def activate(task,name,launch=True):
    task.status("正在切换到 "+name)
    valid=PROGRAMS[name]
    match=programs.find_window(name,valid)
    if match and app(match[0]) in valid:
        programs.restore_window(task,match)
        return "已切换到 "+name
    matches=windows(valid)
    if not matches and launch:
        task.check(False)
        path=executable(name)
        if not path:return programs.launch(task,name)
        task.status("正在启动 "+name)
        subprocess.Popen([path],cwd=str(Path(path).parent))
        deadline=time.monotonic()+6
        while time.monotonic()<deadline:
            task.check(False)
            matches=windows(valid)
            if matches: break
            time.sleep(.08)
    if not matches: raise Halt(name+" 没有可见窗口")
    restored=gui.IsIconic(matches[0])
    task.focus(matches[0])
    if restored: time.sleep(.19)
    if app(front()) not in valid: raise Halt("窗口尚未就绪")
    return "已切换到 "+name

def parse(s):
    s=re.sub(r"^(请帮我|帮我|请|麻烦)","",s.strip()).strip().strip("。！")
    prefix=re.match(r"^(?:在)?(chrome|edge|浏览器|谷歌浏览器|qq|微信|ppt|powerpoint)(?:里|中)?[：:\s，,]*(.+)",s,re.I)
    target=None
    if prefix: target=ALIAS[prefix[1].lower()];s=prefix[2].strip()
    s=re.sub(r"\s+","",s) if not re.search(r'[a-zA-Z]',s) else s
    return target,SYN.get(s,s)

START=re.compile(r"(?:请|帮我|请帮我)?\s*(?:打开|启动|切换到|切到)?\s*(Excel|Word|QQ|微信|PPT|PowerPoint|浏览器|Chrome|谷歌浏览器|Edge|记事本)",re.I)
NAMED=re.compile(r"(鼠标点击|点击|点按|指向|定位|点)\s*(.+)")

# These are explicit UI controls, not guesses about the user's intent.
CONTROLS={
    "settings":("设置","工作台","仪表盘","配置密钥","更换密钥"),
    "sessions":("日志","会话日志","切换对话","切换会话","选择会话","/resume"),
    "journal":("记忆","本地记忆","会话记忆"), "new":("新对话","新会话","新建会话","新建对话","清空上下文","/new"),
    "events":("记录","操作记录","历史"), "help":("帮助","help","?","？",""),
}
CONTROL_BY_NAME={label:key for key,labels in CONTROLS.items() for label in labels}
RESUME=re.compile(r"(?:(?:/resume\b|继续|切换对话|切换会话)\s*#?|#)([a-f0-9]{4})",re.I)

def session_control(text):
    tag=RESUME.fullmatch(text)
    if tag:return "resume",tag[1].upper()
    name=text.casefold()
    if re.match(r"^/(?:resume|new)(?:\s|#)",name):return "usage",None
    return CONTROL_BY_NAME.get(name),None

PREFIXES={"本地":"direct","问屏":"screen","问屏幕":"screen","单问":"screen",
          "快速问":"screen","深入问":"screen","看图":"point"}

def examples():
    return ("问屏 这道题怎么算？    ·    先翻到下一页再讲解    ·    "+CONTROLS["new"][0],
            "在微信搜索框输入测试    ·    连续翻译这个网页",
            "工作台   ·   /new 新对话   ·   /resume 切换会话   ·   #会话编号")


def task_tools():
    import toolkit
    return toolkit.catalog([*SHORT,*QQ_MASKS_NAMES],PROGRAMS)


def route(text):
    text=text.strip()
    for prefix in sorted(PREFIXES,key=len,reverse=True):
        if not text.startswith(prefix):continue
        tail=text[len(prefix):]
        if prefix in ("本地","看图") and tail and tail[0] not in " ：:\n\t":continue
        rest=tail.lstrip(" ：:")
        mode=PREFIXES[prefix]
        if mode=="direct":
            rest=re.sub(r"^(?:请帮我|帮我|请)?翻(?:到)?","",rest)
        if prefix in ("单问","快速问","深入问"):rest=text
        if mode=="screen" and not rest:rest="请概括当前屏幕的主要内容"
        return mode,None,rest
    return "plan",None,text


def perform(task,text,approved=False):
    physical()
    kind,_,goal=route(text)
    gateway.begin(task,kind)
    try:
        task.check(False)
        if not goal or len(text)>1200:raise Halt("请输入完整任务，最多 1200 字")
        if kind=="direct":
            task.step=1
            result=direct(task,goal)
            gateway.log(task,"已执行",elapsed_ms=round((time.monotonic()-task.t0)*1000))
            return result
        if not approved:raise Halt("云端任务需要先确认")
        key=cloud_key()
        if not key:raise Halt("未找到 DeepSeek 配置")
        if kind=="screen":
            from screen import respond
            return respond(task,goal,key)
        if getattr(task,"origin",None) and front() not in (task.h,task.origin):
            raise Halt("窗口已切换，已停下")
        task.focus()
        if kind=="point":
            from agent import run
            return run(task,goal,key,point_only=True)
        from planner import run
        return run(task,goal,key)
    except Exception as exc:
        gateway.stop(task,exc)
        raise

def direct(task,text):
    start=START.fullmatch(text)
    if start:return activate(task,ALIAS[start[1].lower()])
    target,s=parse(text)
    return shortcut(task,s,target,NAMED.fullmatch(s))


def shortcut(task,s,target=None,named=None):
    if s not in SHORT and s not in QQ_MASKS_NAMES and not named:
        raise Halt("没有匹配的本地操作")
    gateway.log(task,"建议",op="point" if named and named[1] in ("指向","定位") else
                "click" if named else s[:22])
    if target:
        if app(task.h) in PROGRAMS[target] and not gui.IsIconic(task.h): task.focus()
        else: activate(task,target,False)
    else: task.focus()
    task.check()
    exe=app(task.h)
    if s in SHORT:
        if exe not in SHORT[s][0]: raise Halt("请先打开对应应用")
        task.status("执行 · "+s)
        keys(task,*SHORT[s][1])
        return "已发出 · "+s
    name=(named[2].strip() if named else s)
    point=named and named[1] in ("指向","定位")
    task.status("正在定位 · "+name[:18])
    if exe in QQ and name in QQ_MASKS_NAMES:
        name="搜索" if name=="搜索框" else name
        try:
            x,y=qq_find(task,name)
        except Halt:
            task.check()
            time.sleep(.15)
            try:
                x,y=qq_find(task,name)
            except Halt:
                task.check()
                raise gateway.NeedVision("QQ 模板未命中，等待视觉确认")
        hit(task,x,y)
        if point:
            U.SetCursorPos(x,y)
            return "已指向 · "+name
        click(task,x,y,lambda:qq_find(task,name)==(x,y))
        if name in ("联系人","消息"):
            for _ in range(6):
                time.sleep(.03)
                task.check()
                px=area(x,y,17).astype(int)
                if np.mean(px[:,:,2]-px[:,:,0]>80)>.14:
                    return "QQ 已切到"+name
        return "已点击 QQ · "+name
    if not named: raise Halt("请在 QQ 中使用")
    gateway.check_control(name)
    info=bridge.ask(task,"find",name=name)
    if not info["items"] and exe in BROWSERS:
        time.sleep(.16)  # Chromium may be publishing the accessibility tree on first use.
        info=bridge.ask(task,"find",name=name)
    if not info["items"]: raise gateway.NeedVision("没找到控件，等待视觉确认")
    if len(info["items"])!=1: raise Halt("存在同名控件，未点击")
    return operate(task,info["items"][0],named[1]=="鼠标点击",point)

QQ_MASKS_NAMES=("消息","联系人","搜索","搜索框")

"""Task-level input, goal changes and dispatch pacing. No desktop content on disk."""
import time, json
import toolkit
from collections import deque
import requests
from desktop import Task, Halt, front, app, gui
from gateway import log

def classify(key,current,note,task=None):
    from session import history_messages
    from commands import PROGRAMS
    tools=toolkit.updates(PROGRAMS)
    messages=[dict(role="system",content="只判断用户补充与原操作任务的关系，不能代用户授权或执行。"),
              *history_messages(task),dict(role="user",content=json.dumps({"current":current,"update":note},ensure_ascii=False))]
    with requests.Session() as http:
        http.trust_env=False
        http.headers.update(Authorization="Bearer "+key)
        calls=toolkit.request(http,messages,tools,tokens=100)
    if len(calls)!=1:return "ask",None
    target=calls[0].args.get("target")
    return calls[0].tool.name,None if target=="当前窗口" else target

def consult(task,message):
    from agent import Stream
    if not hasattr(task,"inquire"):raise Halt(message)
    with Stream(task) as stream:
        return task.inquire(message,None,(stream.read(),stream.box))

def switch(task,name):
    from commands import PROGRAMS,activate
    if not name or app(task.h) in PROGRAMS[name]:return
    answer=consult(task,"要切换到 "+name+"，将它的窗口截图和新任务发给 DeepSeek 继续操作吗？输入「是」继续。")
    if answer.strip() not in ("是","确认","同意","可以","是的","好"):raise Halt("未切换窗口")
    task.check()
    activate(task,name)
    if app(task.h) not in PROGRAMS[name]:raise Halt("目标窗口还没有准备好")
    task.trace=[]
    task.popup_point=None
    log(task,"切换应用",target=name)

def pace(task):
    delay=getattr(task,"step_interval",0)
    if not isinstance(delay,(float,int)) or delay<=0:return
    until=getattr(task,"last_action",task.t0)+delay
    while time.monotonic()<until:
        task.check()
        task.abort.wait(max(0,min(.045,until-time.monotonic())))
    task.check()
    task.last_action=time.monotonic()

def execute(task,goal,key,runner):
    if not isinstance(task,Task):return runner(task,goal,key)
    task.trace=[]
    queued=deque()
    results=[]
    task.popup_point=None
    while True:
        task.check(False)
        if task.editing.is_set():
            task.abort.wait(.045)
            continue
        if not task.updates.empty():
            note=task.updates.get_nowait()
            if not note:continue
            task.status("正在理解补充指令")
            mode,target=classify(key,goal,note,task)
            if hasattr(task,"dialogue"):task.dialogue.append("追加指令："+note)
            task.check(False)
            if mode=="ask":
                choice=consult(task,"这条补充是修改当前任务，还是完成后再做？输入「修改」或「排队」。")
                if choice not in ("修改","排队"):raise Halt("没有改变原任务")
                mode="queue" if choice=="排队" else "modify"
            log(task,"补充指令",route=mode,length=len(note))
            if mode=="queue":
                queued.append((note,target))
                task.status("已排队 · "+str(len(queued))+" 项")
            else:
                switch(task,target)
                goal+="\n用户修正（优先于之前的要求）："+note
                task.status("已更新当前任务")
            continue
        try:
            result=runner(task,goal,key)
            task.check()
        except Halt as exc:
            if task.abort.is_set():raise
            reason=str(exc)
            if exc.status=="user_took_over":
                # Let a pointer moving towards the island arrive before ending the task.
                end=time.monotonic()+.85
                while time.monotonic()<end and task.updates.empty() and not task.editing.is_set():
                    if task.abort.wait(.025):raise
            if task.editing.is_set() or not task.updates.empty():continue
            if (front()==task.h and hasattr(task,"inquire") and
                exc.status in ("uncertain","stale","invalid_call")):
                note=consult(task,reason+"。我先停在这里。请告诉我要找的位置或换一种操作方式。")
                if not note or note in ("停止","取消","结束"):raise Halt("已停止")
                goal+="\n刚才的尝试遇到："+reason+"。用户补充："+note
                for event in task.trace:event["before_update"]=True
                continue
            raise
        results.append(result)
        task.reply_text="\n".join(results)
        if not queued:return "\n".join(results)
        note,target=queued.popleft()
        switch(task,target)
        goal="上一项已结束，前置条件已经满足。现在只做排队的下一项，不要重做上一项。用户原话："+note
        task.trace=[]
        task.popup_point=None
        task.status("执行下一项 · 还有 "+str(len(queued))+" 项")

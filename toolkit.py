"""In-process DeepSeek tools. Only validated calls may reach a Windows handler."""
from dataclasses import dataclass
import json
import requests

from desktop import Halt, InvalidTool
from gateway import KEYS, CHAT_KEYS

ENDPOINT = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"


def string(description, values=None, limit=1200):
    spec = dict(type="string", description=description, minLength=1, maxLength=limit)
    if values is not None:
        spec["enum"] = list(values)
    return spec


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: dict
    optional: tuple = ()
    mode: str = ""

    def declaration(self):
        schema = dict(type="object", properties=self.params, additionalProperties=False,
                      required=[k for k in self.params if k not in self.optional])
        return dict(type="function", function=dict(name=self.name, description=self.description,
                                                   parameters=schema))

    def validate(self, args):
        if type(args) is not dict or args.keys()-self.params.keys() or set(self.params)-set(self.optional)-args.keys():
            raise ValueError("unknown argument")
        for k, spec in self.params.items():
            if k not in args and k in self.optional:
                continue
            v = args[k]
            if type(v) is not {"integer":int,"string":str,"boolean":bool}[spec["type"]]:
                raise ValueError("wrong type")
            if "enum" in spec and v not in spec["enum"]:
                raise ValueError("unknown option")
            if type(v) is int and not spec["minimum"] <= v <= spec["maximum"]:
                raise ValueError("out of range")
            if type(v) is str and (not v.strip() or len(v)>spec["maxLength"] or "\0" in v):
                raise ValueError("invalid text")


def catalog(shortcuts, apps):
    target = string("仅指定用户要求的应用，否则填当前窗口", ["当前窗口", *apps])
    more = dict(type="boolean",description="只在本步骤结束后仍有其他任务需要继续时填 true")
    goal = string("当前一步的目标，保留原文中的限制、人名、输入文字和大小写")
    return [
        Tool("answer_screen","只读主屏，讲解课件、识图、定位标注或编号。默认仅回答。",
             dict(question=goal,more=more),("more",),"screen"),
        Tool("answer_text","不需要看屏幕的知识问答或追问，不操作电脑。",dict(question=goal),mode="text"),
        Tool("open_app","按应用名查找窗口、恢复或启动。只用于明确打开、切换应用。",
             dict(name=string("应用名，不含命令、参数或路径",limit=72),more=more),("more",),"launch"),
        Tool("perform_action","在指定应用执行一个快捷动作，如 PPT 翻页。仅适用于列表中的操作。",
             dict(target=target,action=string("快捷动作",shortcuts),more=more),("more",),"direct"),
        Tool("point_at","仅在目标窗口移动指针指向控件，绝不点击。",dict(target=target,goal=goal),mode="point"),
        Tool("operate_window","在目标窗口内观察并用键鼠完成目标。包括打开浏览器搜索、聊天草稿等。",
             dict(target=target,goal=goal,more=more),("more",),"agent"),
        Tool("start_translation","用户明确要求连续、滚动翻译时启用，离开即停止。",
             dict(target=string("浏览器",["浏览器","Chrome","Edge","当前窗口"]),goal=goal),mode="translate"),
        Tool("ask_user","缺少必要信息时，通过屏幕询问。",dict(question=goal),mode="ask"),
        Tool("finish_task","已有执行结果且目标已达成时结束，不能虚构成功。",
             dict(result=string("简明说明实际结果")),mode="result"),
    ]


def updates(apps):
    target=string("只有用户明确点名切换应用才选其他项，引用或搜索词不算",["当前窗口",*apps])
    return [Tool("modify","调整当前目标或更改要求",dict(target=target)),
            Tool("queue","完成当前任务后再做的独立操作",dict(target=target)),
            Tool("ask","不确定是修改还是排队",{})]


def actions(chat=False, point=False):
    xy = {k:dict(type="integer", minimum=0, maximum=1000) for k in ("x","y")}
    safe = dict(label=string("目标可见文字或图形描述",limit=100),risk=string("仅无敏感影响时可操作",["low"]))
    pause = Tool("pause","停止，说明需要人工接手的原因",dict(result=string("原因")))
    if point:
        return [Tool("point","定位控件并移动指针，不点击",dict(**xy,**safe)),pause]
    click = dict(**xy,**safe)
    typing = dict(text=string("单行输入内容",limit=400),**safe)
    if chat:
        click["field"] = string("会话或导航",["contact","navigation"])
        typing.update(xy,field=string("仅搜索或草稿",["search","draft"]),recipient=string("草稿会话标题"))
    else:
        typing["field"] = string("Excel 空白单元格使用 cell",["cell"])
    typing["empty"] = dict(type="boolean",description="确认草稿区或单元格为空")
    ask = dict(question=string("询问用户"),**click)
    return [
        Tool("click","点击窗口中的单个可见目标",click),
        Tool("type","输入普通文字，不发送",typing,("empty","recipient") if chat else ("field","empty")),
        Tool("key","按一次允许的按键",dict(key=string("按键",CHAT_KEYS if chat else KEYS),**safe)),
        Tool("scroll","滚动光标所在列表",dict(**xy,**safe,direction=string("方向",["up","down"]),
                                             ticks=dict(type="integer",minimum=1,maximum=12)),("ticks",)),
        Tool("drag","从 x,y 拖到 x2,y2",dict(**xy,**safe,x2=xy["x"],y2=xy["y"])),
        Tool("wait","等待画面稳定后复查",{}),
        Tool("ask","询问用户。若要确认后点击，同时给出完整候选目标参数",ask,tuple(click)),
        Tool("done","确认已经完成，说明画面依据",dict(result=string("结果"))),
        pause,
    ]


@dataclass(frozen=True)
class Call:
    tool: Tool
    args: dict
    identifier: str

    def feedback(self,status,**data):
        call = dict(id=self.identifier,type="function",function=dict(
            name=self.tool.name,arguments=json.dumps(self.args,ensure_ascii=False)))
        return [dict(role="assistant",content=None,tool_calls=[call]),
                dict(role="tool",tool_call_id=self.identifier,
                     content=json.dumps(dict(status=status,**data),ensure_ascii=False))]


def request(http, messages, tools, *, tokens=900):
    """No action defaults and no replay on a failed request."""
    allowed = {t.name:t for t in tools}
    body = dict(model=MODEL,messages=messages,tools=[t.declaration() for t in tools],
                temperature=0,max_tokens=tokens,thinking={"type":"disabled"},tool_choice="required")
    try:
        res = http.post(ENDPOINT,json=body,timeout=(5,24),allow_redirects=False)
        if res.status_code!=200:
            raise Halt("DeepSeek 请求失败 · "+str(res.status_code))
        choice = res.json()["choices"][0]
        raw = choice["message"]["tool_calls"]
        if not isinstance(raw,list) or not raw or choice.get("finish_reason")=="length":
            raise ValueError("incomplete call")
        calls=[]
        for item in raw:
            fn = item["function"]
            spec = allowed[fn["name"]]
            args = json.loads(fn["arguments"])
            spec.validate(args)
            ident = item["id"]
            if item.get("type")!="function" or not isinstance(ident,str) or not ident or any(c.identifier==ident for c in calls):
                raise ValueError("invalid call")
            calls.append(Call(spec,args,ident))
        return calls
    except requests.RequestException:
        raise Halt("网络请求失败，没有重发动作") from None
    except (KeyError,IndexError,TypeError,ValueError,AttributeError):
        raise InvalidTool("工具调用格式无效，未执行") from None

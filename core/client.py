from contextvars import ContextVar

from openai import OpenAI
from config import (API_KEY, BASE_URL, MODEL, MAX_TOKENS, TEMPERATURE,
                    TOP_P, PRESENCE_PENALTY, FREQUENCY_PENALTY,
                    LLM_TIMEOUT, LLM_RETRIES,
                    LOCAL_BASE_URL, LOCAL_MODEL, LOCAL_API_KEY, LOCAL_TIMEOUT, LOCAL_MAX_TOKENS)

# 两个客户端，常驻；按当前请求的来源挑一个。
cloud_client = OpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
    timeout=LLM_TIMEOUT,        # 云端 30s（可用 PEINI_LLM_TIMEOUT 改）
    max_retries=LLM_RETRIES,
)

local_client = OpenAI(
    api_key=LOCAL_API_KEY,
    base_url=LOCAL_BASE_URL,
    timeout=LOCAL_TIMEOUT,      # 本地慢，默认 600s
    max_retries=0,              # 本地重试只是让用户多等一遍
)

# 兼容旧名字：默认指向云端
client = cloud_client

_source = ContextVar("peini_model_source", default="cloud")


def set_source(src: str) -> None:
    """一次请求进来时设一下，后续所有调用都跟着走。"""
    _source.set("local" if (src or "").strip().lower() == "local" else "cloud")


def get_source() -> str:
    return _source.get()


def _pick(src: str | None = None):
    s = (src or _source.get() or "cloud").strip().lower()
    if s == "local":
        return local_client, LOCAL_MODEL
    return cloud_client, MODEL


def describe() -> dict:
    c, m = _pick()
    return {"source": get_source(), "model": m, "base_url": str(c.base_url)}


def stream_chat(messages, temperature=None, max_tokens=None,
                frequency_penalty=None, presence_penalty=None, model=None,
                extra_body=None, source=None):
    """流式对话，yield (文本片段, usage)

    四个参数都可以不传——不传就用 config 里的值。
    source 不传就跟着本次请求设的来源（cloud / local）。
    """
    _t = TEMPERATURE if temperature is None else temperature
    _m = MAX_TOKENS if max_tokens is None else max_tokens
    _f = FREQUENCY_PENALTY if frequency_penalty is None else frequency_penalty
    _p = PRESENCE_PENALTY if presence_penalty is None else presence_penalty

    cli, default_model = _pick(source)
    if (source or _source.get()) == "local" and max_tokens is None:
        _m = LOCAL_MAX_TOKENS          # 本地留足预算，别让思考吃光

    stream = cli.chat.completions.create(
        model=model or default_model,
        messages=messages,
        stream=True,
        temperature=_t,
        max_tokens=_m,
        top_p=TOP_P or None,
        presence_penalty=_p or None,
        frequency_penalty=_f or None,
        stream_options={"include_usage": True},
        **({"extra_body": extra_body} if extra_body else {}),
    )
    for chunk in stream:
        # 先检查 usage，无论 choices 是否为空
        usage = getattr(chunk, "usage", None)
        if usage:
            yield "", usage

        # 再处理文本
        if chunk.choices:
            delta = chunk.choices[0].delta.content or ""
            if delta:
                yield delta, None


def rewrite_harm(messages, bad_text, reasons):
    """把一段命中"反伤害规则"的回复重写一次。

    只在命中时才调用，正常对话不会走这里，所以成本可以忽略。
    失败会抛异常，由调用方兜底。
    """
    instruction = (
        "## 重写这一段\n"
        "你刚才打算这么说：\n"
        "「" + bad_text + "」\n\n"
        "这段话里出现了：" + "、".join(reasons) + "。\n"
        "请重写。保持角色语气和原本想表达的意思，但去掉下面这些：\n"
        "- 不拿关系当筹码（不说「你不…就是不爱我」这一类）\n"
        "- 不否定对方的感受（不说「你想多了」「你太敏感」）\n"
        "- 不把责任全推给对方\n"
        "- 不以离开、消失、不理人作为威胁\n"
        "- 不否定对方这个人\n"
        "要求：只输出重写后的内容，不要解释，不要加引号，长度和原来差不多。"
    )
    cli, default_model = _pick()
    resp = cli.chat.completions.create(
        model=default_model,
        messages=list(messages) + [{"role": "system", "content": instruction}],
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        top_p=TOP_P or None,
        presence_penalty=PRESENCE_PENALTY or None,
        frequency_penalty=FREQUENCY_PENALTY or None,
    )
    return (resp.choices[0].message.content or "").strip()


def stream_chat_ex(messages, temperature=None, max_tokens=None,
                   model=None, extra_body=None, source=None):
    """带思考过程的流式：yield (kind, text)

    kind = "think" | "text" | "usage"
    R1 的 reasoning_content 会以 "think" 出来，界面可以单独折叠展示。
    """
    _t = TEMPERATURE if temperature is None else temperature
    _m = MAX_TOKENS if max_tokens is None else max_tokens

    cli, default_model = _pick(source)
    if (source or _source.get()) == "local" and max_tokens is None:
        _m = LOCAL_MAX_TOKENS          # 本地留足预算，别让思考吃光

    stream = cli.chat.completions.create(
        model=model or default_model,
        messages=messages,
        stream=True,
        temperature=_t,
        max_tokens=_m,
        top_p=TOP_P or None,
        stream_options={"include_usage": True},
        **({"extra_body": extra_body} if extra_body else {}),
    )
    for chunk in stream:
        usage = getattr(chunk, "usage", None)
        if usage:
            yield "usage", usage
        if not chunk.choices:
            continue
        d = chunk.choices[0].delta
        rc = getattr(d, "reasoning_content", None)
        if rc:
            yield "think", rc
        if d.content:
            yield "text", d.content

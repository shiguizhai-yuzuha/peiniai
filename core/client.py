from contextvars import ContextVar

from openai import OpenAI
try:
    from config import (API_KEY, BASE_URL, MODEL, MAX_TOKENS, TEMPERATURE,
                        TOP_P, PRESENCE_PENALTY, FREQUENCY_PENALTY,
                        LLM_TIMEOUT, LLM_RETRIES,
                        LOCAL_BASE_URL, LOCAL_MODEL, LOCAL_API_KEY, LOCAL_TIMEOUT, LOCAL_MAX_TOKENS, LOCAL_REPEAT_PENALTY,
                        CODEX_BASE, CODEX_KEY, CODEX_MODEL, CODEX_TIMEOUT)
except ImportError:
    # 老版本 config 可能没有这些名字，逐个兜底，别让整个服务起不来
    import config as _cfg

    def _c(name, default=None):
        return getattr(_cfg, name, default)

    API_KEY = _c("API_KEY", "")
    BASE_URL = _c("BASE_URL", "https://api.deepseek.com")
    MODEL = _c("MODEL", "deepseek-chat")
    MAX_TOKENS = _c("MAX_TOKENS", 300)
    TEMPERATURE = _c("TEMPERATURE", 1.0)
    TOP_P = _c("TOP_P", 1.0)
    PRESENCE_PENALTY = _c("PRESENCE_PENALTY", 0.0)
    FREQUENCY_PENALTY = _c("FREQUENCY_PENALTY", 0.0)
    LLM_TIMEOUT = _c("LLM_TIMEOUT", 60)
    LLM_RETRIES = _c("LLM_RETRIES", 2)
    LOCAL_BASE_URL = _c("LOCAL_BASE_URL", "http://127.0.0.1:11434/v1")
    LOCAL_MODEL = _c("LOCAL_MODEL", "qwen2.5:7b")
    LOCAL_API_KEY = _c("LOCAL_API_KEY", "ollama")
    LOCAL_TIMEOUT = _c("LOCAL_TIMEOUT", 600)
    LOCAL_MAX_TOKENS = _c("LOCAL_MAX_TOKENS", 200)
    LOCAL_REPEAT_PENALTY = _c("LOCAL_REPEAT_PENALTY", 1.1)
    CODEX_BASE = _c("CODEX_BASE", "https://qingapi.top/v1")
    CODEX_KEY = _c("CODEX_KEY", "")
    CODEX_MODEL = _c("CODEX_MODEL", "gpt-6.2-astra")
    CODEX_TIMEOUT = _c("CODEX_TIMEOUT", 600)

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

# Codex 中转（OpenAI 兼容）：只在配了 key 时可用
codex_client = None
if CODEX_KEY:
    codex_client = OpenAI(
        api_key=CODEX_KEY,
        base_url=CODEX_BASE,
        timeout=CODEX_TIMEOUT,
        max_retries=1,
    )

# 兼容旧名字：默认指向云端
client = cloud_client

_source = ContextVar("peini_model_source", default="cloud")


def set_source(src: str) -> None:
    """一次请求进来时设一下，后续所有调用都跟着走。

    取值：cloud / local / local:<模型名>
    """
    raw = (src or "").strip()
    low = raw.lower()
    if low == "codex" and codex_client is not None:
        _source.set("codex")
    elif low == "local" or low.startswith("local:"):
        _source.set(raw if low.startswith("local:") else "local")
    else:
        _source.set("cloud")


def get_source() -> str:
    return _source.get()


def _pick(src: str | None = None):
    """返回 (客户端, 模型名)。src 支持 local:<模型名>。"""
    s = (src or _source.get() or "cloud").strip()
    low = s.lower()
    if low == "codex" and codex_client is not None:
        return codex_client, CODEX_MODEL
    if low == "local":
        return local_client, LOCAL_MODEL
    if low.startswith("local:"):
        name = s.split(":", 1)[1].strip()
        return local_client, (name or LOCAL_MODEL)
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
    _is_local = str(source or _source.get()).lower().startswith("local")
    if _is_local and max_tokens is None:
        _m = LOCAL_MAX_TOKENS          # 本地别让思考/复读吃光
    if _is_local and not extra_body:
        extra_body = {"repeat_penalty": LOCAL_REPEAT_PENALTY}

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
    _is_local = str(source or _source.get()).lower().startswith("local")
    if _is_local and max_tokens is None:
        _m = LOCAL_MAX_TOKENS          # 本地别让思考/复读吃光
    if _is_local and not extra_body:
        extra_body = {"repeat_penalty": LOCAL_REPEAT_PENALTY}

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

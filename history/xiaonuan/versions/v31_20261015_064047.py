import uuid
import traceback
import base64
import os
import time
import threading

import gradio as gr
from config import (
    PERSONAS, DEFAULT_PERSONA,
    CHARACTER_BACKGROUNDS, LOGIN_BACKGROUND,
)
from db.models import init_db
from db import repository as repo
from core.auth import validate_username, validate_password
from core import relationship
from services.chat import handle_message, split_chunks

init_db()

INPUT_WAIT_SECONDS = 5

_input_buffers = {}
_input_lock = threading.Lock()


# ============ 背景 ============

def _img_to_b64(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def get_bg_style(persona=None, is_login=False):
    """返回背景 <style> 标签。找不到图就用默认 bg.jpg。"""
    img_path = None

    # 1) 登录页
    if is_login and os.path.exists(LOGIN_BACKGROUND):
        img_path = LOGIN_BACKGROUND

    # 2) 角色背景
    if not img_path and persona and persona in CHARACTER_BACKGROUNDS:
        candidate = CHARACTER_BACKGROUNDS[persona]
        if os.path.exists(candidate):
            img_path = candidate

    # 3) 回退到默认
    if not img_path and os.path.exists("static/bg.jpg"):
        img_path = "static/bg.jpg"

    b64 = _img_to_b64(img_path)
    if not b64:
        return ""

    return f"""
    <style>
    .gradio-container, gradio-app, body {{
        background-image: url('data:image/jpeg;base64,{b64}') !important;
        background-size: cover !important;
        background-position: center !important;
        background-attachment: fixed !important;
    }}
    </style>
    """


def get_static_css():
    """不随角色变化的静态样式（原 get_bg_css 去掉背景部分）"""
    return """
    :root, .gradio-container {
        --bg: transparent !important;
        --background-fill-primary: transparent !important;
        --background-fill-secondary: transparent !important;
        --block-background-fill: transparent !important;
        --input-background-fill: transparent !important;
        --body-background-fill: transparent !important;
        --panel-background-fill: transparent !important;
        --border-color-primary: transparent !important;
        --border-color-accent: transparent !important;
        --block-border-color: transparent !important;
        --block-radius: 0 !important;
        --block-shadow: none !important;
    }

    .gradio-container .gr-group,
    .gradio-container .gr-box,
    .gradio-container .gr-form,
    .gradio-container .gr-panel,
    .gradio-container .gr-block,
    .gradio-container .block,
    .gradio-container .form,
    .gradio-container .panel,
    .gradio-container .contain,
    .gradio-container .tabs,
    .gradio-container .tab-nav,
    .gradio-container .tabitem,
    .gradio-container .input-container,
    .gradio-container .textbox-wrapper {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
    }

    #chatbot .message-wrap,
    #chatbot .message-row,
    #chatbot .flex-wrap,
    #chatbot .message-content,
    #chatbot .bubble,
    #chatbot .bubble > div,
    #chatbot .md,
    #chatbot .prose {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
        padding: 0 !important;
        margin: 0 !important;
    }

    #chatbot .message.bot,
    #chatbot msg.bot {
        background-color: #cffafe !important;
        color: #111 !important;
        border: 1px solid #67e8f9 !important;
        border-radius: 14px !important;
        padding: 10px 14px !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.1) !important;
        max-width: 70% !important;
        margin: 4px auto 4px 8px !important;
        align-self: flex-start !important;
        word-break: normal !important;
        overflow-wrap: break-word !important;
        white-space: normal !important;
    }

    #chatbot .message.user,
    #chatbot msg.user {
        background-color: #ffffff !important;
        color: #111 !important;
        border: 1px solid #e5e7eb !important;
        border-radius: 14px !important;
        padding: 10px 14px !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.1) !important;
        max-width: 70% !important;
        margin: 4px 8px 4px auto !important;
        align-self: flex-end !important;
        word-break: normal !important;
        overflow-wrap: break-word !important;
        white-space: normal !important;
    }

    #chatbot .message.bot *,
    #chatbot .message.user * {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
        word-break: normal !important;
        overflow-wrap: break-word !important;
        white-space: normal !important;
    }

    #chatbot .message.bot:has(.message.bot),
    #chatbot .message.user:has(.message.user) {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
        padding: 0 !important;
        margin: 0 !important;
        max-width: 100% !important;
    }

    .gradio-container textarea,
    .gradio-container input[type="text"],
    .gradio-container input[type="password"] {
        background-color: rgba(255, 255, 255, 0.95) !important;
        border: 1px solid #ddd !important;
        border-radius: 10px !important;
        color: #111 !important;
    }

    .gradio-container button.primary {
        background-color: #95ec69 !important;
        color: #111 !important;
        border: none !important;
        border-radius: 10px !important;
    }

    footer { display: none !important; }
    """


CSS = get_static_css()


# ============ 关系渲染 ============

def render_relationship(user_id):
    if not user_id:
        return ""

    user = repo.get_or_create_user(user_id)
    intimacy = user.get("intimacy", 0)
    is_lover = bool(user.get("confessed_at"))

    if is_lover:
        display_intimacy = intimacy
        stage_label = "恋人"
        heart_str = "💕"
    else:
        display_intimacy = min(intimacy, 55)
        if intimacy >= 55:
            stage_label = "暧昧期（等待表白）"
            heart_str = "💗"
        else:
            stage = relationship.get_stage(display_intimacy, False)
            stage_label = relationship.STAGE_NAMES.get(stage, stage)
            hearts = min(5, int(display_intimacy / 12))
            heart_str = "❤️" * hearts + "🤍" * (5 - hearts)

    return (
        f"<div style='font-size:16px;color:#fff'>"
        f"关系：<b>{stage_label}</b> {heart_str}"
        f"<span style='opacity:0.7;font-size:13px'>（{display_intimacy}/100）</span>"
        f"</div>"
    )


def load_history(user_id, persona):
    if not user_id:
        return []
    history = repo.get_recent_messages(user_id, persona, limit=20)
    result = []
    for m in history:
        if m["role"] == "assistant":
            for chunk in split_chunks(m["content"], max_chunks=20):
                result.append({"role": "assistant", "content": chunk})
        else:
            result.append({"role": m["role"], "content": m["content"]})
    return result


# ============ 核心对话 ============

def respond(message, chat_history, user_id, session_id, persona):
    if not user_id:
        yield "", chat_history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": "⚠️ 请先登录"},
        ], gr.update()
        return

    if not message.strip():
        yield "", chat_history, gr.update()
        return

    chat_history = chat_history + [{"role": "user", "content": message}]
    yield "", chat_history, gr.update()

    with _input_lock:
        if user_id not in _input_buffers:
            _input_buffers[user_id] = {"messages": [], "seq": 0, "persona": persona}
        _input_buffers[user_id]["messages"].append(message)
        _input_buffers[user_id]["seq"] += 1
        my_seq = _input_buffers[user_id]["seq"]

    time.sleep(INPUT_WAIT_SECONDS)

    with _input_lock:
        buf = _input_buffers.get(user_id)
        if not buf:
            return
        # 用户在等待期间切换了角色 → 丢弃这次
        if buf.get("persona") != persona:
            print(f"[丢弃] 角色已切换 user={user_id[:8]}", flush=True)
            return
        # 用户又发了新消息 → 让最新的处理
        if buf["seq"] != my_seq:
            return
        msgs = buf["messages"].copy()
        _input_buffers[user_id] = {"messages": [], "seq": 0, "persona": persona}

    combined = "\n".join(msgs)
    print(f"[缓冲] user={user_id[:8]} persona={persona} 合并 {len(msgs)} 条", flush=True)

    try:
        got_any = False
        for chunk, err in handle_message(user_id, session_id, combined, persona):
            got_any = True
            content = chunk or err
            chat_history = chat_history + [{"role": "assistant", "content": content}]
            yield "", chat_history, gr.update(value=render_relationship(user_id))
        if not got_any:
            print(f"[睡眠] 静默处理 user={user_id[:8]}", flush=True)
    except Exception as e:
        print(f"发生异常：{e}")
        traceback.print_exc()
        chat_history = chat_history + [{"role": "assistant", "content": f"⚠️ 出错：{e}"}]
        yield "", chat_history, gr.update()


def clear_chat():
    return [], str(uuid.uuid4())


# ============ 切换角色 ============

def switch_persona(persona, user_id, session_id):
    """切换角色：清缓冲、换历史、换背景、换 session"""
    print(f"[切换] persona={persona} user={user_id[:8] if user_id else 'None'}", flush=True)

    # 清掉旧缓冲区，防止旧角色回复串场
    if user_id:
        with _input_lock:
            _input_buffers.pop(user_id, None)

    history = load_history(user_id, persona) if user_id else []
    new_bg = get_bg_style(persona)
    new_session = str(uuid.uuid4())

    return history, new_bg, new_session


# ============ 登录 / 注册 ============

def do_register(username, password, password2, invite_code):
    if password != password2:
        return None, "两次密码不一致", gr.update(visible=True), gr.update(visible=False), []
    ok, msg = validate_username(username)
    if not ok:
        return None, msg, gr.update(visible=True), gr.update(visible=False), []
    ok, msg = validate_password(password)
    if not ok:
        return None, msg, gr.update(visible=True), gr.update(visible=False), []

    user_id, err = repo.register_user(username, password, invite_code)
    if err:
        return None, err, gr.update(visible=True), gr.update(visible=False), []

    return user_id, f"✅ 注册成功，欢迎 {username}", gr.update(visible=False), gr.update(visible=True), []


def do_login(username, password):
    user_id, err = repo.login_user(username, password)
    if err:
        return (
            None, err,
            gr.update(visible=True), gr.update(visible=False),
            [],
            DEFAULT_PERSONA,
            get_bg_style(is_login=True),
            "",
        )

    history = load_history(user_id, DEFAULT_PERSONA)
    rel_html = render_relationship(user_id)

    return (
        user_id,
        f"✅ 欢迎回来，{username}",
        gr.update(visible=False),
        gr.update(visible=True),
        history,
        DEFAULT_PERSONA,
        get_bg_style(DEFAULT_PERSONA),
        rel_html,
    )


def do_logout():
    return (
        None, "已退出登录",
        gr.update(visible=True),
        gr.update(visible=False),
        [],
        DEFAULT_PERSONA,
        get_bg_style(is_login=True),
        "",
    )


# ============ UI ============

with gr.Blocks(title="流萤", theme=gr.themes.Soft(), css=CSS) as demo:
    user_id_state = gr.State(value=None)
    session_id_state = gr.State(value=str(uuid.uuid4()))
    persona_state = gr.State(value=DEFAULT_PERSONA)

    # 动态背景层（初始为登录页背景）
    bg_layer = gr.HTML(value=get_bg_style(is_login=True), elem_id="bg-layer")

    with gr.Group(visible=True) as login_group:
        gr.Markdown("# 🎭 登录 / 注册")
        with gr.Tab("登录"):
            login_username = gr.Textbox(label="用户名")
            login_password = gr.Textbox(label="密码", type="password")
            login_btn = gr.Button("登录", variant="primary")
        with gr.Tab("注册"):
            reg_username = gr.Textbox(label="用户名")
            reg_password = gr.Textbox(label="密码", type="password")
            reg_password2 = gr.Textbox(label="确认密码", type="password")
            reg_invite = gr.Textbox(label="邀请码")
            reg_btn = gr.Button("注册", variant="primary")
        login_msg = gr.Markdown("")

    with gr.Group(visible=False) as chat_group:
        with gr.Row():
            persona_dropdown = gr.Dropdown(
                choices=list(PERSONAS.keys()),
                value=DEFAULT_PERSONA,
                label="选择角色",
                scale=2,
            )
            logout_btn = gr.Button("退出登录", scale=0)

        relationship_html = gr.HTML("")

        chatbot = gr.Chatbot(
            height=460,
            elem_id="chatbot",
            group_consecutive_messages=False,
        )
        msg = gr.Textbox(placeholder="说点什么...", label="消息")

        with gr.Row():
            send_btn = gr.Button("发送", variant="primary")
            clear_btn = gr.Button("清空")

    # ============ 事件绑定 ============

    login_btn.click(
        do_login,
        [login_username, login_password],
        [user_id_state, login_msg, login_group, chat_group, chatbot,
         persona_state, bg_layer, relationship_html],
    )

    reg_btn.click(
        do_register,
        [reg_username, reg_password, reg_password2, reg_invite],
        [user_id_state, login_msg, login_group, chat_group, chatbot],
    ).then(
        lambda uid: (DEFAULT_PERSONA, get_bg_style(DEFAULT_PERSONA), "") if uid else (DEFAULT_PERSONA, get_bg_style(is_login=True), ""),
        [user_id_state],
        [persona_state, bg_layer, relationship_html],
    )

    logout_btn.click(
        do_logout,
        None,
        [user_id_state, login_msg, login_group, chat_group, chatbot,
         persona_state, bg_layer, relationship_html],
    )

    # 切换角色
    persona_dropdown.change(
        switch_persona,
        [persona_dropdown, user_id_state, session_id_state],
        [chatbot, bg_layer, session_id_state],
    ).then(
        lambda p: p,
        [persona_dropdown],
        [persona_state],
    ).then(
        render_relationship,
        [user_id_state],
        [relationship_html],
    )

    # 发送 / 回车
    msg.submit(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_state],
        [msg, chatbot, relationship_html],
    )
    send_btn.click(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_state],
        [msg, chatbot, relationship_html],
    )
    clear_btn.click(clear_chat, None, [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=None).launch(
        server_name="127.0.0.1",
        server_port=7864,
    )

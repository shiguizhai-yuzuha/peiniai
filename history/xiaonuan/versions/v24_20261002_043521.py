import uuid
import traceback
import base64
import os
import asyncio
import threading

import gradio as gr
from config import PERSONAS, DEFAULT_PERSONA
from db.models import init_db
from db import repository as repo
from core.auth import validate_username, validate_password
from core import relationship
from services.chat import handle_message

init_db()

PERSONA = "流萤"
INPUT_WAIT_SECONDS = 10
ENABLE_INPUT_BUFFER = True

_input_buffers = {}
_input_lock = threading.Lock()


def get_bg_css():
    img_path = "static/bg.jpg"
    if not os.path.exists(img_path):
        print(f"[背景] 未找到 {img_path}")
        return ""
    with open(img_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    print(f"[背景] 已加载 {img_path}")
    return f"""
    .gradio-container, gradio-app, body {{
        background-image: url('data:image/jpeg;base64,{b64}') !important;
        background-size: cover !important;
        background-position: center !important;
        background-attachment: fixed !important;
    }}

    :root, .gradio-container {{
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
    }}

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
    .gradio-container .textbox-wrapper {{
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
    }}

    .chatbot .message-wrap,
    .chatbot .message-row,
    .chatbot .bubble-wrap,
    .chatbot .message-container,
    .chatbot .message-content,
    .chatbot .message > div,
    .chatbot > div > div {{
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        border-radius: 0 !important;
        padding: 0 !important;
    }}

    /* 用户气泡：白色，靠右 */
    .chatbot .message.user,
    .chatbot .message.user > div:last-child {{
        background-color: #ffffff !important;
        color: #111 !important;
        border-radius: 14px !important;
        padding: 10px 14px !important;
        max-width: 70% !important;
        margin: 5px 8px 5px auto !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.15) !important;
        border: 1px solid rgba(0,0,0,0.05) !important;
        white-space: pre-wrap !important;
    }}

    /* 角色气泡：白色，靠左 */
    .chatbot .message.bot,
    .chatbot .message.bot > div:last-child {{
        background-color: #ffffff !important;
        color: #111 !important;
        border-radius: 14px !important;
        padding: 10px 14px !important;
        max-width: 70% !important;
        margin: 5px auto 5px 8px !important;
        box-shadow: 0 1px 3px rgba(0,0,0,0.15) !important;
        border: 1px solid rgba(0,0,0,0.05) !important;
        white-space: pre-wrap !important;
    }}

    .gradio-container textarea,
    .gradio-container input[type="text"],
    .gradio-container input[type="password"] {{
        background-color: rgba(255, 255, 255, 0.95) !important;
        border: 1px solid #ddd !important;
        border-radius: 10px !important;
        color: #111 !important;
    }}

    .gradio-container button.primary {{
        background-color: #95ec69 !important;
        color: #111 !important;
        border: none !important;
        border-radius: 10px !important;
    }}

    footer {{ display: none !important; }}
    """


CSS = get_bg_css()


def render_relationship(user_id):
    if not user_id:
        return ""
    user = repo.get_or_create_user(user_id)
    intimacy = user.get("intimacy", 0)
    is_lover = bool(user.get("confessed_at"))
    stage = relationship.get_stage(intimacy, is_lover)
    if is_lover:
        return "<div style='font-size:16px;color:#fff'>关系：<b>恋人</b> 💕</div>"
    hearts = int(intimacy / 20)
    heart_str = "❤️" * hearts + "🤍" * (5 - hearts)
    return f"<div style='font-size:16px;color:#fff'>关系：{stage} {heart_str}</div>"


def load_history(user_id):
    if not user_id:
        return []
    history = repo.get_recent_messages(user_id, PERSONA, limit=20)
    return [{"role": m["role"], "content": m["content"]} for m in history]


async def respond(message, chat_history, user_id, session_id):
    if not user_id:
        yield "", chat_history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": "⚠️ 请先登录"},
        ], gr.update()
        return

    if not message.strip():
        yield "", chat_history, gr.update()
        return

    # 立刻显示用户消息（独立气泡）
    chat_history = chat_history + [{"role": "user", "content": message}]
    yield "", chat_history, gr.update()

    # ===== 输入缓冲 =====
    if ENABLE_INPUT_BUFFER:
        with _input_lock:
            if user_id not in _input_buffers:
                _input_buffers[user_id] = {"messages": [], "seq": 0}
            _input_buffers[user_id]["messages"].append(message)
            _input_buffers[user_id]["seq"] += 1
            my_seq = _input_buffers[user_id]["seq"]

        # 用 await，不阻塞 Gradio 主线程
        await asyncio.sleep(INPUT_WAIT_SECONDS)

        with _input_lock:
            if _input_buffers[user_id]["seq"] != my_seq:
                # 有新消息，让新提交接管
                return
            msgs = _input_buffers[user_id]["messages"].copy()
            _input_buffers[user_id] = {"messages": [], "seq": 0}

        combined = "\n".join(msgs)
        print(f"[缓冲] user={user_id[:8]} 合并 {len(msgs)} 条：{repr(combined)}", flush=True)
    else:
        combined = message
        print(f"[独立] user={user_id[:8]}：{repr(combined)}", flush=True)

    # ===== 生成回复 =====
    chat_history = chat_history + [{"role": "assistant", "content": ""}]

    try:
        first = True
        for chunk, err in handle_message(user_id, session_id, combined, PERSONA):
            content = chunk or err
            if first:
                chat_history[-1]["content"] = content
                first = False
            else:
                chat_history.append({"role": "assistant", "content": content})
            yield "", chat_history, gr.update(value=render_relationship(user_id))
    except Exception as e:
        print(f"发生异常：{e}")
        traceback.print_exc()
        chat_history[-1]["content"] = f"⚠️ 出错：{e}"
        yield "", chat_history, gr.update()


def clear_chat():
    return [], str(uuid.uuid4())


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
        return None, err, gr.update(visible=True), gr.update(visible=False), []

    history = load_history(user_id)
    return user_id, f"✅ 欢迎回来，{username}", gr.update(visible=False), gr.update(visible=True), history


def do_logout():
    return None, "已退出登录", gr.update(visible=True), gr.update(visible=False), []


with gr.Blocks(title="流萤") as demo:
    user_id_state = gr.State(value=None)
    session_id_state = gr.State(value=str(uuid.uuid4()))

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
            gr.Markdown("# 流萤")
            logout_btn = gr.Button("退出登录", scale=0)

        relationship_html = gr.HTML("")

        chatbot = gr.Chatbot(height=460)
        msg = gr.Textbox(placeholder="说点什么...", label="消息")

        with gr.Row():
            send_btn = gr.Button("发送", variant="primary")
            clear_btn = gr.Button("清空")

    login_btn.click(
        do_login,
        [login_username, login_password],
        [user_id_state, login_msg, login_group, chat_group, chatbot],
    ).then(render_relationship, [user_id_state], [relationship_html])

    reg_btn.click(
        do_register,
        [reg_username, reg_password, reg_password2, reg_invite],
        [user_id_state, login_msg, login_group, chat_group, chatbot],
    ).then(render_relationship, [user_id_state], [relationship_html])

    logout_btn.click(
        do_logout,
        None,
        [user_id_state, login_msg, login_group, chat_group, chatbot],
    )

    msg.submit(
        respond,
        [msg, chatbot, user_id_state, session_id_state],
        [msg, chatbot, relationship_html],
    )
    send_btn.click(
        respond,
        [msg, chatbot, user_id_state, session_id_state],
        [msg, chatbot, relationship_html],
    )
    clear_btn.click(clear_chat, None, [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=None).launch(
        server_name="127.0.0.1",
        server_port=7864,
        theme=gr.themes.Soft(),
        css=CSS,
    )

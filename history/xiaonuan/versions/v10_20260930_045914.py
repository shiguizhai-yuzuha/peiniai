import uuid
import traceback

import gradio as gr
from config import PERSONAS, DEFAULT_PERSONA
from db.models import init_db
from db import repository as repo
from core.auth import validate_username, validate_password
from core import relationship
from services.chat import handle_message

init_db()


# ============ 背景图 ============
# 用法：把 bg.txt 里的 base64 字符串粘贴到下面两个引号之间
BG_BASE64 = ""

CSS = f"""
.gradio-container {{
    background-image: url('data:image/jpeg;base64,{BG_BASE64}') !important;
    background-size: cover !important;
    background-position: center !important;
    background-attachment: fixed !important;
}}
.gradio-container::before {{
    content: "";
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background: rgba(0, 0, 0, 0.35);
    pointer-events: none;
    z-index: 0;
}}
.gradio-container > * {{
    position: relative;
    z-index: 1;
}}
"""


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

    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": ""},
    ]

    try:
        for partial, err in handle_message(user_id, session_id, message, persona):
            chat_history[-1]["content"] = partial or err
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
        return None, "两次密码不一致", gr.update(visible=True), gr.update(visible=False)
    ok, msg = validate_username(username)
    if not ok:
        return None, msg, gr.update(visible=True), gr.update(visible=False)
    ok, msg = validate_password(password)
    if not ok:
        return None, msg, gr.update(visible=True), gr.update(visible=False)

    user_id, err = repo.register_user(username, password, invite_code)
    if err:
        return None, err, gr.update(visible=True), gr.update(visible=False)
    return user_id, f"✅ 注册成功，欢迎 {username}", gr.update(visible=False), gr.update(visible=True)


def do_login(username, password):
    user_id, err = repo.login_user(username, password)
    if err:
        return None, err, gr.update(visible=True), gr.update(visible=False)
    return user_id, f"✅ 欢迎回来，{username}", gr.update(visible=False), gr.update(visible=True)


def do_logout():
    return None, "已退出登录", gr.update(visible=True), gr.update(visible=False)


with gr.Blocks(title="AI 角色对话", css=CSS) as demo:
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
            gr.Markdown("# 🎭 角色对话")
            logout_btn = gr.Button("退出登录", scale=0)

        relationship_html = gr.HTML("")

        persona_dropdown = gr.Dropdown(
            choices=list(PERSONAS.keys()),
            value=DEFAULT_PERSONA,
            label="选择角色",
        )

        chatbot = gr.Chatbot(height=460)
        msg = gr.Textbox(placeholder="说点什么...", label="消息")

        with gr.Row():
            send_btn = gr.Button("发送", variant="primary")
            clear_btn = gr.Button("清空")

    login_btn.click(
        do_login,
        [login_username, login_password],
        [user_id_state, login_msg, login_group, chat_group],
    ).then(render_relationship, [user_id_state], [relationship_html])

    reg_btn.click(
        do_register,
        [reg_username, reg_password, reg_password2, reg_invite],
        [user_id_state, login_msg, login_group, chat_group],
    ).then(render_relationship, [user_id_state], [relationship_html])

    logout_btn.click(
        do_logout,
        None,
        [user_id_state, login_msg, login_group, chat_group],
    )

    msg.submit(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_dropdown],
        [msg, chatbot, relationship_html],
    )
    send_btn.click(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_dropdown],
        [msg, chatbot, relationship_html],
    )
    clear_btn.click(clear_chat, None, [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7864,
        theme=gr.themes.Soft(),
    )

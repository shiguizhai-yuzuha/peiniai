import uuid
import traceback

import gradio as gr
from config import PERSONAS, DEFAULT_PERSONA
from db.models import init_db
from db import repository as repo
from core.auth import validate_username, validate_password
from services.chat import handle_message

init_db()


# ---------- 聊天 ----------
def respond(message, chat_history, user_id, session_id, persona):
    if not user_id:
        yield "", chat_history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": "⚠️ 请先登录"},
        ]
        return

    if not message.strip():
        yield "", chat_history
        return

    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": ""},
    ]

    try:
        for partial, err in handle_message(user_id, session_id, message, persona):
            chat_history[-1]["content"] = partial or err
            yield "", chat_history
    except Exception as e:
        print("=" * 50)
        print(f"发生异常：{e}")
        traceback.print_exc()
        print("=" * 50)
        chat_history[-1]["content"] = f"⚠️ 出错：{e}"
        yield "", chat_history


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


# ---------- 界面 ----------
with gr.Blocks(title="AI 角色对话") as demo:
    user_id_state = gr.State(value=None)
    session_id_state = gr.State(value=str(uuid.uuid4()))

    # ========== 登录区 ==========
    with gr.Group(visible=True) as login_group:
        gr.Markdown("# 🎭 登录 / 注册")

        with gr.Tab("登录"):
            login_username = gr.Textbox(label="用户名", placeholder="输入用户名")
            login_password = gr.Textbox(label="密码", type="password", placeholder="输入密码")
            login_btn = gr.Button("登录", variant="primary")

        with gr.Tab("注册"):
            reg_username = gr.Textbox(label="用户名", placeholder="3-20 位字母数字下划线")
            reg_password = gr.Textbox(label="密码", type="password", placeholder="至少 6 位")
            reg_password2 = gr.Textbox(label="确认密码", type="password")
            reg_invite = gr.Textbox(label="邀请码", placeholder="请输入邀请码")
            reg_btn = gr.Button("注册", variant="primary")

        login_msg = gr.Markdown("")

    # ========== 聊天区 ==========
    with gr.Group(visible=False) as chat_group:
        with gr.Row():
            gr.Markdown("# 🎭 角色对话")
            logout_btn = gr.Button("退出登录", scale=0)

        persona_dropdown = gr.Dropdown(
            choices=list(PERSONAS.keys()),
            value=DEFAULT_PERSONA,
            label="选择角色",
        )

        chatbot = gr.Chatbot(height=500)
        msg = gr.Textbox(placeholder="说点什么...", label="消息")

        with gr.Row():
            send_btn = gr.Button("发送", variant="primary")
            clear_btn = gr.Button("清空")

    # ========== 绑定事件 ==========
    login_btn.click(
        do_login,
        [login_username, login_password],
        [user_id_state, login_msg, login_group, chat_group],
    )

    reg_btn.click(
        do_register,
        [reg_username, reg_password, reg_password2, reg_invite],
        [user_id_state, login_msg, login_group, chat_group],
    )

    logout_btn.click(
        do_logout,
        None,
        [user_id_state, login_msg, login_group, chat_group],
    )

    msg.submit(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_dropdown],
        [msg, chatbot],
    )
    send_btn.click(
        respond,
        [msg, chatbot, user_id_state, session_id_state, persona_dropdown],
        [msg, chatbot],
    )
    clear_btn.click(clear_chat, None, [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7864,
        theme=gr.themes.Soft(),
    )

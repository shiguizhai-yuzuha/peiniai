import sys
import io
import uuid
import traceback

# 注释掉 stdout 重定向，否则报错会被吞
# sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
# sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

import gradio as gr
from config import PERSONAS, DEFAULT_PERSONA
from db.models import init_db
from services.chat import handle_message

init_db()


def respond(message, chat_history, session_id, persona):
    print(f"[APP] 收到 persona = {repr(persona)}", flush=True)

    if not message.strip():
        yield "", chat_history
        return

    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": ""},
    ]

    try:
        for partial, err in handle_message("default_user", session_id, message, persona):
            chat_history[-1]["content"] = partial or err
            yield "", chat_history
    except Exception as e:
        print("=" * 50, flush=True)
        print(f"发生异常：{e}", flush=True)
        traceback.print_exc()
        print("=" * 50, flush=True)
        chat_history[-1]["content"] = f"⚠️ 出错：{e}"
        yield "", chat_history


def clear_chat():
    return [], str(uuid.uuid4())


with gr.Blocks(title="AI 角色对话") as demo:
    session_id_state = gr.State(value=str(uuid.uuid4()))

    gr.Markdown("# 🎭 角色对话")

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

    msg.submit(
        respond,
        [msg, chatbot, session_id_state, persona_dropdown],
        [msg, chatbot],
    )
    send_btn.click(
        respond,
        [msg, chatbot, session_id_state, persona_dropdown],
        [msg, chatbot],
    )
    clear_btn.click(clear_chat, None, [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7863,
        theme=gr.themes.Soft(),
    )

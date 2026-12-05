import sys
import io
import uuid

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

import gradio as gr
from db.models import init_db
from db import repository as repo
from services.chat import handle_message

init_db()


def respond(message, chat_history, user_id, session_id):
    if not message.strip():
        yield "", chat_history
        return

    chat_history = chat_history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": ""},
    ]

    for partial, err in handle_message(user_id, session_id, message):
        chat_history[-1]["content"] = partial or err
        yield "", chat_history


def clear_chat(user_id):
    return [], str(uuid.uuid4())


with gr.Blocks(title="小暖 · 恋爱陪伴") as demo:
    user_id_state = gr.State(value="default_user")
    session_id_state = gr.State(value=str(uuid.uuid4()))

    gr.Markdown("# 💕 小暖 · 恋爱陪伴")
    chatbot = gr.Chatbot(height=520)
    msg = gr.Textbox(placeholder="说点什么...", label="消息")

    with gr.Row():
        send_btn = gr.Button("发送", variant="primary")
        clear_btn = gr.Button("清空")

    msg.submit(respond, [msg, chatbot, user_id_state, session_id_state], [msg, chatbot])
    send_btn.click(respond, [msg, chatbot, user_id_state, session_id_state], [msg, chatbot])
    clear_btn.click(clear_chat, [user_id_state], [chatbot, session_id_state])


if __name__ == "__main__":
    demo.queue().launch(
        server_name="127.0.0.1",
        server_port=7861,
        theme=gr.themes.Soft(),
    )

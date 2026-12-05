import gradio as gr
import sqlite3
from datetime import datetime

ADMIN_PASSWORD = "admin123"  # 自己改


def check(pwd):
    return pwd == ADMIN_PASSWORD


def load_users(pwd):
    if not check(pwd):
        return "密码错误"
    conn = sqlite3.connect("love_bot.db")
    cur = conn.cursor()
    cur.execute("""
    SELECT username, intimacy, relationship_stage, confessed_at, balance,
           total_tokens,
           (SELECT COUNT(*) FROM messages m WHERE m.user_id = u.user_id) as msg_count
    FROM users u ORDER BY intimacy DESC
    """)
    rows = cur.fetchall()
    conn.close()

    lines = []
    lines.append(f"共 {len(rows)} 个用户\n")
    lines.append(f"{'用户名':<15} {'好感度':<8} {'阶段':<10} {'已表白':<6} {'余额':<8} {'消息数':<6}")
    lines.append("-" * 70)
    for r in rows:
        username, intimacy, stage, confessed, balance, tokens, msg_count = r
        confessed_str = "是" if confessed else "否"
        lines.append(f"{username:<15} {intimacy:<8.1f} {stage:<10} {confessed_str:<6} {balance:<8.2f} {msg_count:<6}")
    return "\n".join(lines)


def load_messages(pwd, username):
    if not check(pwd):
        return "密码错误"
    if not username.strip():
        return "请输入用户名"
    conn = sqlite3.connect("love_bot.db")
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE username=?", (username,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return f"用户 {username} 不存在"
    user_id = row[0]
    cur.execute("""
    SELECT role, content, created_at FROM messages
    WHERE user_id=? ORDER BY id DESC LIMIT 50
    """, (user_id,))
    rows = cur.fetchall()
    conn.close()

    lines = [f"{username} 最近 50 条消息：\n"]
    for role, content, created in reversed(rows):
        role_label = "用户" if role == "user" else "流萤"
        lines.append(f"[{created}] {role_label}: {content}")
    return "\n".join(lines)


def load_memories(pwd, username):
    if not check(pwd):
        return "密码错误"
    if not username.strip():
        return "请输入用户名"
    conn = sqlite3.connect("love_bot.db")
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE username=?", (username,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return f"用户 {username} 不存在"
    user_id = row[0]
    cur.execute("""
    SELECT key, value, priority, updated_at FROM memories
    WHERE user_id=? ORDER BY priority DESC
    """, (user_id,))
    rows = cur.fetchall()
    conn.close()

    if not rows:
        return f"{username} 还没有记忆"
    lines = [f"{username} 的记忆：\n"]
    for key, value, priority, updated in rows:
        lines.append(f"[优先级{priority}] {key}: {value}  ({updated})")
    return "\n".join(lines)


def load_overview(pwd):
    if not check(pwd):
        return "密码错误"
    conn = sqlite3.connect("love_bot.db")
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM users")
    user_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM messages")
    msg_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM messages WHERE role='user'")
    user_msg = cur.fetchone()[0]

    cur.execute("SELECT SUM(total_tokens) FROM users")
    total_tokens = cur.fetchone()[0] or 0

    cur.execute("SELECT COUNT(*) FROM users WHERE confessed_at IS NOT NULL")
    lover_count = cur.fetchone()[0]

    # 今天的消息数
    today = datetime.now().strftime("%Y-%m-%d")
    cur.execute(
        "SELECT COUNT(*) FROM messages WHERE DATE(created_at)=?",
        (today,)
    )
    today_msg = cur.fetchone()[0]

    conn.close()

    return (
        f"总用户数：{user_count}\n"
        f"总消息数：{msg_count}（用户发出 {user_msg} 条）\n"
        f"今日消息数：{today_msg}\n"
        f"总 token 消耗：{total_tokens}\n"
        f"已进入恋人的用户：{lover_count}\n"
    )


with gr.Blocks(title="后台") as demo:
    gr.Markdown("# 🎛️ 流萤后台")
    pwd = gr.Textbox(label="管理员密码", type="password", value="")

    with gr.Tab("总览"):
        overview_btn = gr.Button("刷新总览")
        overview_out = gr.Textbox(label="数据", lines=10)
        overview_btn.click(load_overview, [pwd], [overview_out])

    with gr.Tab("用户列表"):
        users_btn = gr.Button("刷新用户列表")
        users_out = gr.Textbox(label="用户", lines=20)
        users_btn.click(load_users, [pwd], [users_out])

    with gr.Tab("聊天记录"):
        msg_username = gr.Textbox(label="用户名")
        msg_btn = gr.Button("查看聊天记录")
        msg_out = gr.Textbox(label="消息", lines=30)
        msg_btn.click(load_messages, [pwd, msg_username], [msg_out])

    with gr.Tab("记忆"):
        mem_username = gr.Textbox(label="用户名")
        mem_btn = gr.Button("查看记忆")
        mem_out = gr.Textbox(label="记忆", lines=30)
        mem_btn.click(load_memories, [pwd, mem_username], [mem_out])


if __name__ == "__main__":
    demo.launch(server_name="127.0.0.1", server_port=7865)

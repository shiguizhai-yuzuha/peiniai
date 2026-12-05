"""
AI 对聊测试脚本
- 玩家方：一个 DeepSeek 扮演"真实用户"
- 角色方：走完整 handle_message 流程（好感度、记忆、表白都会触发）
- 打印每轮好感度，观察关系推进

用法：
    python ai_chat_test.py
"""

import uuid
import time
from openai import OpenAI
from config import API_KEY, BASE_URL, MODEL
from db.models import init_db
from db import repository as repo
from core import relationship
from services.chat import handle_message


# ============ 配置 ============
USERNAME = "test_ai"          # 测试账号用户名
TURNS = 30                    # 对话轮数
DELAY = 1.0                   # 每轮间隔秒数，避免限流

# 玩家 AI 的人设：让它扮演一个"有点累、想找人说话"的普通用户
PLAYER_PROMPT = """
你在模拟一个真实的用户，正在和一个 AI 恋爱陪伴角色聊天。

## 你是什么样的人
- 25 岁左右，工作压力有点大
- 性格内向，不太会主动表达情绪
- 但内心想找人说说话，渴望被关心
- 一开始比较客气，慢慢会放得开

## 怎么聊天
- 每次只说一句话，1-2 句，不要长篇大论
- 像发微信一样，口语化，不要书面语
- 会分享自己的日常、情绪、想法
- 偶尔会关心对方
- 聊到后面可以试着表达好感

## 禁止
- 不要重复上一句
- 不要每次都问"你呢"
- 不要暴露自己是 AI
- 不要聊色情、政治、暴力

## 对话历史
{dialogue}

现在轮到你发言了，只输出一句话，不要加引号、不要加解释。
"""


def ensure_user():
    """确保测试账号存在，返回 user_id"""
    conn = repo.get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE username=?", (USERNAME,))
    row = cur.fetchone()
    if row:
        user_id = row["user_id"]
    else:
        user_id = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO users(user_id, username, balance) VALUES(?,?,?)",
            (user_id, USERNAME, 100.0),
        )
        conn.commit()
        print(f"[初始化] 已创建测试账号 {USERNAME}")
    conn.close()
    return user_id


def gen_player_message(client, dialogue):
    """让玩家 AI 生成一条消息"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": PLAYER_PROMPT.format(dialogue=dialogue)}],
        temperature=1.0,
        max_tokens=100,
    )
    return resp.choices[0].message.content.strip()


def run():
    init_db()
    user_id = ensure_user()
    session_id = str(uuid.uuid4())

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    print("=" * 60)
    print(f"AI 对聊测试：{TURNS} 轮")
    print("=" * 60)

    dialogue = ""

    for turn in range(1, TURNS + 1):
        # 1. 玩家 AI 生成消息
        try:
            user_msg = gen_player_message(client, dialogue or "（这是第一句，你先开个头）")
        except Exception as e:
            print(f"[{turn}] 玩家 AI 失败：{e}")
            break

        print(f"\n[第 {turn} 轮]")
        print(f"👤 用户：{user_msg}")

        # 2. 角色方处理
        reply = ""
        try:
            for partial, err in handle_message(user_id, session_id, user_msg, "流萤"):
                if err:
                    reply = err
                    break
                reply = partial
        except Exception as e:
            print(f"❌ 角色出错：{e}")
            break

        # 3. 去掉 token 提示，只留正文
        reply_clean = reply.split("\n\n---\n")[0] if "---" in reply else reply
        print(f"💕 流萤：{reply_clean}")

        # 4. 记录对话历史给玩家 AI
        dialogue += f"用户：{user_msg}\n流萤：{reply_clean}\n"

        # 5. 打印当前关系状态
        user = repo.get_or_create_user(user_id)
        intimacy = user.get("intimacy", 0)
        is_lover = bool(user.get("confessed_at"))
        stage = relationship.get_stage(intimacy, is_lover)
        print(f"📊 好感度：{intimacy:.1f} | 阶段：{stage}")

        time.sleep(DELAY)

    # 最终报告
    print("\n" + "=" * 60)
    print("测试结束")
    print("=" * 60)
    user = repo.get_or_create_user(user_id)
    print(f"最终好感度：{user.get('intimacy', 0):.1f}")
    print(f"关系阶段：{user.get('relationship_stage')}")
    print(f"表白时间：{user.get('confessed_at') or '未表白'}")
    print(f"余额：{user.get('balance', 0):.2f}")

    # 打印记忆
    memories = repo.get_memories(user_id, "流萤", limit=20)
    if memories:
        print("\n提炼出的记忆：")
        for m in memories:
            print(f"  [{m['priority']}] {m['key']}: {m['value']}")
    else:
        print("\n（暂无记忆）")


if __name__ == "__main__":
    run()

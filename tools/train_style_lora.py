# -*- coding: utf-8 -*-
"""在本地 CPU 上训一个“陪你体”的 LoRA（0.5B）。

用法
    python tools/train_style_lora.py --steps 300          # 先跑 1 小时看趋势
    python tools/train_style_lora.py --steps 17000        # 72 小时版

它会
  · 读 data/pairs.jsonl（tools/export_style_data.py 产出的脱敏数据）
  · 每 10 步写 status.json（step/total/loss/eta）
  · 每 200 步存 checkpoint，断电可续
  · 每 100 步打印一段生成样例，肉眼对比

监控
    python tools/watch_train.py        # 另开一个窗口，看进度条
"""

import argparse
import json
import math
import os
import random
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import LoraConfig, get_peft_model

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "pairs.jsonl")
OUT = os.path.join(ROOT, "data", "lora_style")
STATUS = os.path.join(ROOT, "data", "status.json")
HISTORY = os.path.join(ROOT, "data", "history.jsonl")
SAMPLES = os.path.join(ROOT, "data", "samples.jsonl")

SYSTEM = "你是陪你的角色，说话短，允许用括号写动作，不解释。"


def load_pairs(limit=0):
    rows = []
    with open(DATA, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            rows.append(d)
    if limit:
        rows = rows[:limit]
    return rows


def build_text(tok, row):
    """拼成一条训练样本：system + user -> assistant"""
    user = row["user"][:200]
    ans = row["assistant"][:300]
    prompt = f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"
    return prompt, ans + "<|im_end|>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--steps", type=int, default=100)   # 1 小时 demo
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--seq", type=int, default=256)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--save-every", type=int, default=200)
    ap.add_argument("--print-every", type=int, default=100)
    ap.add_argument("--out", default="", help="LoRA 输出目录（默认 data/lora_style）")
    ap.add_argument("--resume", action="store_true", help="从 data/lora_style 接着训")
    ap.add_argument("--start-step", type=int, default=-1,
                    help="手动指定从第几步接上（-1 = 读 resume.json）")
    args = ap.parse_args()

    global OUT
    if args.out:
        OUT = args.out
    os.makedirs(OUT, exist_ok=True)
    rows = load_pairs()
    if not rows:
        raise SystemExit("没有数据，先跑 tools/export_style_data.py")
    print(f"[数据] {len(rows)} 条")

    tok = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    use_cuda = torch.cuda.is_available()
    device = torch.device("cuda" if use_cuda else "cpu")
    dtype = torch.bfloat16 if use_cuda else torch.float32
    print(f"[加载] {args.model}（{'CUDA ' + torch.cuda.get_device_name(0) if use_cuda else 'CPU'}）")
    model = AutoModelForCausalLM.from_pretrained(
        args.model, torch_dtype=dtype, trust_remote_code=True
    )
    cfg = LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        task_type="CAUSAL_LM",
    )
    start_step = 0
    _resumed = False
    if args.resume and os.path.exists(os.path.join(OUT, "adapter_model.safetensors")):
        from peft import PeftModel
        # 直接包在底座上；不能先 get_peft_model 再包，否则 key 对不上、权重加载不进去
        model = PeftModel.from_pretrained(model, OUT, is_trainable=True)
        _resumed = True
        if args.start_step >= 0:
            start_step = args.start_step
        else:
            try:
                with open(os.path.join(OUT, "resume.json"), encoding="utf-8") as f:
                    start_step = int(json.load(f).get("step", 0))
            except Exception:
                start_step = 0
        print(f"[续训] 权重已加载，从第 {start_step} 步接上")
    else:
        model = get_peft_model(model, cfg)
        _resumed = False
    model.to(device)
    model.train()
    model.print_trainable_parameters()

    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=args.lr)

    n_params = sum(p.numel() for p in model.parameters())   # 按实际底座算
    flops_per_step = 6 * n_params * args.seq

    def status(step, loss, tps):
        left = max(0, args.steps - step)
        eta = left / max(tps, 1e-6)
        done_flops = flops_per_step * step
        total_flops = flops_per_step * args.steps
        payload = {
            "step": step, "total": args.steps, "loss": round(loss, 4),
            "step_per_sec": round(tps, 4), "eta_sec": int(eta),
            "tokens_done": step * args.seq, "tokens_total": args.steps * args.seq,
            "flops_done": done_flops, "flops_total": total_flops,
            "params": n_params, "batch": args.batch, "seq": args.seq,
            "model": args.model, "started_step": start_step,
            "updated": time.strftime("%H:%M:%S"),
        }
        with open(STATUS, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        with open(HISTORY, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "step": step, "loss": round(loss, 4),
                                "sps": round(tps, 4)}, ensure_ascii=False) + "\n")

    PROMPTS = ["今天好累", "在吗", "想你了"]

    def sample(prompt_text="今天好累"):
        model.eval()
        prompt = f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{prompt_text}<|im_end|>\n<|im_start|>assistant\n"
        ids = tok(prompt, return_tensors="pt").input_ids.to(device)
        with torch.no_grad():
            out = model.generate(ids, max_new_tokens=40, do_sample=True,
                                 temperature=0.8, top_p=0.9, pad_token_id=tok.eos_token_id)
        text = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True)
        model.train()
        return text.replace("\n", " ")[:100]

    t_start = time.time()
    loss_val = 0.0
    for step in range(start_step + 1, args.steps + 1):
        batch = random.sample(rows, min(args.batch, len(rows)))
        texts = []
        for row in batch:
            prompt, ans = build_text(tok, row)
            texts.append(prompt + ans)

        enc = tok(texts, return_tensors="pt", padding=True, truncation=True,
                  max_length=args.seq)
        input_ids = enc.input_ids.to(device)
        labels = input_ids.clone()
        # 只在回答部分算 loss：把 prompt 段 mask 掉
        for i, row in enumerate(batch):
            prompt, _ = build_text(tok, row)
            plen = len(tok(prompt).input_ids)
            labels[i, :min(plen, labels.shape[1] - 1)] = -100

        out = model(input_ids=input_ids,
                    attention_mask=enc.attention_mask.to(device), labels=labels)
        loss = out.loss
        loss.backward()
        torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
        opt.step()
        opt.zero_grad(set_to_none=True)

        loss_val = float(loss.detach())
        elapsed = time.time() - t_start
        status(step, loss_val, max(step - start_step, 1) / max(elapsed, 1e-6))

        if step % 10 == 0:
            print(f"  step {step}/{args.steps}  loss {loss_val:.3f}  "
                  f"{step/max(elapsed,1e-6):.3f} 步/秒  用时 {elapsed/60:.1f} 分", flush=True)

        if step % args.print_every == 0:
            for q in PROMPTS:
                smp = sample(q)
                print("  [样例] %s → %s" % (q, smp), flush=True)
                with open(SAMPLES, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"step": step, "q": q, "text": smp, "t": time.time()},
                                       ensure_ascii=False) + "\n")

        if step % args.save_every == 0:
            model.save_pretrained(OUT)
            with open(os.path.join(OUT, "resume.json"), "w", encoding="utf-8") as f:
                json.dump({"step": step}, f)
            print(f"  [存档] {OUT}", flush=True)

    if _resumed and start_step >= args.steps:
        # 一步都没跑：绝不覆盖已有权重（上次就是这么把 19 小时的成果写没的）
        print("[跳过保存] 起始步数已达到目标，未训练任何步，不覆盖已有 LoRA")
        return
    model.save_pretrained(OUT)
    print(f"[完成] LoRA 存到 {OUT}")


if __name__ == "__main__":
    main()

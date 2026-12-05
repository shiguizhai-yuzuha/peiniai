# -*- coding: utf-8 -*-
"""用训好的 LoRA 生成几条，肉眼对比像不像。

用法
    python tools/eval_lora.py
    python tools/eval_lora.py --n 8 --temp 0.7
"""

import argparse
import os
import time

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LORA = os.path.join(ROOT, "data", "lora_style")

SYSTEM = "你是陪你的角色，说话短，允许用括号写动作，不解释。"

PROMPTS = [
    "今天好累",
    "在吗",
    "你是谁",
    "我想你了",
    "我妈叫什么名字",
    "我下周要考试，有点慌",
    "陪我聊会儿",
    "晚安",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--lora", default=LORA)
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--temp", type=float, default=0.8)
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=torch.float32,
                                                trust_remote_code=True)
    model = PeftModel.from_pretrained(base, args.lora)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model.to(device)
    model.eval()

    print("模型：%s  +  %s\n" % (args.model, args.lora))
    for p in PROMPTS:
        prompt = ("<|im_start|>system\n%s<|im_end|>\n<|im_start|>user\n%s<|im_end|>\n"
                  "<|im_start|>assistant\n" % (SYSTEM, p))
        ids = tok(prompt, return_tensors="pt").input_ids.to(device)
        t0 = time.time()
        for i in range(args.n):
            with torch.no_grad():
                out = model.generate(ids, max_new_tokens=60, do_sample=True,
                                     temperature=args.temp, top_p=0.9,
                                     repetition_penalty=1.15,
                                     pad_token_id=tok.eos_token_id)
            txt = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True)
            txt = txt.replace("\n", " ").strip()
            print("  你：%s" % p)
            print("  她：%s" % txt)
        print("      （%.1fs）\n" % (time.time() - t0))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""把 LoRA 合并进底座，导出完整 HF 模型（准备转 gguf）。

用法
    python tools/merge_lora.py
    python tools/merge_lora.py --lora data/lora_style --out data/merged_model
"""

import argparse
import os

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    ap.add_argument("--lora", default=os.path.join(ROOT, "data", "lora_style"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "merged_model"))
    ap.add_argument("--fp16", action="store_true", help="存 fp16（体积一半）")
    args = ap.parse_args()

    print("[1/3] 读底座 %s" % args.model)
    tok = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    base = AutoModelForCausalLM.from_pretrained(
        args.model, torch_dtype=torch.float32, trust_remote_code=True)

    print("[2/3] 挂 LoRA 并合并 %s" % args.lora)
    model = PeftModel.from_pretrained(base, args.lora)
    model = model.merge_and_unload()

    print("[3/3] 存到 %s" % args.out)
    os.makedirs(args.out, exist_ok=True)
    if args.fp16:
        model = model.half()
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)

    n = sum(p.numel() for p in model.parameters())
    print("完成：参数 %s，目录 %s" % (f"{n:,}", args.out))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
teaching_unit_generator_c2.py

C-v2 Generator:
Repairs teaching units using structured critic feedback.
"""

import json
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

MODEL_DIR = "./mistral-7b-custom"
MAX_NEW_TOKENS = 500

SYSTEM_PROMPT = """
You are an expert technical editor.

Task:
Revise the teaching unit using the provided critique.

Rules:
- Fix weaknesses explicitly
- Preserve factual correctness
- Increase epistemic density
- Remove fluff, intros, summaries
- Output ONLY revised teaching unit text
"""

tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_DIR,
    torch_dtype=torch.float16,
    device_map="auto"
)
model.eval()

def build_prompt(unit_text: str, critique: dict) -> str:
    return f"""<s>[INST]
{SYSTEM_PROMPT}

Original Teaching Unit:
{unit_text}

Critique:
{json.dumps(critique, ensure_ascii=False, indent=2)}
[/INST]
"""

def repair_unit(unit_text: str, critique: dict) -> str:
    prompt = build_prompt(unit_text, critique)
    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

    with torch.no_grad():
        output = model.generate(
            **inputs,
            max_new_tokens=MAX_NEW_TOKENS,
            temperature=0.1,
            do_sample=False
        )

    decoded = tokenizer.decode(output[0], skip_special_tokens=True)
    return decoded.strip()

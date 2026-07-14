from unsloth import FastLanguageModel
from datasets import load_dataset
import torch

# ======================
# CONFIG
# ======================
MODEL_NAME = "mistralai/Mistral-7B-Instruct-v0.2"
DATA_PATH = "training_ready_units.jsonl"
OUTPUT_DIR = "./mistral-7b-custom"

MAX_SEQ_LENGTH = 1024   # VERY important for 6GB VRAM
LOAD_IN_4BIT = True

# ======================
# LOAD MODEL
# ======================
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name = MODEL_NAME,
    max_seq_length = MAX_SEQ_LENGTH,
    load_in_4bit = LOAD_IN_4BIT,
    dtype = None,  # GTX 1660 Ti: no fp16/bf16
)

# ======================
# LORA SETUP
# ======================
model = FastLanguageModel.get_peft_model(
    model,
    r = 16,
    lora_alpha = 16,
    lora_dropout = 0.05,
    target_modules = [
        "q_proj", "k_proj", "v_proj", "o_proj",
        "gate_proj", "up_proj", "down_proj",
    ],
    use_gradient_checkpointing = True,
)

# ======================
# PROMPT TEMPLATE
# ======================
def format_instruction(example):
    text = example["text"].strip()

    prompt = f"""<s>[INST]
You are a precise, technical AI assistant.

{text}
[/INST]"""

    return {"text": prompt}

# ======================
# LOAD DATASET
# ======================
dataset = load_dataset(
    "json",
    data_files=DATA_PATH,
    split="train"
)

dataset = dataset.filter(lambda x: x.get("decision", "keep") == "keep")
dataset = dataset.map(format_instruction, remove_columns=dataset.column_names)

# ======================
# TRAINING
# ======================
from trl import SFTTrainer
from transformers import TrainingArguments

trainer = SFTTrainer(
    model = model,
    tokenizer = tokenizer,
    train_dataset = dataset,
    dataset_text_field = "text",
    max_seq_length = MAX_SEQ_LENGTH,
    packing = True,

    args = TrainingArguments(
        output_dir = OUTPUT_DIR,
        per_device_train_batch_size = 1,   # MUST be 1 on 6GB
        gradient_accumulation_steps = 16,  # effective batch = 16
        learning_rate = 2e-4,
        num_train_epochs = 3,
        logging_steps = 10,
        save_steps = 250,
        save_total_limit = 2,
        fp16 = False,
        bf16 = False,
        optim = "adamw_8bit",
        report_to = "none",
    ),
)

trainer.train()

# ======================
# SAVE
# ======================
model.save_pretrained(OUTPUT_DIR)
tokenizer.save_pretrained(OUTPUT_DIR)

print("✅ Training complete.")

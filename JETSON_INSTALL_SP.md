# Jetson Install (sp)

## Global packages (apt)
```bash
sudo apt update
sudo apt install -y \
  ffmpeg \
  poppler-utils \
  ocrmypdf \
  tesseract-ocr \
  python3 \
  python3-venv \
  python3-dev \
  build-essential \
  pkg-config \
  libsndfile1 \
  libopenblas-dev \
  libjpeg-dev \
  libpng-dev

# Optional language packs (uncomment as needed)
# sudo apt install -y tesseract-ocr-deu tesseract-ocr-eng tesseract-ocr-spa tesseract-ocr-fra
```

## Venv + pip
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r jetson_requirements_venv_sp.txt
```

## Sanity checks
```bash
python -c "import torch; print('cuda', torch.cuda.is_available())"
python scripts/diagnostics.py
```

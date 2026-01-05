#!/usr/bin/env bash

# Exit immediately if a command exits with a non-zero status
set -euo pipefail

echo "========================================================"
echo "   HRS Distributed RAG System - Reproduction Script"
echo "========================================================"

# 0. Clean previous results to ensure a fresh run
echo ""
echo "[Step 0] Cleaning previous results..."
rm -rf results/index
rm -rf results/reranker_tuned
rm -f results/answers.jsonl results/metrics.json results/latency.json
mkdir -p results

# 1. Check for Data (and generate if missing)
# NOTE: This assumes 'src/data_generation.py' exists.
if [ ! -d "data/corpus" ] || [ -z "$(ls -A data/corpus)" ]; then
    echo ""
    echo "[Step 1] Data not found. Generating synthetic data..."
    python3 -m src.data_generation \
        --corpus-dir ./data/corpus \
        --qna-dir ./data/qna \
        --num-txt 20 --num-md 5 --num-csv 5 --num-questions 100
else
    echo ""
    echo "[Step 1] Data found. Skipping generation."
fi

# 2. Build Index (Fast Mode)
# Using 'all-MiniLM-L6-v2' for high speed on CPU
echo ""
echo "[Step 2] Building distributed index (Model: all-MiniLM-L6-v2)..."
python3 -m src.build_index \
    --corpus ./data/corpus \
    --out ./results/index \
    --shards 4 \
    --model sentence-transformers/all-MiniLM-L6-v2 \
    --chunk-size 512 \
    --overlap 128

# 3. Train Reranker (Fast Mode)
# Fine-tuning 'ms-marco-MiniLM-L-6-v2' on the provided training set
echo ""
echo "[Step 3] Fine-tuning reranker (Model: ms-marco-MiniLM-L-6-v2)..."
python3 -m src.rerank \
    --mode train \
    --model cross-encoder/ms-marco-MiniLM-L-6-v2 \
    --qna ./data/qna/train.json \
    --output ./results/reranker_tuned \
    --epochs 1 \
    --device cpu

# 4. Run Pipeline (Inference)
# Uses the fine-tuned reranker and the L-6 index
echo ""
echo "[Step 4] Running RAG Inference..."
python3 -m src.pipeline \
    --corpus ./data/corpus \
    --qna ./data/qna/dev.json \
    --index ./results/index \
    --out ./results/answers.jsonl \
    --device cpu

# 5. Evaluate
echo ""
echo "[Step 5] Evaluating Performance..."
python3 eval.py \
    --qna ./data/qna/dev.json \
    --answers ./results/answers.jsonl \
    --out ./results/metrics.json \
    --latency ./results/latency.json

echo ""
echo "========================================================"
echo "   Pipeline Finished Successfully!"
echo "========================================================"
if [ -f "results/metrics.json" ]; then
    echo "Metrics: $(cat results/metrics.json)"
fi
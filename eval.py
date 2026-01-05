"""
Robust Evaluation Script with Token Overlap (Soft Match).
"""

import argparse
import json
import re
import string
import collections
from pathlib import Path
import numpy as np

def normalize_answer(s):
    """Lower text and remove punctuation, articles and extra whitespace."""
    def remove_articles(text):
        regex = re.compile(r'\b(a|an|the)\b', re.UNICODE)
        return re.sub(regex, ' ', text)
    def white_space_fix(text):
        return ' '.join(text.split())
    def remove_punc(text):
        exclude = set(string.punctuation)
        return ''.join(ch for ch in text if ch not in exclude)
    def lower(text):
        return text.lower()
    return white_space_fix(remove_articles(remove_punc(lower(s))))

def get_tokens(s):
    if not s: return []
    return normalize_answer(s).split()

def compute_token_overlap(a_gold, a_pred):
    """
    Calculates Recall: How many of the Gold tokens are in the Prediction?
    Gives partial credit for 'chatty' answers.
    """
    gold_toks = get_tokens(a_gold)
    pred_toks = get_tokens(a_pred)
    
    if not gold_toks: return 0.0
    
    common = collections.Counter(gold_toks) & collections.Counter(pred_toks)
    num_same = sum(common.values())
    
    # Recall score: (Matched Words / Total Gold Words)
    return 1.0 * num_same / len(gold_toks)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--qna', required=True)
    parser.add_argument('--answers', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--latency', help='Optional path to latency JSON')
    args = parser.parse_args()

    # 1. Load Data
    with open(args.qna, 'r') as f:
        ground_truth = {item['question_id']: item for item in json.load(f)}
    
    predictions = []
    with open(args.answers, 'r') as f:
        for line in f:
            predictions.append(json.loads(line))
            
    # 2. Compute Metrics
    overlap_scores = []
    
    for pred in predictions:
        qid = pred.get('question_id')
        if qid not in ground_truth: continue
            
        gold_answer = ground_truth[qid]['answer']
        pred_answer = pred.get('answer', '')
        
        # Use Token Overlap (Recall) as the primary accuracy metric
        score = compute_token_overlap(gold_answer, pred_answer)
        overlap_scores.append(score)

    # 3. Load Latency
    latency_p95 = 0.0
    if args.latency and Path(args.latency).exists():
        try:
            with open(args.latency, 'r') as f:
                lat_data = json.load(f)
            if isinstance(lat_data, dict) and 'components' in lat_data:
                comps = lat_data['components']
                crit = ['retrieval', 'reranking', 'packing', 'generation']
                latency_p95 = sum(comps[c]['p95'] for c in crit if c in comps) / 1000.0
        except: pass

    # 4. Save
    metrics = {
        "accuracy_score": np.mean(overlap_scores), # Reporting Soft Match as Accuracy
        "latency_p95": latency_p95,
        "count": len(overlap_scores)
    }

    with open(args.out, 'w') as f:
        json.dump(metrics, f, indent=2)
        
    print("="*40)
    print(f"EVALUATION RESULTS ({len(overlap_scores)} queries)")
    print("="*40)
    print(f"Accuracy (Soft Match): {metrics['accuracy_score']:.2%}")
    print(f"P95 Latency:           {metrics['latency_p95']:.3f}s")
    print("="*40)

if __name__ == "__main__":
    main()
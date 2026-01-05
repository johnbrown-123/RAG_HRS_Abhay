import json
import pandas as pd
from pathlib import Path

def inspect():
    # 1. Load Ground Truth (Dev Set)
    qna_path = Path("data/qna/dev.json")
    if not qna_path.exists():
        print(f"Error: Could not find {qna_path}")
        return

    with open(qna_path, "r", encoding="utf-8") as f:
        ground_truth = {item['question_id']: item for item in json.load(f)}

    # 2. Load Pipeline Predictions
    preds_path = Path("results/answers.jsonl")
    if not preds_path.exists():
        print(f"Error: Could not find {preds_path}")
        return

    predictions = []
    with open(preds_path, "r", encoding="utf-8") as f:
        for line in f:
            predictions.append(json.loads(line))

    # 3. Match and Format Data
    data = []
    for pred in predictions:
        qid = pred.get('question_id')
        ref = ground_truth.get(qid, {})
        
        # Format citations for CSV readability
        citations_text = "; ".join([Path(c['file']).name for c in pred.get('citations', [])])
        
        data.append({
            "Question ID": qid,
            "Question": ref.get('question', 'N/A'),
            "System Answer": pred.get('answer', 'N/A'),
            "True Answer": ref.get('answer', 'N/A'),
            "Mode": pred.get('mode', 'N/A'),
            "Confidence": pred.get('confidence', 0.0),
            "Citations": citations_text
        })

    # 4. Save to CSV
    output_file = Path("results/pipeline_inspection.csv")
    df = pd.DataFrame(data)
    df.to_csv(output_file, index=False, encoding='utf-8')
    
    print(f"✅ Successfully saved {len(data)} results to {output_file}")
    print(f"   You can open this file in Excel to view RAG performance.")

if __name__ == "__main__":
    inspect()
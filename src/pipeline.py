"""End-to-end pipeline orchestrator (Low Latency)."""

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List, Any, Optional
from tqdm import tqdm

from .retrieve import HybridRetriever, Passage
from .rerank import CrossEncoderReranker
from .pack import ContextPacker
from .answer import AnswerGenerator
from .tool_numeric import NumericComputer
from .token_tracker import TokenTracker
from .latency_profiler import LatencyProfiler
from .utils import load_json, save_jsonl, ensure_dir

class RAGPipeline:
    def __init__(
        self,
        index_dir: str,
        corpus_dir: str,
        output_dir: str = "results",
        device: str = "cpu"
    ):
        self.index_dir = Path(index_dir)
        self.output_dir = Path(output_dir)
        self.device = device
        
        print(f"Initializing RAG pipeline on {device}...")
        
        # 1. RETRIEVER
        self.retriever = HybridRetriever(
            index_dir=self.index_dir,
            alpha=0.5,
            use_rrf=True
        )
        
        # 2. RERANKER (L-6 for Speed)
        tuned_path = Path("results/reranker_tuned")
        if tuned_path.exists() and any(tuned_path.iterdir()):
            print(f"Loading TUNED reranker from {tuned_path}")
            reranker_model = str(tuned_path)
        else:
            reranker_model = "cross-encoder/ms-marco-MiniLM-L-6-v2"
            
        self.reranker = CrossEncoderReranker(
            model_name=reranker_model,
            device=device
        )
        
        # 3. PACKER
        self.packer = ContextPacker(budget=512)
        
        # 4. GENERATOR (Small for Speed)
        self.answerer = AnswerGenerator(
            extractive_model="google/flan-t5-small",
            abstractive_model="google/flan-t5-small",
            device=device
        )
        
        self.numeric_tool = NumericComputer(corpus_dir=str(corpus_dir))
        self.token_tracker = TokenTracker(output_path=str(self.output_dir / "costs.json"))
        self.profiler = LatencyProfiler()
        
    def process_question(self, question: Dict[str, Any]) -> Dict[str, Any]:
        query = question['question']
        question_id = question.get('question_id', 'unknown')
        
        # A. Numeric Check
        if self.numeric_tool.is_numeric(query):
            res = self.numeric_tool.compute(query)
            if res.operation != "error" and res.operation != "none":
                return {
                    "question_id": question_id, "question": query, "answer": str(res.value),
                    "citations": [c.to_dict() for c in res.citations], "mode": "numeric"
                }

        # B. RAG Flow
        # 1. Retrieve
        passages = self.retriever.retrieve(query, top_k=20)
        
        if not passages:
            return {"question_id": question_id, "answer": "No info found.", "citations": []}

        # 2. Rerank (Top 3 - The Critical Speed Fix)
        with self.profiler.profile("reranking"):
            reranked = self.reranker.rerank(query, passages, top_k=3)
        
        # 3. Pack
        with self.profiler.profile("packing"):
            packed = self.packer.pack(reranked, query)
        
        # 4. Generate
        with self.profiler.profile("generation"):
            answer = self.answerer.generate(query, packed)
        
        return {
            "question_id": question_id,
            "question": query,
            "answer": answer.text,
            "citations": [c.to_dict() for c in answer.citations],
            "mode": answer.mode,
            "context_tokens": packed.total_tokens
        }

    def run(self, qna_file: Path, output_file: Path, limit: Optional[int] = None):
        questions = load_json(qna_file)
        if limit: questions = questions[:limit]
        results = []
        for q in tqdm(questions):
            try:
                results.append(self.process_question(q))
            except Exception as e:
                print(f"Error processing {q.get('question_id')}: {e}")
                results.append({"question_id": q.get('question_id'), "answer": "Error"})
        save_jsonl(results, output_file)
        self.profiler.save(self.output_dir / "latency.json")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--corpus', required=True)
    ap.add_argument('--qna', required=True)
    ap.add_argument('--index', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--device', default='cpu')
    args = ap.parse_args()
    pipeline = RAGPipeline(args.index, args.corpus, Path(args.out).parent, args.device)
    pipeline.run(Path(args.qna), Path(args.out))

if __name__ == "__main__":
    main()
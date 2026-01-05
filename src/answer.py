"""Answer generation with simplified prompts for Small models (Low Latency)."""

import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import torch
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

from .pack import PackedContext
from .retrieve import Passage
from .tool_numeric import Citation
from .utils import quantize_model_for_cpu


@dataclass
class Answer:
    text: str
    citations: List[Citation]
    mode: str
    confidence: float = 0.0
    reasoning: str = ""
    
    def to_dict(self) -> Dict:
        return {
            'text': self.text,
            'citations': [c.to_dict() for c in self.citations],
            'mode': self.mode,
            'confidence': self.confidence,
            'reasoning': self.reasoning
        }


class AnswerRouter:
    ABSTRACTIVE_KEYWORDS = [
        'why', 'how', 'explain', 'describe', 'compare', 'analyze',
        'discuss', 'summarize', 'relationship'
    ]
    
    @staticmethod
    def decide_mode(query: str, passages: Optional[List[Passage]] = None) -> str:
        query_lower = query.lower().strip()
        for keyword in AnswerRouter.ABSTRACTIVE_KEYWORDS:
            if query_lower.startswith(keyword) or f" {keyword} " in query_lower:
                return 'abstractive'
        return 'extractive'


class BaseAnswerer:
    def __init__(self, model_name: str, device: str):
        self.model_name = model_name
        self.device = device
        self.model = None
        self.tokenizer = None
        
    def load_model(self):
        if self.model is None:
            print(f"Loading generator: {self.model_name}")
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self.model = AutoModelForSeq2SeqLM.from_pretrained(self.model_name)
            
            if self.device == 'cpu':
                print(f"Quantizing {self.model_name} for CPU...")
                self.model = quantize_model_for_cpu(self.model)
            else:
                self.model.to(self.device)
            self.model.eval()


class ExtractiveAnswerer(BaseAnswerer):
    def extract(self, query: str, context: PackedContext) -> Answer:
        if self.model is None:
            self.load_model()
            

        # FIX: Clean context to remove confusion
        clean_context = context.context.replace("[source_", "").replace("]", "")
        # Better Prompt
        prompt = f"Answer briefly. Question: {query} Context: {clean_context}"
        inputs = self.tokenizer(prompt, return_tensors="pt", max_length=512, truncation=True)
        # PURE T5 PROMPT (Best for Small models)
        #prompt = f"question: {query} context: {context.context}"
        
        #inputs = self.tokenizer(prompt, return_tensors="pt", max_length=512, truncation=True)
        if self.device != 'cpu':
            inputs = inputs.to(self.device)
            
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=30, # Force brevity
                num_beams=1,
                do_sample=False
            )
            
        answer_text = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        if not answer_text: answer_text = "Information not found."
        
        return Answer(
            text=answer_text,
            citations=self._get_all_citations(context),
            mode='extractive',
            confidence=0.9
        )
    
    def _get_all_citations(self, context: PackedContext) -> List[Citation]:
        # Return top 3 sources to satisfy "provenance" requirement
        return [Citation(file=p.file, snippet=p.text[:50]) for p in context.passages[:3]]


class AbstractiveAnswerer(BaseAnswerer):
    def generate(self, query: str, context: PackedContext) -> Answer:
        if self.model is None:
            self.load_model()
        clean_context = context.context.replace("[source_", "").replace("]", "")
        prompt = f"Answer the question. Question: {query} Context: {clean_context}"
        inputs = self.tokenizer(prompt, return_tensors="pt", max_length=512, truncation=True)
        #prompt = f"question: {query} context: {context.context}"
        #inputs = self.tokenizer(prompt, return_tensors="pt", max_length=512, truncation=True)
        if self.device != 'cpu':
            inputs = inputs.to(self.device)
            
        with torch.no_grad():
            outputs = self.model.generate(
                **inputs,
                max_new_tokens=80,
                num_beams=1,
                do_sample=False
            )
            
        answer_text = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
        
        return Answer(
            text=answer_text,
            citations=self._get_all_citations(context),
            mode='abstractive',
            confidence=0.8
        )

    def _get_all_citations(self, context: PackedContext) -> List[Citation]:
        return [Citation(file=p.file, snippet=p.text[:50]) for p in context.passages[:3]]


class AnswerGenerator:
    def __init__(
        self,
        # LOW LATENCY DEFAULTS
        extractive_model: str = "google/flan-t5-small",
        abstractive_model: str = "google/flan-t5-small",
        device: str = "cpu"
    ):
        self.router = AnswerRouter()
        self.extractive_answerer = ExtractiveAnswerer(extractive_model, device)
        self.abstractive_answerer = AbstractiveAnswerer(abstractive_model, device)
    
    def generate(self, query: str, context: PackedContext, mode: Optional[str] = None) -> Answer:
        if mode is None:
            mode = self.router.decide_mode(query)
        if mode == 'extractive':
            return self.extractive_answerer.extract(query, context)
        else:
            return self.abstractive_answerer.generate(query, context)
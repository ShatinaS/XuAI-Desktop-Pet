import os
import re
import math
from typing import List, Dict


class KnowledgeBase:
    """基于 BM25 的轻量级 RAG 检索知识库（纯标准库实现，无需额外依赖）。

    工作流程（RAG）：
    - 存储：data/knowledge.txt，每行一条知识，作为一个检索文档；
    - 检索：中英文混合分词 + BM25 打分，返回与用户问题最相关的若干条；
    - 生成：检索结果由 ai_chat 注入系统提示词（get_context），辅助模型作答。
    """

    # BM25 超参数：K1 控制词频饱和度，B 控制文档长度归一化强度
    K1 = 1.5
    B = 0.75

    def __init__(self, knowledge_file: str = "data/knowledge.txt"):
        self.knowledge_file = knowledge_file
        self.knowledge_data: List[str] = []
        # BM25 索引结构（由 _build_index 填充）
        self._tf: List[Dict[str, int]] = []
        self._idf: Dict[str, float] = {}
        self._doc_len: List[int] = []
        self._avgdl: float = 0.0
        self._n: int = 0
        self.load_knowledge()

    # ---------- 存储 ----------
    def load_knowledge(self):
        """从文件加载知识（每行一条），文件不存在时创建空文件，随后构建索引。"""
        if not os.path.exists(self.knowledge_file):
            dir_name = os.path.dirname(self.knowledge_file)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            with open(self.knowledge_file, 'w', encoding='utf-8') as f:
                f.write("")
        else:
            with open(self.knowledge_file, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if content:
                    self.knowledge_data = [line for line in content.split('\n') if line.strip()]
        self._build_index()

    def add_knowledge(self, text: str):
        """新增一条知识并落盘、重建索引。"""
        text = text.strip()
        if not text:
            return
        self.knowledge_data.append(text)
        self._save_knowledge()
        self._build_index()

    def delete_knowledge(self, index: int):
        """按索引删除一条知识并落盘、重建索引。"""
        if 0 <= index < len(self.knowledge_data):
            self.knowledge_data.pop(index)
            self._save_knowledge()
            self._build_index()

    def clear_all(self):
        """清空全部知识并落盘、重建索引。"""
        self.knowledge_data.clear()
        self._save_knowledge()
        self._build_index()

    def _save_knowledge(self):
        dir_name = os.path.dirname(self.knowledge_file)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        with open(self.knowledge_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.knowledge_data))

    # ---------- 分词 ----------
    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """中英文混合分词：英文/数字词整体保留，中文按单字 + 相邻二元组切分。

        二元组（bigram）能在不引入分词库的情况下，较好地表征中文词语，
        显著提升中文检索的召回率。
        """
        text = text.lower()
        tokens: List[str] = []
        # 连续的英文/数字作为一个词
        tokens.extend(re.findall(r'[a-z0-9]+', text))
        # 每段连续中文：单字 + 二元组
        for seg in re.findall(r'[\u4e00-\u9fff]+', text):
            tokens.extend(seg)
            tokens.extend(seg[i:i + 2] for i in range(len(seg) - 1))
        return tokens

    # ---------- 索引 ----------
    def _build_index(self):
        """构建 BM25 倒排统计：每篇文档词频、文档长度、平均长度、IDF。"""
        self._n = len(self.knowledge_data)
        self._tf = []
        self._doc_len = []
        df: Dict[str, int] = {}
        for knowledge in self.knowledge_data:
            tokens = self._tokenize(knowledge)
            self._doc_len.append(len(tokens))
            freq: Dict[str, int] = {}
            for t in tokens:
                freq[t] = freq.get(t, 0) + 1
            self._tf.append(freq)
            # 文档频率：一个词在一篇文档中无论出现几次都只计 1
            for t in freq:
                df[t] = df.get(t, 0) + 1
        self._avgdl = (sum(self._doc_len) / self._n) if self._n else 0.0
        self._idf = {
            term: math.log(1 + (self._n - f + 0.5) / (f + 0.5))
            for term, f in df.items()
        }

    def _bm25_score(self, query_tokens: List[str], doc_idx: int) -> float:
        """计算单篇文档对查询的 BM25 相关性得分。"""
        score = 0.0
        tf = self._tf[doc_idx]
        dl = self._doc_len[doc_idx]
        norm = self._avgdl if self._avgdl else 1.0
        for term in query_tokens:
            freq = tf.get(term)
            if not freq:
                continue
            idf = self._idf.get(term, 0.0)
            denom = freq + self.K1 * (1 - self.B + self.B * (dl / norm))
            score += idf * (freq * (self.K1 + 1)) / denom
        return score

    # ---------- 检索 ----------
    def search(self, query: str, top_k: int = 3, min_score: float = 0.1) -> List[str]:
        """BM25 检索最相关的 top_k 条知识，低于 min_score 的视为不相关而过滤。"""
        if not self.knowledge_data:
            return []
        query_tokens = self._tokenize(query)
        if not query_tokens:
            return []
        scored = []
        for i in range(self._n):
            s = self._bm25_score(query_tokens, i)
            if s >= min_score:
                scored.append((s, i))
        scored.sort(reverse=True, key=lambda x: x[0])
        return [self.knowledge_data[i] for _, i in scored[:top_k]]

    def get_context(self, query: str, top_k: int = 3) -> str:
        """返回拼接好的检索上下文，供 ai_chat 注入系统提示词。"""
        results = self.search(query, top_k)
        return '\n'.join(results) if results else ""

    def get_all_knowledge(self) -> List[str]:
        return self.knowledge_data

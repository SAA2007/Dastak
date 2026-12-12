from __future__ import annotations

from difflib import SequenceMatcher
import json
import math
import re
from typing import Iterable

import boto3

from app.config import settings
from app.models import InventoryItem, PolicyChunk


def _tokenize(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    seen: set[str] = set()
    for tok in raw:
        for cand in (tok, tok[:-1] if len(tok) > 3 and tok.endswith("s") else ""):
            if cand and cand not in seen:
                seen.add(cand)
                out.append(cand)
    joined = re.sub(r"\s+", "", text.lower())
    for compound in ("10000mah", "powerbank", "colddrink"):
        if compound in joined and compound not in seen:
            seen.add(compound)
            out.append(compound)
    return out


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _fuzzy_token_overlap(q_tokens: list[str], d_tokens: set[str]) -> float:
    """Counts exact matches + fuzzy matches (ratio >= 0.78) so minor typos still score."""
    if not q_tokens or not d_tokens:
        return 0.0
    hits = 0.0
    for qt in q_tokens:
        if qt in d_tokens:
            hits += 1.0
        elif len(qt) >= 4:
            best = max((SequenceMatcher(None, qt, dt).ratio() for dt in d_tokens if abs(len(dt) - len(qt)) <= 2), default=0.0)
            if best >= 0.78:
                hits += 0.85 * best
    return hits / max(1.0, math.sqrt(len(d_tokens)))


def _rrf_fuse(lex_ids: list[str], vec_ids: list[str], k: int = 60) -> dict[str, float]:
    """Reciprocal Rank Fusion (RRF) normalized to [0, 1] scale."""
    scores: dict[str, float] = {}
    max_possible = 2.0 / (k + 1)
    for rank, doc_id in enumerate(lex_ids, start=1):
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    for rank, doc_id in enumerate(vec_ids, start=1):
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return {doc_id: round(min(1.0, val / max_possible), 4) for doc_id, val in scores.items()}


class LightweightRAG:
    """
    Production Hybrid RAG Retriever:
    1) Fuzzy lexical + tag overlap + substring matching.
    2) Dense semantic cosine via Amazon Bedrock Cohere Embed v4 (batched warm cache).
    3) Reciprocal Rank Fusion (RRF) + minimum relevance cutoff to block irrelevant noise.
    """

    def __init__(self) -> None:
        self._embed_cache: dict[str, list[float]] = {}
        self._bedrock = None

    def _client(self):
        if self._bedrock is None:
            self._bedrock = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        return self._bedrock

    def _embed_batch(self, texts: list[str], input_type: str = "search_document") -> list[list[float] | None]:
        cleaned = [t[:1500] for t in texts]
        out: list[list[float] | None] = [self._embed_cache.get(f"{input_type}:{t}") for t in cleaned]
        missing_idx = [i for i, v in enumerate(out) if v is None]
        if not missing_idx:
            return out

        for start in range(0, len(missing_idx), 64):
            chunk_idx = missing_idx[start : start + 64]
            chunk_texts = [cleaned[i] for i in chunk_idx]
            try:
                body = json.dumps({"texts": chunk_texts, "input_type": input_type, "truncate": "RIGHT"})
                resp = self._client().invoke_model(
                    modelId=settings.bedrock_embed_model_id,
                    body=body,
                    contentType="application/json",
                    accept="application/json",
                )
                payload = json.loads(resp["body"].read().decode("utf-8"))
                embeddings = payload.get("embeddings")
                vecs: list[list[float]] | None = None
                if isinstance(embeddings, dict):
                    vecs = embeddings.get("float") or next(iter(embeddings.values()), None)
                elif isinstance(embeddings, list):
                    vecs = embeddings
                if vecs and len(vecs) == len(chunk_idx):
                    for idx, vec in zip(chunk_idx, vecs):
                        self._embed_cache[f"{input_type}:{cleaned[idx]}"] = vec
                        out[idx] = vec
            except Exception:
                break
        return out

    def _embed_text(self, text: str, input_type: str = "search_document") -> list[float] | None:
        return self._embed_batch([text], input_type=input_type)[0]

    def warm_embeddings(self, policies: Iterable[PolicyChunk], items: Iterable[InventoryItem]) -> int:
        docs: list[str] = []
        for pol in policies:
            docs.append(f"{pol.title} {pol.content} {' '.join(pol.tags)}")
        for itm in items:
            docs.append(f"{itm.name} {' '.join(itm.aliases)} {itm.category} {itm.vendor_name}")
        if not docs:
            return 0
        vecs = self._embed_batch(docs, input_type="search_document")
        return sum(1 for v in vecs if v is not None)

    def retrieve(
        self,
        query: str,
        policies: Iterable[PolicyChunk],
        top_k: int = 3,
        vendor_id: str | None = None,
        include_internal: bool = False,
        min_semantic: float = 0.24,
    ) -> list[tuple[PolicyChunk, float]]:
        policy_list = [p for p in policies if include_internal or p.visibility != "INTERNAL"]
        if not policy_list:
            return []

        q_tokens = _tokenize(query)
        q_low = query.lower().strip()
        q_vec = self._embed_text(query, input_type="search_query") if q_low else None
        doc_texts = [f"{p.title} {p.content} {' '.join(p.tags)}" for p in policy_list]
        doc_vecs = self._embed_batch(doc_texts, input_type="search_document") if q_vec is not None else [None] * len(policy_list)

        lex_scores: dict[str, float] = {}
        sem_scores: dict[str, float] = {}
        by_id: dict[str, PolicyChunk] = {}

        for pol, doc_text, d_vec in zip(policy_list, doc_texts, doc_vecs):
            by_id[pol.policy_id] = pol
            d_tokens = set(_tokenize(doc_text))
            tag_tokens = set(_tokenize(" ".join(pol.tags)))
            lex = _fuzzy_token_overlap(q_tokens, d_tokens) + 0.25 * _fuzzy_token_overlap(q_tokens, tag_tokens)
            if q_low and q_low in doc_text.lower():
                lex += 0.35
            lex_scores[pol.policy_id] = lex

            sem = max(0.0, _cosine(q_vec, d_vec)) if (q_vec is not None and d_vec is not None) else 0.0
            sem_scores[pol.policy_id] = sem

        # Cutoff: drop completely irrelevant noise chunks before RRF fusion
        eligible_ids = [
            pid for pid in by_id
            if lex_scores[pid] > 0.0 or sem_scores[pid] >= min_semantic
        ]
        if not eligible_ids:
            return []

        lex_ranked = sorted(eligible_ids, key=lambda pid: lex_scores[pid], reverse=True)
        vec_ranked = sorted(eligible_ids, key=lambda pid: sem_scores[pid], reverse=True)
        rrf_scores = _rrf_fuse([p for p in lex_ranked if lex_scores[p] > 0], [p for p in vec_ranked if sem_scores[p] > 0])

        results: list[tuple[PolicyChunk, float]] = []
        for pid in eligible_ids:
            pol = by_id[pid]
            vendor_boost = 0.08 if (vendor_id and pol.vendor_id in {vendor_id, "ALL"}) else 0.0
            final_score = round(min(1.0, rrf_scores.get(pid, 0.0) * 0.75 + sem_scores[pid] * 0.25 + vendor_boost), 4)
            results.append((pol, final_score))

        results.sort(key=lambda pair: pair[1], reverse=True)
        return results[:top_k]

    def retrieve_items_hybrid(
        self,
        query: str,
        items: Iterable[InventoryItem],
        vendor_id: str | None = None,
        top_k: int = 12,
        min_semantic: float = 0.29,
    ) -> list[tuple[InventoryItem, float]]:
        pool = [i for i in items if not vendor_id or i.vendor_id == vendor_id]
        if not pool:
            return []
        q_low = query.lower().strip()
        if not q_low:
            return [(i, 1.0) for i in sorted(pool, key=lambda x: x.price_pkr)[:top_k]]

        q_tokens = _tokenize(query)
        q_vec = self._embed_text(query, input_type="search_query")
        doc_texts = [f"{i.name} {' '.join(i.aliases)} {i.category} {i.vendor_name}" for i in pool]
        doc_vecs = self._embed_batch(doc_texts, input_type="search_document") if q_vec is not None else [None] * len(pool)

        lex_scores: dict[str, float] = {}
        sem_scores: dict[str, float] = {}
        by_id: dict[str, InventoryItem] = {}

        for itm, doc_text, d_vec in zip(pool, doc_texts, doc_vecs):
            by_id[itm.item_id] = itm
            d_tokens = set(_tokenize(doc_text))
            lex = _fuzzy_token_overlap(q_tokens, d_tokens)
            if q_low in doc_text.lower():
                lex += 0.6
            # Strong alias substring check for exact food keywords like 'coke', 'zinger', 'biryani'
            if any(q_low == a.lower() or a.lower() in q_low for a in itm.aliases):
                lex += 0.45
            lex_scores[itm.item_id] = lex
            sem_scores[itm.item_id] = max(0.0, _cosine(q_vec, d_vec)) if (q_vec is not None and d_vec is not None) else 0.0

        eligible_ids = [
            iid for iid in by_id
            if lex_scores[iid] > 0.0 or sem_scores[iid] >= min_semantic
        ]
        if not eligible_ids:
            return []

        lex_ranked = [i for i in sorted(eligible_ids, key=lambda iid: lex_scores[iid], reverse=True) if lex_scores[i] > 0]
        vec_ranked = [i for i in sorted(eligible_ids, key=lambda iid: sem_scores[iid], reverse=True) if sem_scores[i] > 0]
        rrf_scores = _rrf_fuse(lex_ranked, vec_ranked)

        scored: list[tuple[InventoryItem, float]] = []
        for iid in eligible_ids:
            # Exact/fuzzy lexical match gets strong weight + semantic boosts conceptual paraphrases
            score = round(rrf_scores.get(iid, 0.0) * 0.6 + lex_scores[iid] * 0.4 + sem_scores[iid] * 0.25, 4)
            scored.append((by_id[iid], score))

        scored.sort(key=lambda pair: (-pair[1], pair[0].price_pkr))
        return scored[:top_k]


rag_engine = LightweightRAG()

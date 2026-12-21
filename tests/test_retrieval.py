import unittest

from deskpilot.retrieval import (
    Chunk,
    InMemoryVectorStore,
    _cosine_similarity,
    chunk_docs,
    search_docs,
)

DOCS = [
    {"id": "a", "title": "Doc A", "category": "x", "body": "alpha text"},
    {"id": "b", "title": "Doc B", "category": "x", "body": "beta text"},
]


class ChunkDocsTests(unittest.TestCase):
    def test_one_chunk_per_doc_preserving_order(self):
        chunks = chunk_docs(DOCS)
        self.assertEqual(
            chunks,
            [
                Chunk(id="a", doc_id="a", doc_title="Doc A", text="alpha text"),
                Chunk(id="b", doc_id="b", doc_title="Doc B", text="beta text"),
            ],
        )


class ChunkPageTests(unittest.TestCase):
    def test_a_chunk_has_no_page_unless_it_comes_from_a_pdf(self):
        self.assertIsNone(Chunk(id="a", doc_id="a", doc_title="A", text="t").page)
        self.assertEqual(Chunk(id="a", doc_id="a", doc_title="A", text="t", page=3).page, 3)


class CosineSimilarityTests(unittest.TestCase):
    def test_zero_vector_is_zero_similarity_not_division_by_zero(self):
        self.assertEqual(_cosine_similarity([0.0, 0.0], [1.0, 0.0]), 0.0)


class InMemoryVectorStoreTests(unittest.TestCase):
    def test_search_ranks_by_cosine_similarity_descending(self):
        store = InMemoryVectorStore()
        store.upsert(chunk_docs(DOCS), [[1.0, 0.0], [0.0, 1.0]])

        results = store.search([1.0, 0.0], top_k=2)

        self.assertEqual([r.chunk.id for r in results], ["a", "b"])
        self.assertAlmostEqual(results[0].similarity, 1.0)
        self.assertAlmostEqual(results[1].similarity, 0.0)

    def test_search_respects_top_k(self):
        store = InMemoryVectorStore()
        store.upsert(chunk_docs(DOCS), [[1.0, 0.0], [0.9, 0.1]])

        results = store.search([1.0, 0.0], top_k=1)

        self.assertEqual(len(results), 1)


class InMemoryVectorStoreUpdateTests(unittest.TestCase):
    def _chunk(self, chunk_id, doc_id):
        return Chunk(id=chunk_id, doc_id=doc_id, doc_title=doc_id, text=chunk_id)

    def test_upsert_adds_to_what_is_already_stored(self):
        store = InMemoryVectorStore()
        store.upsert([self._chunk("a", "doc-a")], [[1.0, 0.0]])
        store.upsert([self._chunk("b", "doc-b")], [[0.0, 1.0]])

        results = store.search([1.0, 1.0], top_k=5)

        self.assertEqual(sorted(r.chunk.id for r in results), ["a", "b"])

    def test_upsert_replaces_a_chunk_with_the_same_id(self):
        store = InMemoryVectorStore()
        store.upsert([self._chunk("a", "doc-a")], [[1.0, 0.0]])
        store.upsert([self._chunk("a", "doc-a")], [[0.0, 1.0]])

        (result,) = store.search([0.0, 1.0], top_k=5)

        self.assertAlmostEqual(result.similarity, 1.0)

    def test_delete_doc_removes_every_chunk_of_that_doc_and_only_that_doc(self):
        store = InMemoryVectorStore()
        store.upsert(
            [self._chunk("a1", "doc-a"), self._chunk("a2", "doc-a"), self._chunk("b1", "doc-b")],
            [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]],
        )

        store.delete_doc("doc-a")

        self.assertEqual([r.chunk.id for r in store.search([1.0, 0.0], top_k=5)], ["b1"])

    def test_deleting_a_doc_that_is_not_there_does_nothing(self):
        store = InMemoryVectorStore()
        store.delete_doc("nope")


class SearchDocsTests(unittest.TestCase):
    def _store_with(self, embeddings):
        store = InMemoryVectorStore()
        store.upsert(chunk_docs(DOCS), embeddings)
        return store

    def test_confident_result_returns_ranked_chunks(self):
        store = self._store_with([[1.0, 0.0], [0.0, 1.0]])

        result = search_docs(
            "query", store, embed_fn=lambda texts: [[1.0, 0.0] for _ in texts], threshold=0.5
        )

        self.assertTrue(result.confident)
        self.assertEqual(result.chunks[0].chunk.doc_title, "Doc A")

    def test_weak_top_similarity_is_not_confident(self):
        store = self._store_with([[1.0, 0.0], [0.0, 1.0]])

        result = search_docs(
            "query", store, embed_fn=lambda texts: [[-1.0, 0.0] for _ in texts], threshold=0.5
        )

        self.assertFalse(result.confident)
        self.assertEqual(result.chunks, [])

    def test_embeds_only_the_query_not_the_docs(self):
        calls = []

        def embed_fn(texts):
            calls.append(list(texts))
            return [[1.0, 0.0] for _ in texts]

        store = self._store_with([[1.0, 0.0], [0.0, 1.0]])
        search_docs("How do I rotate a key?", store, embed_fn=embed_fn)

        self.assertEqual(calls, [["How do I rotate a key?"]])


if __name__ == "__main__":
    unittest.main()

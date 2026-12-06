"""Additional tests authored for Practice 9."""
import unittest
import numpy as np
from student import ShardedVectorStore, Unavailable, TransactionAborted


class ExtraTests(unittest.TestCase):
    def test_two_consecutive_failures_and_repair(self):
        store = ShardedVectorStore(["a", "b", "c", "d"], 4)
        doc = "record"
        store.upsert(doc, [1, 0, 0, 0], "v1")
        a, b, c = store.placement(doc)
        store.fail(a)
        store.fail(b)
        with self.assertRaises(Unavailable):
            store.upsert(doc, [0, 1, 0, 0], "v2")
        store.recover(a)
        self.assertEqual(store.get(doc), "v1")
        store.recover(b)
        self.assertEqual(store.get(doc), "v1")

    def test_zero_capacity_rejects_even_a_single_new_document(self):
        store = ShardedVectorStore(["a", "b", "c"], 2, capacity=0)
        with self.assertRaises(TransactionAborted):
            store.upsert("x", [1, 0], "x")
        self.assertTrue(all(not ids for ids in store.copies().values()))

    def test_tie_breaking_is_lexicographic(self):
        store = ShardedVectorStore(["a", "b", "c"], 2)
        store.upsert("z", [1, 0], "z")
        store.upsert("a", [1, 0], "a")
        self.assertEqual([d for d, _ in store.search([1, 0], 2)["results"]], ["a", "z"])

    def test_batch_replaces_existing_document_without_consuming_capacity(self):
        store = ShardedVectorStore(["a", "b", "c"], 2, capacity=1)
        store.upsert("x", [1, 0], "old")
        store.upsert_many([("x", [0, 1], "new")])
        self.assertEqual(store.get("x"), "new")
        self.assertTrue(all(len(ids) <= 1 for ids in store.copies().values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)

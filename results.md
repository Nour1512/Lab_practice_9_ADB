# Practice 9 — Assignment and Results

## What the practice was about

The practice was about building a small database that stores data across several computers instead of keeping everything on one computer.

For example, imagine we have five computers and 2,000 documents. We want to distribute the documents between the computers, keep backup copies, and make sure the system can still work if a computer goes offline.

## What I had to implement

### 1. Distribute the documents

I used consistent hashing to decide which computers should store each document.

- Documents are distributed between the available computers.
- Each document is assigned to three different computers.
- Virtual nodes help make the distribution more balanced.
- When a new computer joins, the system updates the document placement.

### 2. Keep backup copies

I stored three copies of each document on different computers.

This means that if one computer goes offline, the other copies may still be available.

I also added version numbers so the system can tell which copy contains the newest version of a document.

### 3. Insert a group of documents safely

I implemented a simple two-phase commit process for inserting multiple documents.

First, the system checks whether all the computers involved can accept their part of the batch. If they all agree, the documents are inserted. If one computer rejects the operation, the whole batch is cancelled.

This prevents only part of the batch from being inserted.

### 4. Handle computer failures

I added functions to simulate computers going offline and coming back.

When a computer recovers, the system checks its documents against the other available copies. If it has an older version, it gets updated with the newest one. This is called anti-entropy repair.

### 5. Search for similar documents

I implemented vector search using cosine similarity.

The system searches the available computers, combines their results, removes duplicate documents, and returns the most similar results.

### 6. Understand the CAP theorem

I also tested what happens when some computers become unavailable.

The main ideas are:

- **Consistency:** Getting the newest version of the data.
- **Availability:** The system can still respond to requests.
- **Partition tolerance:** The system can handle communication problems between computers.

The results showed that having at least one available copy does not always mean that the copy is the newest one.

---

## Results from the implementation

I ran the original tests and added four extra tests.

| Test | Result |
|---|---:|
| Original public tests | 17 passed |
| Additional tests | 4 passed |
| Total | **21 passed** |

I also ran the experiment successfully.

### Case 1 — Adding a new computer

I tested the placement of five documents before and after adding a sixth computer.

| Document | Before adding n6 | After adding n6 |
|---|---|---|
| doc0 | n1, n5, n4 | n1, n5, n4 |
| doc1 | n2, n3, n5 | n2, n3, n5 |
| doc2 | n5, n1, n2 | n5, n1, n2 |
| doc3 | n4, n2, n5 | n6, n4, n2 |
| doc4 | n1, n5, n4 | n1, n5, n4 |

Only doc3 changed its placement in this example. The new computer replaced one of its previous copies, while the other four documents stayed in the same places.

### Case 2 — Searching when a computer is offline

I tested two situations:

- If one computer goes offline but every document still has another available copy, the search can still return the results and `complete` is `True`.
- If all three copies of a document are unavailable, the search is incomplete and trying to get that document raises an `Unavailable` error.

This showed me that losing one computer does not necessarily mean losing access to its data, because other copies may still exist.

### Case 3 — Writing while one copy is offline

I first stored version 1 of a document on all three copies. Then I took one computer offline and wrote version 2.

The two available copies accepted version 2. When I read the document before recovery, the system returned version 2.

After the failed computer recovered, anti-entropy repair updated its old version 1 copy to version 2.

### Case 4 — A write rejected by the quorum

I used a replication factor of 3 and a write quorum of 2.

Then I made two of the three computers holding a document unavailable. Since only one copy was available, the system rejected the write.

I also checked that the rejected document was not stored on any replica.

### Case 5 — Cancelling a batch when a computer is full

I tested a batch insertion with a capacity limit of one document.

The batch needed more space than at least one computer had available, so that computer rejected the preparation phase.

The whole batch was cancelled. After the cancellation, all three computers still had no documents from that batch.

This confirmed that the system did not insert only part of the batch.

### Case 6 — CAP theorem and an old version

I tested a situation with three replicas and a write quorum of one.

First, all three copies stored the old version. Then I made two computers unavailable and wrote a new version to the remaining computer.

After that, I made the computer with the new version unavailable and recovered one of the computers that still had the old version.

The search returned the old version and reported `complete = True`.

This showed that `complete = True` only means that at least one copy is available. It does not guarantee that the available copy is the newest one.

---

## Experiment 1 — Consistent hashing and virtual nodes

I used 2,000 documents with 32-dimensional vectors, a replication factor of 3, and tested adding a fifth computer to a four-computer setup.

I compared 1, 16, and 128 virtual nodes per computer.

| Virtual nodes | Copies moved | Ideal movement | Max/average before | Max/average after |
|---:|---:|---:|---:|---:|
| 1 | 3.4% | 20% | 1.310 | 1.585 |
| 16 | 19.7% | 20% | 1.165 | 1.197 |
| 128 | 20.0% | 20% | 1.019 | 1.071 |

### What I noticed

With only one virtual node, the data distribution was very uneven. One computer had only 163 copies, while the others had around 1,900 copies each.

When I increased the number to 16, the distribution became more balanced and the amount of moved data got much closer to the expected 20%.

With 128 virtual nodes, the distribution was even better, and the movement was almost exactly 20%.

This showed me that using more virtual nodes helps distribute the data more evenly when adding a new computer.

## Experiment 2 — HNSW vector search

I tested HNSW approximate search using 2,000 documents, 32-dimensional vectors, four computers, and 20 query vectors.

I compared two values of `ef`.

| HNSW ef | Average Recall@10 | Average distance calculations per query |
|---:|---:|---:|
| 10 | 0.845 (84.5%) | 439.1 |
| 40 | 0.995 (99.5%) | 826.7 |

### What I noticed

When I increased `ef` from 10 to 40, the search became more accurate. Recall@10 increased from 84.5% to 99.5%.

However, the number of distance calculations also increased from around 439 to around 827 per query.

So, increasing `ef` gives better results, but it also makes the search do more work. This is the trade-off between search accuracy and computation.

## Final conclusion

From this practice, I learned how a distributed database can split data between computers and keep multiple copies so that it can handle failures.

The tests showed that the system could handle unavailable computers, reject writes when there were not enough available copies, cancel incomplete batch insertions, and repair old copies after recovery.

The experiments also showed that more virtual nodes improve data distribution, while increasing the HNSW `ef` value improves search accuracy but requires more distance calculations.

The implementation is a simple in-memory simulator for learning and testing these ideas. It does not use real network communication or permanent disk storage.

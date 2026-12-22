# Role-Aware RAG

A company document assistant that answers only from documents the user's role is allowed to read.

Ask *"What is the pay range for a Senior Engineer?"* as HR and you get the salary bands with their
source. Ask as an employee and you get "I can't find that in the documents you have access to."
The refusal never says that a restricted document exists.

HR can add a file on the page and choose who can read it: PDF, Word, PowerPoint, Excel, CSV, web page,
text or image. Text in scanned pages and in pictures inside documents is read too. The document is
searchable straight away, with no restart.

The 30 sample documents describe a fictional company, Brightleaf Systems.

## Run it

You need macOS or Linux, Python 3.9+ and Java 17+. The first start downloads the libraries, Python 3.12 and
about 160 MB of models into this folder and your Maven cache.

```bash
./run.sh
```

Open http://localhost:8080 and sign in as `employee`, `hr`, `finance` or `engineering`. The password
is `DEMO_PASSWORD` in the `.env` file that `run.sh` creates.

| Command | What it does |
|---|---|
| `./run.sh test` | Runs the Python and Java tests |
| `./run.sh evaluate` | Measures search and answers on the 50 held-out questions |
| `docker compose up --build` | Runs everything in containers, with a Qdrant server |

**Answer modes.** Without a key, the project uses free local models and quotes the best passage word
for word. Set `GEMINI_API_KEY` in `.env` to use Gemini for embeddings and written answers.

## How it works

### Adding a document

```mermaid
flowchart LR
  F[File] -->|HR picks the roles| X[Take apart in a separate process]
  X -->|text| C[Split into chunks]
  X -->|pictures and scans| O[Text recognition or Gemini]
  O --> C
  C --> E[Embed each chunk once]
  E --> Q[(Qdrant: vector + allowed roles)]
```

- A picture is turned into text, and that text is embedded. Free mode reads the words in it. With a
  Gemini key, charts, diagrams and photos are described as well.
- Uploaded files can be damaged or hostile. Each one is opened in its own process with a time limit
  and without the service's secrets, so a bad file can't stop the service.
- The type is taken from the content, never from the file name.
- Only HR can upload. The RAG service checks this from the signed token.
- The roles come only from the form. A title or a header inside the file can't change them.
- Uploading a document with the same title replaces it. A role that is no longer selected loses
  access at once.
- Uploads are saved in `uploads/`, so they are still there after a restart. Git ignores this folder.

### Answering a question

```mermaid
flowchart LR
  U[Browser] -->|sign in| G[Spring Boot gateway]
  G -->|signed token with the role| R[FastAPI service]
  R --> S[Search with role filter]
  S <--> Q[(Qdrant)]
  S --> K[Rerank]
  K -->|very weak match| N[Refuse]
  K --> A[Agent for the topic]
  A --> W[Answer with sources]
```

1. The gateway checks the password and signs a 30-minute token that contains the role.
2. The RAG service verifies the token. A role sent in the request body is ignored.
3. Qdrant runs a meaning search and a keyword search, both filtered by role.
4. A reranker reorders the results and scores them. After a very weak match the assistant refuses.
   After a weak match the free mode shows the passage, but says it isn't sure. Gemini reads the
   passages and decides for itself.
5. A router picks the company, HR, finance or engineering agent, which sets the instructions for
   the model.
6. The answer must cite a passage that was sent to the model. Otherwise it becomes a refusal.

## Results

Measured in local mode on an Apple silicon Mac, with Qdrant inside the process. Full output:
[evaluation/results-local.json](evaluation/results-local.json).

**Search**, on 36 held-out questions that have an answer:

| Method | hit@1 | hit@5 | MRR |
|---|---|---|---|
| Meaning search only | 0.833 | 1.000 | 0.910 |
| Meaning + keywords | 0.917 | 1.000 | 0.951 |
| Meaning + keywords + reranking | 0.917 | 1.000 | **0.958** |

A hit means the passage comes from the right document *and* contains the fact. With only 61 chunks,
a perfect hit@5 is easier than it would be on a real company's documents.

**Full system**, on all 50 held-out questions:

| Measure | Result |
|---|---|
| Restricted passages returned | **0 of 4,200** (70 questions × 4 roles × 3 methods × 5 passages) |
| Answer contains the right fact | 86% of 36 |
| Wrongly refused | 2 of 36 |
| Refused when no document has the answer | 6 of 7 |
| Refused when the role can't read the answer | 5 of 7 (the other 2 quoted an unrelated document the role can read) |
| Router picked the matching agent | 78% of 36 |
| Time per question | 219 ms median, 234 ms p95 |

**Gemini mode has not been measured yet.** Its code is tested with a fake client only. Run
`./run.sh evaluate` with a key to create `evaluation/results-gemini.json`. `MIN_SCORE` depends only on
the reranker, so it is the same in both modes. `SURE_SCORE` is used in free mode only.

### How the test was done

- 20 questions (`dev.json`) were used for tuning. 50 others (`test.json`) were used for the results.
  109 more (`tune.json`) were added later to choose the limits for refusing.
- The free mode first quoted one sentence and stated the right fact for 61% of the held-out
  questions. Quoting the whole passage did better on the tuning set (11 of 12, against 10), so it
  replaced the sentence. That idea came from seeing the first held-out result, so treat 86% as
  slightly optimistic.

## Larger test: 456 pages and pictures

The sample documents are small, so search was also measured on 44 Wikipedia articles (228,000 words,
5,078 chunks) with questions written by people, from the
[SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/) development set. A page is 500 words. Only a
chunk that contains the whole answer, at the place marked in the article, counts as a hit.

**Size.** The same 200 questions, with more and more other text around them:

| Pages | Chunks | hit@1 | hit@5 | Median search time |
|---|---|---|---|---|
| 66 | 733 | 0.750 | 0.940 | 236 ms |
| 103 | 1,144 | 0.745 | 0.940 | 268 ms |
| 261 | 2,902 | 0.740 | 0.935 | 268 ms |
| 456 | 5,078 | 0.735 | 0.930 | 346 ms |

Adding all 456 pages took 1.6 minutes.

**Method.** 500 questions on all 456 pages:

| Method | hit@1 | hit@5 | MRR |
|---|---|---|---|
| Meaning search only | 0.580 | 0.838 | 0.684 |
| Meaning + keywords | 0.682 | 0.926 | 0.784 |
| Meaning + keywords + reranking | **0.788** | **0.950** | **0.859** |

**Pictures.** Six articles (50 printed pages) were added in four forms, through the same code that
uploads use. The other 42 articles stayed in the collection. 240 questions:

| Form | Words read correctly | hit@1 | hit@5 | Time per page |
|---|---|---|---|---|
| Word file with normal text | 100% | 0.729 | 0.900 | 0.2 s |
| Clean scan | 99.7% | 0.742 | 0.908 | 4.1 s |
| Poor scan: crooked, blurred, noisy, 100 dpi | 98.3% | 0.696 | 0.867 | 3.3 s |
| Pictures inside a Word file | 99.9% | 0.733 | 0.908 | 4.3 s |

Clean scans lose nothing (a difference of 0.008 is two questions). Poor scans lose about 3 points. The
pages were made by a program. Handwriting, photos of paper and complex tables were not measured.

**Access.** Half the articles were for HR only. None of the 2,500 passages returned to an employee came
from them.

### Chunk size

Bigger chunks hold more text, so every size got the same amount to work with: the reranker reads
1,200 words, and the answer has to be in the first chunk, or in the first 240 words returned.

| Words per chunk | Sample documents, 77 questions | Wikipedia, 100 questions | Other Wikipedia articles, 100 questions |
|---|---|---|---|
| 30 | 69% / 99% | 69% / 95% | 56% / 87% |
| **60 (used)** | 82% / 97% | 83% / 97% | 75% / 87% |
| 120 | 88% / 96% | 86% / 96% | 80% / 90% |
| 240 | 88% / 88% | 84% / 84% | 78% / 78% |

*(first chunk / first 240 words)*

30 is too small and 240 is too big. Between 60 and 120 there is no clear winner: with 100 questions, a
difference of 3 to 5 points can be chance. 120 finds more in the first chunk, but shows twice as much
text. The size stays at 60, because a change would also mean choosing the refusal limits again. Full
output: [evaluation/results-chunks.json](evaluation/results-chunks.json).

### Knowing when it doesn't know

In the first version, the assistant refused only 27 of 100 questions that no document answers, and
showed an unrelated passage for the rest. A stricter limit fixed that here, but wrongly refused 7 of
the 36 answerable questions on the sample documents, up from 2. The scores of good and bad matches
overlap too much for one limit, so there are now two: refuse below -8, and warn between -8 and -4.

Both limits were chosen on other questions than the ones below:

| Questions | Number | Refused | Shown with a warning | Shown as an answer |
|---|---|---|---|---|
| Wikipedia, no document has the answer | 300 | 33% | 45% | **22%** (67% before) |
| Wikipedia, a document has the answer | 300 | 0% | 1% | 99% |
| Sample documents, no readable answer | 14 | 11 | 2 | 1 |
| Sample documents, readable answer | 36 | 2 | 5 | 29 |

So about 1 in 5 Wikipedia questions without an answer still gets an unrelated passage with no warning.
The 50 sample questions had already been used to reject the stricter limit, so they are not a fully
fresh check. Full output: [evaluation/results-refusal.json](evaluation/results-refusal.json).

To repeat this, download the questions as described in
[evaluation/squad.py](evaluation/squad.py), then run `.venv/bin/python -m evaluation.size`,
`.venv/bin/python -m evaluation.pictures`, `.venv/bin/python -m evaluation.refusal` and
`.venv/bin/python -m evaluation.chunks` (12 minutes).

## Decisions

| Decision | Why |
|---|---|
| Filter by role inside the search | Filtering afterwards means restricted text has already been loaded, and can leave too few results |
| The RAG service verifies the token itself | It stays safe if someone reaches it without the gateway |
| The router doesn't limit the search | On the tuning set, searching only the routed department cut hit@5 from 1.00 to 0.92 |
| A warning for weak matches, not a stricter refusal | A stricter limit hid right answers |
| Chunks of 60 words | 30 and 240 did worse, and 120 was not clearly better |
| One refusal message | Different messages would reveal which restricted documents exist |
| Each chunk is embedded once, with its roles stored next to it | A copy for each role would cost more, and the copies could get out of step |
| Pictures become text, not picture vectors | One search covers everything, and the source text can be checked |
| A document without roles fails to load | A missing line can never make a document public |

## Limits

- The four demo users share one password. A real system needs a user store or single sign-on, and a
  limit on sign-in attempts.
- A role change takes effect when the token expires, after up to 30 minutes.
- Each question is separate. The assistant doesn't remember earlier ones.
- There is no page for listing or deleting uploads. Delete the file in `uploads/` and restart.
- An upload can have 20 MB, 20,000 words, 100 pages and 20 pictures or scanned pages. A 20-page scan
  took 43 seconds, and pages full of small text can take twice as long.
- Not supported: old `.doc`, `.xls` and `.ppt` files, HEIC photos, video and audio.
- Not read: page headers and footers in Word, and charts drawn by Office. The page says how many charts and
  pictures couldn't be read.
- In free mode, a photo without writing can't be described. Text recognition can misread unusual fonts.
- The index is rebuilt at every start, so only one copy of the RAG service should run.
- The two services share one signing secret. With more services, use a public and private key pair.

## Project layout

| Path | Purpose |
|---|---|
| `rag/` | Python service: file and picture reading, chunking, search, agents, answers and API |
| `gateway/` | Spring Boot service: sign-in, tokens and the demo page |
| `documents/` | Company documents. The header of each file lists the roles that can read it |
| `evaluation/` | Questions, scoring, the larger test and all results |
| `tests/` | Python tests, and `smoke.py`, which checks the running containers on GitHub |

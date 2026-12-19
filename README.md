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
  K -->|score too low| N[Refuse]
  K --> A[Agent for the topic]
  A --> W[Answer with sources]
```

1. The gateway checks the password and signs a 30-minute token that contains the role.
2. The RAG service verifies the token. A role sent in the request body is ignored.
3. Qdrant runs a meaning search and a keyword search, both filtered by role.
4. A reranker reorders the results. If the best score is too low, the assistant refuses.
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
the reranker, so it is the same in both modes.

### How the test was done

- 20 questions (`dev.json`) were used for tuning. 50 others (`test.json`) were used for the results.
- The free mode first quoted one sentence and stated the right fact for 61% of the held-out
  questions. Quoting the whole passage did better on the tuning set (11 of 12, against 10), so it
  replaced the sentence. That idea came from seeing the first held-out result, so treat 86% as
  slightly optimistic.

## Decisions

| Decision | Why |
|---|---|
| Filter by role inside the search | Filtering afterwards means restricted text has already been loaded, and can leave too few results |
| The RAG service verifies the token itself | It stays safe if someone reaches it without the gateway |
| The router doesn't limit the search | On the tuning set, searching only the routed department cut hit@5 from 1.00 to 0.92 |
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
  took 43 seconds.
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
| `evaluation/` | Questions, scoring and results |
| `tests/` | Python tests |

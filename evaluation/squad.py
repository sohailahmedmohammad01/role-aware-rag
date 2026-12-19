"""Wikipedia articles and questions written by people, from the SQuAD 1.1 development set.

Download it once (4.9 MB, CC BY-SA 4.0). It is not stored in this repository:
  curl -L --create-dirs -o .benchmark/dev-v1.1.json \\
    https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json
"""
import json
from dataclasses import dataclass

from rag import config

PATH = config.ROOT / ".benchmark" / "dev-v1.1.json"
WORDS_PER_PAGE = 500


@dataclass(frozen=True)
class Question:
    text: str
    article: str
    answer: str
    start: int  # Position of the first and last word of the answer in the article.
    end: int


@dataclass(frozen=True)
class Article:
    name: str
    title: str
    paragraphs: list[str]
    questions: list[Question]

    @property
    def text(self) -> str:
        return "\n\n".join(self.paragraphs)


def load_articles() -> list[Article]:
    if not PATH.exists():
        raise SystemExit(__doc__)
    articles = []
    for item in json.loads(PATH.read_text(encoding="utf-8"))["data"]:
        name, paragraphs, questions, position = item["title"], [], [], 0
        for paragraph in item["paragraphs"]:
            context = paragraph["context"]
            for qa in paragraph["qas"]:
                answer = qa["answers"][0]
                start = position + len(context[: answer["answer_start"] + 1].split()) - 1
                end = start + len(answer["text"].split()) - 1
                questions.append(Question(qa["question"].strip(), name, answer["text"], start, end))
            paragraphs.append(context)
            position += len(context.split())
        articles.append(Article(name, name.replace("_", " "), paragraphs, questions))
    return articles

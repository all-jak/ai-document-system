"""The questions the evaluation asks, and how it judges the answers."""

from evaluation.questions import Question, ask, questions_about
from evaluation.synthetic import make_spec

LABELS = [make_spec(seed, "classic").label() for seed in range(60)]


def about(goods: str) -> Question:
    return Question("goods", goods, lambda label: goods in label["goods"])


def test_an_answer_is_judged_by_its_first_hit_and_by_all_of_them():
    corpus = [{"goods": "tea"}, {"goods": "tea"}, {"goods": "tea"}, {"goods": "ink"}]
    result = ask(about("tea"), [corpus[3], corpus[0], corpus[1]], corpus)
    assert result == {"first": False, "rank": 2, "shown": 3, "right": 2, "possible": 3}


def test_an_answer_may_be_empty():
    result = ask(about("tea"), [], [{"goods": "ink"}])
    assert result == {"first": False, "rank": None, "shown": 0, "right": 0, "possible": 0}


def test_every_kind_of_question_is_asked():
    questions = questions_about(LABELS, seed=1)
    kinds = {question.kind for question in questions}
    assert kinds == {"number", "supplier", "amount", "goods", "other words", "unrelated"}
    for question in questions:
        wanted = [label for label in LABELS if question.wanted(label)]
        if question.kind in ("number", "supplier", "amount"):
            assert wanted, question.text
        if question.kind == "unrelated":
            assert not wanted


def test_suppliers_of_documents_labelled_by_others_can_be_hits():
    """Their labels have the address in the same text, so nobody can ask for the name alone."""

    def labelled(name: str) -> dict:
        return {"supplier_name": {"name_and_address": f"{name}\n12 High Street\nLeeds"}}

    questions = questions_about([*LABELS, labelled("Somebody Else Ltd")], seed=1)
    suppliers = [question for question in questions if question.kind == "supplier"]
    assert all(isinstance(question.text, str) for question in suppliers)
    assert suppliers[0].wanted(labelled(suppliers[0].text))
    assert not suppliers[0].wanted(labelled("Somebody Else Ltd"))
    assert not suppliers[0].wanted({"document_type": "receipt"})


def test_the_goods_that_questions_are_about_exist():
    from evaluation.questions import GOODS, OTHER_WORDS
    from evaluation.synthetic import PRODUCTS

    names = {name for name, _ in PRODUCTS}
    assert {name for _, name in (*GOODS, *OTHER_WORDS)} <= names
    assert len({text for text, _ in OTHER_WORDS}) == len(OTHER_WORDS)

"""'What can I have instead of this?': only the programme's own options, never an invented swap."""
import pytest


def ask(chat, *messages, profile=None):
    results, cid = [], None
    for message in messages:
        r = chat.answer(message, cid, profile) if hasattr(chat, "answer") else None
        cid = r.conversation_id
        results.append(r)
    return results


def test_peanut_allergy_with_the_alternative_in_the_same_message(engine):
    r = ask(engine, "hi i am allergic to peanuts what alternative can i have for this")[-1]
    assert r.type == "food_alternative"
    assert "4 almonds and 4 walnuts" in r.answer and "soaked peanuts" not in r.answer
    assert not [c for c in r.checks if not c["passed"]]


def test_for_this_after_the_allergy_was_told(engine):
    r = ask(engine, "i am allergic to peanuts", "what alternative can i have for this")[-1]
    assert r.type == "food_alternative" and "4 almonds and 4 walnuts" in r.answer


def test_instead_of_a_named_food(engine):
    r = ask(engine, "what can i have instead of peanuts?")[-1]
    assert r.type == "food_alternative" and "4 almonds and 4 walnuts" in r.answer


def test_a_nut_allergy_too_leaves_no_option_and_says_to_ask_the_coach(engine):
    r = ask(engine, "what alternative can i have instead of peanuts?", profile={"allergies": ["peanut", "tree_nut"]})[-1]
    assert "ask your Dixit coach" in r.answer and "almond" not in r.answer.lower().replace("ask your dixit coach", "")


def test_a_food_with_no_approved_swap_is_not_invented(engine):
    r = ask(engine, "what can i have instead of curd?", profile={"allergies": ["milk"]})[-1]
    assert r.type == "food_alternative" and "don't have an approved alternative" in r.answer
    assert "soy" not in r.answer.lower() and "almond" not in r.answer.lower()
    assert not [c for c in r.checks if not c["passed"]]
    r = ask(engine, "alternative for chapati", profile={"allergies": []})[-1]
    assert "don't have an approved alternative" in r.answer


def test_the_food_asked_about_is_left_out_of_its_own_alternatives(engine):
    r = ask(engine, "what is an alternative to almonds?", profile={"allergies": []})[-1]
    assert "almond" not in r.answer.lower().split("instead")[-1] and "peanuts" in r.answer.lower()


def test_for_this_with_nothing_said_before_asks_which_food(engine):
    r = ask(engine, "what alternative can i have for this", profile={"allergies": []})[-1]
    assert "which food" in r.answer.lower()


def test_an_ordinary_instead_question_without_a_food_is_unchanged(engine):
    r = ask(engine, "what can i eat to reduce weight")[-1]
    assert r.type != "food_alternative"

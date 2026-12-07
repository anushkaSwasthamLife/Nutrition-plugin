"""'What can I have instead of this?': only the programme's own options, never an invented swap. A yes/no question about a food
("can I eat poha instead of rice") is not this: it keeps its own answer, so the programme's position is never dropped."""
from types import SimpleNamespace

import pytest

from dixit_answer.explain import explain_lines
from dixit_answer.understand import classify


def ask(chat, *messages, profile=None):
    results, cid = [], None
    for message in messages:
        r = chat.answer(message, cid, profile)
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


# ---------- review of PR 6: a question about a food keeps its allowed / not-allowed answer ----------

@pytest.mark.parametrize("message", ["can i eat poha instead of rice", "can i have jaggery instead of sugar",
                                     "is jaggery ok instead of sugar", "is peanut allowed instead of almonds",
                                     "meal replacement shake ok", "can i replace rice with poha"])
def test_a_yes_no_question_about_a_food_is_not_answered_as_an_alternative(engine, message):
    r = ask(engine, message)[-1]
    assert r.type != "food_alternative", message
    assert "don't have an approved alternative" not in r.answer


@pytest.mark.parametrize("message", ["what can i have instead of peanuts", "which can i eat instead of peanuts",
                                     "can you suggest an alternative to peanuts", "swap peanuts", "what can replace peanuts"])
def test_a_request_for_an_alternative_still_is_one(engine, message):
    assert ask(engine, message)[-1].type == "food_alternative", message


def test_classify_leaves_a_permission_question_alone(engine):
    index = engine.index
    foods = [f for f in index.foods if f in {"FOOD-PEANUT", "FOOD-ALMOND"}]
    assert classify("is it allowed instead of almonds", foods, index) != "food_alternative"
    assert classify("what alternative to almonds", foods, index) == "food_alternative"


def test_a_glucose_reading_with_an_alternative_question_is_still_a_reading(engine):
    r = ask(engine, "my sugar is 250, what can i have instead of rice")[-1]
    assert r.type == "reading_ack" and "250" in r.answer


def test_roman_hindi_is_not_read_as_an_alternative_yet(engine):
    """The Hinglish glossary has no 'ki jagah' (it needs a native speaker's review), so this stays the programme's answer for the
    food: never an invented swap."""
    r = ask(engine, "peanut ki jagah kya kha sakta hoon")[-1]
    assert r.type != "food_alternative" and "don't have an approved alternative" not in r.answer


# ---------- re-review of PR 6: a sweet or a fruit gets the programme's position before any alternative ----------

DIABETIC = {"allergies": [], "diet_type": "vegetarian", "conditions": ["type 2 diabetes"], "diabetes_status": "diabetic"}


@pytest.mark.parametrize("message", ["jaggery instead of sugar", "is jaggery a good alternative to sugar", "what about jaggery instead of sugar",
                                     "i will use jaggery instead of sugar", "honey as a substitute for sugar"])
def test_a_sweet_gets_the_programmes_position_before_the_alternative(engine, message):
    r = ask(engine, message, profile=DIABETIC)[-1]
    assert r.type == "food_alternative", message
    assert "reduce sugar and sweets" in r.answer, message
    assert r.answer.index("reduce sugar and sweets") < r.answer.index("approved alternative"), message
    assert r.answer.count("reduce sugar and sweets") == 1          # jaggery and sugar share one line


def test_a_fruit_gets_the_status_dependent_position_for_a_diabetic(engine):
    r = ask(engine, "what about mango instead of apple", profile=DIABETIC)[-1]
    assert r.type == "food_alternative"
    assert "no fruit and no sweets" in r.answer and "approved alternative" in r.answer
    assert r.answer.count("no fruit and no sweets") == 1
    assert not [c for c in r.checks if not c["passed"]]


def test_a_fruit_with_no_status_says_the_rule_depends_on_it(engine):
    r = ask(engine, "what about mango instead of apple", profile={"allergies": []})[-1]
    assert "depends on your diabetes status" in r.answer


def test_a_plain_allowed_food_gets_no_position_line(engine):
    r = ask(engine, "what can i have instead of peanuts", profile=DIABETIC)[-1]
    assert "reduce sugar" not in r.answer and "fruit" not in r.answer.lower() and "4 almonds and 4 walnuts" in r.answer


def test_the_position_categories_come_from_the_data(engine):
    assert engine.data.golden_rules["alternative_position_categories"] == ["sweet"]
    import inspect
    from dixit_answer.compose import Composer
    assert "sweet" not in inspect.getsource(Composer._alternative_block)


# ---------- review of PR 6: "for this" and the person's own filters ----------

def test_for_this_uses_only_the_allergy_not_the_diet(engine):
    """A vegetarian with no allergy and nothing said before is asked which food, never given egg alternatives."""
    r = ask(engine, "what alternative can i have for this", profile={"allergies": [], "diet_type": "vegetarian"})[-1]
    assert "which food" in r.answer.lower() and "egg" not in r.answer.lower()


def test_for_this_does_not_reach_back_to_an_old_food(engine):
    """Past the few turns any follow-up may look back (RECENT_TURNS), "for this" with nothing near asks which food."""
    r = ask(engine, "can i eat peanuts", *["write me a poem"] * 4, "what alternative can i have for this", profile={"allergies": []})[-1]
    assert "which food" in r.answer.lower()


def test_for_this_does_not_use_a_food_only_discussed_earlier(engine):
    """The last real question was about dal, so that is what "for this" means; an older food (peanuts) is not."""
    r = ask(engine, "can i eat peanuts", "calories in dal", "what alternative can i have for this", profile={"allergies": []})[-1]
    assert r.type == "food_alternative" and "dal" in r.answer.lower() and "almond" not in r.answer.lower()


def test_for_this_uses_the_food_of_the_answer_just_before(engine):
    r = ask(engine, "can i eat peanuts", "what alternative can i have for this", profile={"allergies": []})[-1]
    assert r.type == "food_alternative" and "4 almonds and 4 walnuts" in r.answer


# ---------- review of PR 6: wording from data, never an empty answer ----------

def heart_pack(engine, monkeypatch):
    from tests.test_programmes import add_pack
    return add_pack(engine, monkeypatch, "DR-HEART")


def test_a_programme_without_a_meal_order_says_there_is_no_alternative(engine, monkeypatch):
    doctor = heart_pack(engine, monkeypatch)
    r = engine.answer("what can i have instead of peanuts", None, {"allergies": []}, doctor_id=doctor)
    assert r.type == "food_alternative"
    assert "don't have an approved alternative for peanuts" in r.answer and "your Heart Care dietitian" in r.answer
    assert "dixit" not in r.answer.lower() and "almond" not in r.answer.lower()


def test_the_which_food_line_comes_from_data_for_every_programme(engine, monkeypatch):
    doctor = heart_pack(engine, monkeypatch)
    r = engine.answer("what alternative can i have for this", None, {"allergies": []}, doctor_id=doctor)
    assert "which food" in r.answer.lower() and "dixit" not in r.answer.lower()


def test_the_no_alternative_line_names_no_programme_in_code():
    import inspect
    from dixit_answer.compose import Composer
    source = inspect.getsource(Composer._alternative_block)
    assert "Dixit" not in source and "coach" not in source


def test_why_after_an_alternative_does_not_invent_a_reason():
    plan = SimpleNamespace(type="food_alternative")
    assert explain_lines(SimpleNamespace(facts=[], recipe=None), plan, None)["kind"] == "programme"

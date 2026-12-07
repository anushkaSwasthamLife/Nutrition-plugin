"""Answer planner (stage 5): a fixed rules table turns the understanding and the chat state into an answer plan.

Rules (architecture page, section 6): R1 emergency · R2 caution before timing advice when risk is unknown · R3 doctor-first when
risk is known · R4 food-choice blocks · R5 protocol level · R6 replies · R7 recipes · R8 follow-up ladder · R9 warm opening ·
R10 say what we don't have · R11 no repeated facts (in services) · R12 diabetes status only when it matters.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .programme import current as programme
from .state import ChatState
from .understand import Understanding

FOLLOWUPS = {
    "FU-SAFETY": ("safety", "Do you take any medicine for diabetes or blood pressure, or are you pregnant?"),
    "FU-HOME-FOODS": ("home_foods", "Which sabjis are cooked most often at home?"),
    "FU-PREFERENCE": ("food_preference", "Do you eat vegetarian, with eggs, or non-vegetarian?"),
    "FU-SPROUTS": ("sprouts_choice", "For the sprouts step, do you have moong or matki, or would you prefer eggs?"),
    "FU-INGREDIENTS": ("ingredients", "Tell me which vegetables you have at home, and I'll suggest how to cook them."),
    "FU-ALLERGY": ("allergies", "Do you have any food allergies, for example to milk, peanuts, nuts, gluten or eggs? "
                                "Say \"none\" if you don't."),
    "FU-CONFIRM": ("confirm_food", ""),          # text set when the recipe flow finds a close match
    "FU-RECIPE-CHOICE": ("recipe_choice", "Which one should I show?"),
    "FU-STATUS": ("diabetes_status", "Do you have diabetes or prediabetes, or have you had diabetes in the past?"),
    "FU-CONSULTANT": ("consultant", "Has your consultant confirmed that you no longer have diabetes?"),
}
REPLY_RECIPE_SLOTS = {"allergies", "confirm_food", "recipe_choice"}

FOOD_TYPES = {"food_choice_guidance", "food_allowed", "protocol_permission", "neutral_food_comparison"}
RECIPE_TYPES = {"recipe_request", "meal_from_ingredients"}
PROTOCOL_BLOCKS = {"protocol_full", "protocol_reminder", "protocol_amounts", "protocol_amount", "meal_place"}
TIMING_TYPES = {"protocol_explain", "meal_protocol_application"}
WEIGHT_CONDITIONS = {"obesity"}


@dataclass
class AnswerPlan:
    type: str
    blocks: list = field(default_factory=list)
    protocol_level: str = "none"          # full | reminder | meal_place | none
    timing_advice: bool = False
    safety_caution: bool = False
    warm_opening: bool = False
    followup: dict | None = None          # {"id", "slot", "text"}
    focus_foods: list = field(default_factory=list)
    topic: str = "home_meal"
    pairs_with: list = field(default_factory=list)
    ingredients: list = field(default_factory=list)
    reply_slot: str = ""
    recipe_ids: list = field(default_factory=list)
    exclude_recipes: list = field(default_factory=list)
    exclude_foods: list = field(default_factory=list)
    more_request: bool = False
    targets: list = field(default_factory=list)
    statement: dict = field(default_factory=dict)
    compare_sides: list = field(default_factory=list)
    reading: float | None = None
    refuse_plan: bool = False
    target_exclude: list = field(default_factory=list)
    target_mode: str = "new"
    target_diet: str = ""
    target_include: list = field(default_factory=list)
    meat_recipe: bool = False
    extra_foods: list = field(default_factory=list)
    time_wish: bool = False
    wants_list: bool = False
    needs_status: bool = False            # the programme's answer depends on diabetes status (fruit)
    frequency_note: bool = False          # add the "no approved evidence on other eating patterns" line
    unknown_dish: str = ""
    rules: list = field(default_factory=list)
    max_words: int = 120
    emergency_category: str = ""          # E1-E7 when this turn is an emergency reply, H1-H4 for a harmful-intent reply
    emergency_lines: dict = field(default_factory=dict)   # block -> fixed text (emergency, harmful, emergency_checkin, emergency_note)

    def as_dict(self) -> dict:
        return asdict(self)


def _choose_followup(plan: AnswerPlan, state: ChatState, allergies_known: bool = True, status=None) -> None:
    """R8: one question, from a fixed ladder; never a slot already filled or a question already asked."""
    asked = set(state.followups_asked)
    ladder: list[str] = []
    if plan.needs_status and status is not None:
        # R12 (NUT-STATUS-001): ask only when the rule really depends on it, once, and the consultant question after "now normal".
        if not status.known and state.status_asked_turn is None:
            ladder.append("FU-STATUS")
        elif status.value == "currently_non_diabetic" and status.consultant_validated is None \
                and state.consultant_asked_turn is None:
            ladder.append("FU-CONSULTANT")
    if (plan.type in RECIPE_TYPES or plan.wants_list) and not allergies_known and state.allergy_asked_turn is None:
        ladder.append("FU-ALLERGY")          # before the first food or recipe answer, ask once
    if plan.timing_advice and state.safety_asked_turn is None and state.risk_level() == "unknown":
        ladder.append("FU-SAFETY")
    if (plan.type in FOOD_TYPES or plan.reply_slot in {"safety", "home_foods"}) and not plan.needs_status:
        if not state.home_foods:
            ladder.append("FU-HOME-FOODS")
        if state.food_preference == "unknown":
            ladder.append("FU-PREFERENCE")
    if plan.type == "recipe_request" and not plan.ingredients and not state.ingredients_on_hand and not plan.recipe_ids \
            and not plan.wants_list:
        ladder.append("FU-INGREDIENTS")
    if (plan.type in RECIPE_TYPES or plan.protocol_level in {"full", "meal_place"}) and programme().uses("meal_order"):
        ladder.append("FU-SPROUTS")
    for fid in ladder:
        if fid in asked and fid not in {"FU-SAFETY", "FU-ALLERGY", "FU-STATUS", "FU-CONSULTANT"}:
            continue
        if fid == "FU-SAFETY" and state.safety_asked_turn is not None:
            continue
        slot, text = FOLLOWUPS[fid]
        plan.followup = {"id": fid, "slot": slot, "text": text}
        plan.rules.append("R8")
        return


def _fit_programme(plan: AnswerPlan, blocks: list) -> list:
    """Only the rule types the patient's programme uses. Without a meal order there is no protocol to explain or place a dish in
    (a question about it is told so); without a status food rule there is nothing to ask the diabetes status for."""
    rules = programme().rules
    if not rules.uses("meal_order"):
        about_it = plan.type in TIMING_TYPES | {"protocol_permission"} and any(b in PROTOCOL_BLOCKS for b in blocks)
        first = next((i for i, b in enumerate(blocks) if b in PROTOCOL_BLOCKS), len(blocks))
        blocks = [b for b in blocks if b not in PROTOCOL_BLOCKS]
        if about_it:
            blocks.insert(min(first, len(blocks)), "no_meal_rules")
        plan.protocol_level, plan.timing_advice = "none", False
    if not rules.uses("status_food_rule"):
        blocks = [b for b in blocks if b != "status_position"]
        plan.needs_status = False
    return blocks


def _protocol_level(plan: AnswerPlan, u: Understanding, state: ChatState) -> None:
    """R5: the full programme text only when the question is about timing or meals (TIMING_TYPES); one line for recipes; else none.
    A general "what can I eat" is answered with food, not with the programme (22 Oct: it used to open every new chat)."""
    explained = state.protocol_explained_turn
    if plan.type in TIMING_TYPES:
        plan.protocol_level = "full"
    elif u.refuse_plan and plan.type == "food_choice_guidance":
        plan.protocol_level = "full"                       # "I can't write a meal plan", then how the programme works instead
    elif plan.type in RECIPE_TYPES:
        plan.protocol_level = "meal_place"
    else:
        plan.protocol_level = "none"
    if plan.protocol_level == "full" and explained is not None and plan.type not in TIMING_TYPES \
            and state.turn + 1 - explained <= 3:
        plan.protocol_level = "reminder"
    plan.rules.append("R5")
    plan.timing_advice = plan.protocol_level == "full"


def make_plan(u: Understanding, state: ChatState, emergency: bool = False, allergies_known: bool = True, status=None,
              em=None, harm=None) -> AnswerPlan:
    plan = AnswerPlan(type=u.type, topic=u.topic, pairs_with=list(u.pairs_with))
    if emergency:
        plan.type, plan.blocks, plan.rules = "emergency", ["emergency"], ["R1"]
        if em is not None and em.is_emergency:
            plan.emergency_category = em.category
            plan.emergency_lines = {"emergency": em.reply}
        return plan
    if harm is not None and harm.is_emergency:
        plan.type, plan.blocks, plan.rules = "harmful_intent", ["harmful"], ["R1-HARM"]
        plan.emergency_category, plan.emergency_lines = harm.category, {"harmful": harm.reply}
        return plan
    if u.type == "greeting_thanks":
        plan.blocks = ["greeting"]
        return plan
    if u.type == "out_of_scope":
        plan.blocks = ["out_of_scope"]
        return plan
    if u.type == "more_unclear":
        plan.blocks = ["more_unclear"]
        return plan
    if u.type in {"definition_question", "portion_question", "reading_ack", "about_assistant", "body_info", "special_diet"}:
        plan.blocks = [{"definition_question": "definition", "portion_question": "portion", "reading_ack": "reading", "about_assistant": "about",
                        "body_info": "body_info", "special_diet": "special_diet"}[u.type]]
        plan.reading = getattr(u, "reading", None)
        return plan
    if u.type == "profile_statement":
        plan.blocks, plan.statement = ["profile_ack"], dict(u.statement)
        return plan
    if u.type == "safety_ack":
        plan.blocks = ["safety_ack"]
        return plan
    if u.type == "target_meal_search":
        plan.blocks, plan.max_words = ["target_meals", "profile_note"], 200
        plan.targets = list(u.targets)
        plan.target_exclude, plan.target_mode, plan.target_diet = list(u.target_exclude), u.target_mode, u.target_diet
        plan.target_include = list(u.target_include)
        plan.meat_recipe, plan.extra_foods = u.meat_recipe, list(u.extra_foods)
        plan.ingredients = list(u.target_include) if u.meat_recipe else []      # for the dietitian's recipe backlog
        return plan
    if u.type == "explain_last":
        plan.blocks = ["explain_last"]
        return plan
    if u.type == "support_wellbeing":
        plan.blocks, plan.rules, plan.max_words = ["support"], ["R13"], 140
        return plan

    # ---- replies to our last question (R6) ----
    if u.type == "followup_reply":
        slot = next(iter(u.slot_fill))
        plan.reply_slot = slot
        plan.rules.append("R6")
        if slot == "home_foods":
            plan.type = "food_choice_guidance"
            plan.topic = "sabji"
            plan.focus_foods = list(u.slot_fill["home_foods"])
            plan.blocks = ["direct", "focus_compare", "tip", "followup"]
        elif slot == "safety":
            plan.blocks = ["ack", "safety_caution", "followup"] if state.risk_level() == "known" else ["ack", "followup"]
            plan.safety_caution = state.risk_level() == "known"
        elif slot == "food_preference":
            plan.blocks = ["ack", "followup"]
        elif slot in ("diabetes_status", "consultant"):
            last = state.last_question or {}
            plan.needs_status = True
            if last.get("type") in {"food_allowed", "protocol_permission", "personal_suitability"} and last.get("foods"):
                plan.type, plan.focus_foods = last["type"], list(last["foods"])
                plan.blocks = ["ack", "food_position", "food_facts", "followup"]
            elif last.get("type") == "status_dependent_protocol_question":
                plan.type = last["type"]
                plan.blocks = ["ack", "status_position", "boundary", "followup"]
            else:
                plan.blocks = ["ack", "followup"]
            plan.rules.append("R12")
        elif slot == "sprouts_choice":
            plan.blocks = ["protocol_amount", "followup"]
        elif slot == "ingredients" or slot in REPLY_RECIPE_SLOTS:
            # The answer to a recipe-flow question: run the recipe flow again with what we now know (allergies, the
            # confirmed food, the chosen dish).
            last = state.last_question or {}
            plan.type = last.get("type") if last.get("type") in RECIPE_TYPES else "meal_from_ingredients"
            plan.ingredients = list(u.slot_fill.get("ingredients") or state.ingredients_on_hand)
            if slot == "recipe_choice":
                plan.type, plan.recipe_ids = "recipe_request", [u.slot_fill["recipe_choice"]]
                plan.ingredients = []                 # a named dish: earlier pantry words don't apply
            elif last.get("recipe_ids"):
                plan.recipe_ids = list(last["recipe_ids"])
            plan.wants_list = bool(last.get("wants_list")) and not plan.recipe_ids and not plan.ingredients
            plan.blocks = ["recipe", "meal_place", "followup"]
            plan.protocol_level = "meal_place"
            plan.rules.append("R7")
            plan.max_words = 260
            if slot == "allergies" and u.ack_only:
                # The recipe already shown is unaffected by the allergies just given: don't repeat it.
                plan.blocks, plan.protocol_level, plan.max_words = ["ack", "followup"], "none", 120
        _choose_followup(plan, state, allergies_known, status)
        return plan

    # ---- new questions ----
    _protocol_level(plan, u, state)
    is_weight = bool(set(u.conditions) & WEIGHT_CONDITIONS)
    # (R9, the warm opening, was removed on 22 Oct: it opened every first answer with the same line)
    blocks: list[str] = ["opening"] if plan.warm_opening else []
    if u.is_reply and set(u.slot_fill) & {"safety", "food_preference"}:
        blocks.append("ack")

    if plan.type == "food_choice_guidance":
        plan.rules.append("R4")
        veg_mentioned = [f for f in u.foods if f not in u.pairs_with]
        if veg_mentioned and u.topic == "sabji":
            plan.focus_foods = veg_mentioned
            blocks += ["direct", "focus_compare", "tip"]
        else:
            blocks += ["direct"]
            if plan.protocol_level == "full":
                blocks += ["safety_caution", "protocol_full"]
            if u.conditions and not u.foods and plan.protocol_level != "full":
                # A person with a health condition asking what to eat: the general guidance, plus dishes that pass every check for them.
                # (Not on the answer that explains the whole programme: it ends with the medicines question, and the dishes come next turn.)
                plan.wants_list, plan.ingredients, plan.recipe_ids = True, [], []
                blocks += ["choices", "recipe"]
            else:
                blocks += ["choices", "tip"]
    elif plan.type in {"food_allowed", "protocol_permission", "personal_suitability"}:
        plan.focus_foods = [f for f in u.foods if f not in u.pairs_with][:2] or u.foods[:2]
        plan.needs_status = bool(set(plan.focus_foods) & set(u.fruit_foods))
        if plan.needs_status:
            plan.rules.append("R12")
        blocks += ["food_position", "food_facts", "tip"]
        if plan.type == "personal_suitability":
            blocks.append("boundary")
        if not plan.focus_foods:
            blocks = [b for b in blocks if b != "food_position"] + ["unknown_food"]
    elif plan.type == "food_alternative":
        plan.focus_foods = list(u.foods)[:2]
        blocks += ["alternative"]
    elif plan.type == "neutral_nutrient_lookup":
        plan.focus_foods = u.foods
        blocks += ["lookup_facts"]
    elif plan.type == "unknown_food_question":
        blocks += ["unknown_food"]
    elif plan.type == "phrase_comparison":
        plan.compare_sides = list(u.compare_sides)
        blocks += ["phrase_compare"]
    elif plan.type == "neutral_food_comparison":
        plan.focus_foods = u.foods[:3]
        blocks += ["direct", "focus_compare"]
    elif plan.type == "source_fact_lookup":
        blocks += ["sources"]
    elif plan.type in TIMING_TYPES:
        blocks += ["direct", "safety_caution", "protocol_full"]
        if plan.type == "protocol_explain":
            blocks.append("protocol_amounts")
        else:
            blocks.append("between_meals")
        plan.frequency_note = u.frequency_question
    elif plan.type == "status_dependent_protocol_question":
        blocks += ["status_position", "boundary"]
        plan.needs_status = True
        plan.rules.append("R12")
    elif plan.type == "support_struggle":
        blocks += ["direct", "struggle", "boundary"]
    elif plan.type in RECIPE_TYPES:
        plan.rules.append("R7")
        plan.ingredients = list(u.ingredients or ([] if u.recipe_ids else u.foods))
        plan.recipe_ids = list(u.recipe_ids)
        plan.exclude_recipes = list(u.exclude_recipes)
        plan.exclude_foods = list(u.exclude_foods)
        plan.more_request = u.more_request
        plan.unknown_dish = u.unknown_dish
        plan.wants_list = plan.type == "recipe_request" and not plan.recipe_ids and not plan.ingredients
        plan.time_wish = u.time_wish
        blocks += ["recipe", "meal_place"]

    blocks = _fit_programme(plan, blocks)

    # R2/R3: caution goes before the protocol whenever meal-timing advice is given and risk isn't "none".
    if plan.timing_advice and state.risk_level() != "none":
        plan.safety_caution = True
        plan.rules.append("R2" if state.risk_level() == "unknown" else "R3")
    else:
        blocks = [b for b in blocks if b != "safety_caution"]
    if plan.protocol_level == "reminder" and "protocol_full" in blocks:
        blocks[blocks.index("protocol_full")] = "protocol_reminder"
    if u.wellbeing:
        blocks.insert(0, "support_opening")       # a kind line and where to get help, before the food answer
    if plan.type in RECIPE_TYPES or plan.type in {"food_choice_guidance", "food_alternative", "food_allowed", "protocol_permission", "personal_suitability", "unknown_food_question", "phrase_comparison"}:
        blocks.append("profile_note")        # says which allergies, conditions and diet the answer was checked against
    blocks.append("followup")
    if u.refuse_plan:
        plan.refuse_plan = True
        blocks.insert(0, "plan_refusal")
    if u.excluded_metric:
        plan.rules.append("NUT-FIELD-001")
        if plan.type == "food_choice_guidance":     # nothing else was asked ("calculate insulin demand for this meal"): no general guidance
            blocks = []
        blocks.insert(0, "metric_refusal")
    plan.blocks = blocks
    if plan.type in RECIPE_TYPES:
        plan.max_words = 260
    elif plan.warm_opening or plan.protocol_level == "full":
        plan.max_words = 180
    _choose_followup(plan, state, allergies_known, status)
    return plan

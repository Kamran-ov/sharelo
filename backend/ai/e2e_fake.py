"""Claude for E2E mode only (`client._http` takes this when `settings.E2E`): the real SDK, and an
answer written here. Nothing leaves the machine, whatever key is set.

For a receipt (095): 40 lines, six of them unsure. "Milk", "Bread" and "Tomatoes" are on the list of
`e2e_reset --with-shopping`, and "Butter" is at home.
"""

import json

import httpx2

_SURE = [
    ("LATTE INTERO 1L", "Milk", 2, "1", "l"),
    ("PANE CASERECCIO", "Bread", 1, "", "none"),
    ("POMODORI GRAPPOLO", "Tomatoes", 1, "0.840", "kg"),
    ("BURRO 250G", "Butter", 1, "250", "g"),
    ("PENNE RIGATE 500G", "Penne", 3, "500", "g"),
    ("RISO CARNAROLI 1KG", "Risotto rice", 1, "1", "kg"),
    ("UOVA FRESCHE X6", "Eggs", 1, "6", "piece"),
    ("MOZZARELLA 125G", "Mozzarella", 2, "125", "g"),
    ("YOGURT BIANCO", "Plain yogurt", 4, "125", "g"),
    ("PARMIGIANO REGG.", "Parmesan", 1, "0.312", "kg"),
    ("PROSCIUTTO COTTO", "Cooked ham", 1, "120", "g"),
    ("PETTO POLLO", "Chicken breast", 1, "0.540", "kg"),
    ("MACINATO BOVINO", "Minced beef", 1, "400", "g"),
    ("SALMONE FETTE", "Salmon slices", 1, "200", "g"),
    ("ZUCCHINE", "Courgettes", 1, "0.620", "kg"),
    ("CAROTE 1KG", "Carrots", 1, "1", "kg"),
    ("CIPOLLE DORATE", "Onions", 1, "1", "kg"),
    ("AGLIO", "Garlic", 1, "", "none"),
    ("PATATE 2KG", "Potatoes", 1, "2", "kg"),
    ("INSALATA MISTA", "Mixed salad", 1, "150", "g"),
    ("MELE GOLDEN", "Apples", 1, "1.120", "kg"),
    ("BANANE", "Bananas", 1, "0.930", "kg"),
    ("LIMONI RETE", "Lemons", 1, "500", "g"),
    ("PISELLI SURG. 750G", "Frozen peas", 1, "750", "g"),
    ("PASSATA POMOD.", "Tomato purée", 3, "700", "g"),
    ("TONNO OLIO 3X80", "Tinned tuna", 3, "80", "g"),
    ("FAGIOLI BORLOTTI", "Borlotti beans", 2, "400", "g"),
    ("OLIO EXTRAV. 1L", "Olive oil", 1, "1", "l"),
    ("CAFFE MACINATO", "Ground coffee", 1, "250", "g"),
    ("BISCOTTI FROLLINI", "Biscuits", 1, "350", "g"),
    ("ACQUA NAT. 6X1,5", "Still water", 6, "1.5", "l"),
    ("SUCCO ARANCIA", "Orange juice", 1, "1", "l"),
]
_UNSURE = [
    ("PREP. VEG. BIO", "Vegetable spread", 1, "180", "g"),
    ("CROST. INTEGR.", "Wholemeal rusks", 1, "", "none"),
    (
        "SF. RIC/SPIN",
        "Ricotta and spinach pastry with a rather long name for a phone",
        1,
        "",
        "none",
    ),
    ("FORM. SPALM.", "Cream cheese", 1, "", "none"),
    ("MIX SEMI", "Mixed seeds", 1, "", "none"),
    ("ERBE AROM.", "Herbs", 1, "", "none"),
]
_NOT_FOOD = [("DETERSIVO PIATTI", "Dish soap"), ("CARTA CUCINA X4", "Kitchen paper")]


def answer() -> dict:
    def line(row: tuple, sure: bool = True, food: bool = True) -> dict:
        printed, product, packs, size, unit = (*row, 1, "", "none")[:5]
        values = {"packs": packs, "size": size, "unit": unit, "food": food, "sure": sure}
        return {"printed": printed, "product": product, **values}

    lines = [line(r) for r in _SURE]
    lines += [line(r, sure=False) for r in _UNSURE]
    lines += [line(r, food=False) for r in _NOT_FOOD]
    return {"is_receipt": True, "total": "87.40", "currency": "EUR", "lines": lines}


# 096, for the pantry of `e2e_reset --with-meals`: (title, minutes, [(word, our product or "", size,
# unit)], steps). For breakfast nothing fits.
_MEALS = [
    (
        "Rice with peas",
        25,
        [
            ("rice", "Rice", "", "none"),
            ("peas", "Frozen peas", "300", "g"),
            ("Salt", "", "", "none"),
        ],
        ["Cook the rice.", "Add the peas for the last 5 minutes."],
    ),
    (
        "Pasta with spinach",
        20,
        [
            ("pasta", "Pasta", "400", "g"),
            ("spinach", "Spinach", "200", "g"),
            ("Parmesan", "Parmesan", "", "none"),
            ("Salt", "", "", "none"),
        ],
        ["Boil the pasta in salted water.", "Warm the spinach in a pan.", "Mix, and add Parmesan."],
    ),
    (
        "Butter pasta",
        15,
        [
            ("pasta", "Pasta", "700", "g"),
            ("butter", "Butter", "50", "g"),
            ("Pepper", "", "", "none"),
        ],
        ["Boil the pasta.", "Stir in the butter and the pepper."],
    ),
    (
        "Pasta with cream",
        20,
        [("pasta", "Pasta", "300", "g"), ("Cream", "", "200", "ml")],
        ["Boil the pasta.", "Warm the cream and mix."],
    ),
]
_BREAKFAST = [
    (
        "Pancakes",
        20,
        [("Flour", "", "200", "g"), ("Eggs", "", "2", "piece"), ("Fresh milk", "", "300", "ml")],
        ["Mix everything.", "Bake thin pancakes in a pan."],
    ),
    (
        "Yogurt with fruit",
        5,
        [
            ("yogurt", "Yogurt", "300", "g"),
            ("Bananas", "", "2", "piece"),
            ("Honey", "", "", "none"),
            ("Nuts", "", "50", "g"),
        ],
        ["Cut the fruit.", "Mix it with the yogurt."],
    ),
]


def meals(question: dict) -> dict:
    """The numbers are those of this question, as Claude would take them."""
    lines = {p["name"]: p["line"] for p in question["products"]}
    chosen = _BREAKFAST if question["meal"] == "breakfast" else _MEALS
    return {
        "meals": [
            {
                "title": title,
                "minutes": minutes,
                "ingredients": [
                    {"word": word, "line": lines.get(ours, 0), "size": size, "unit": unit}
                    for word, ours, size, unit in ingredients
                ],
                "steps": steps,
            }
            for title, minutes, ingredients, steps in chosen
        ]
    }


def _reply(request: httpx2.Request) -> httpx2.Response:
    body = json.loads(request.content)
    asked = body["output_config"]["format"]["schema"]["properties"]
    if "meals" in asked:
        found = meals(json.loads(body["messages"][0]["content"][0]["text"]))
    else:
        found = answer()
    message = {
        "id": "msg_e2e",
        "type": "message",
        "role": "assistant",
        "model": body["model"],
        "content": [{"type": "text", "text": json.dumps(found)}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 6_100, "output_tokens": 3_400},
    }
    return httpx2.Response(200, json=message, request=request)


def transport() -> httpx2.MockTransport:
    return httpx2.MockTransport(_reply)

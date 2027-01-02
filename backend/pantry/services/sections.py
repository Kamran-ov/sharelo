"""Where a product belongs, in the shop and at home: the group's word, else the built-in words."""

from functools import cache

from pantry.models import Place, Product, Section
from pantry.services.names import name_key

LONGEST_PHRASE = 4

_WORDS: dict[Section, str] = {
    Section.PRODUCE: """
        fruit, vegetable, apple, apricot, artichoke, asparagus, aubergine, avocado, banana, basil,
        beetroot, berries, broccoli, cabbage, carrot, cauliflower, celery, cherry, cherries,
        chili, coriander, courgette, cucumber, eggplant, fennel, garlic, ginger, grape,
        grapefruit, herbs, kiwi, leek, lemon, lettuce, lime, mandarin, mango, melon, mint,
        mushroom, nectarine, onion, orange, parsley, peach, pear, pepper, pineapple, plum,
        pomegranate, potato, pumpkin, radish, raspberry, raspberries, rocket, rosemary, rucola,
        salad, spinach, strawberry, strawberries, sweet potato, tomato, watermelon, zucchini,
        frutta, verdura, mela, mele, albicocca, albicocche, carciofo, carciofi, asparagi,
        melanzana, melanzane, basilico, cavolo, carota, carote, cavolfiore, sedano, ciliegie,
        cetriolo, cetrioli, finocchio, finocchi, aglio, zenzero, uva, pompelmo, limone, limoni,
        lattuga, insalata, mandarini, melone, menta, funghi, cipolla, cipolle, arancia, arance,
        prezzemolo, pesca, pesche, pera, pere, peperone, peperoni, ananas, prugne, patata,
        patate, zucca, ravanelli, lamponi, rosmarino, spinaci, fragola, fragole, pomodoro,
        pomodori, pomodorini, anguria, zucchina, zucchine, mirtilli""",
    Section.BAKERY: """
        bread, toast, baguette, bagel, bun, croissant, roll, tortilla, wraps, pita, cake, muffin,
        pastry, brioche, pane, panini, panino, piadina, piadine, cornetto, cornetti, focaccia,
        torta, grissini, pancarre""",
    Section.DAIRY: """
        milk, oat milk, soy milk, almond milk, egg, butter, cheese, cream, sour cream,
        cream cheese, yogurt, yoghurt, kefir, quark, mozzarella, parmesan, feta, ricotta, tofu,
        mascarpone, gorgonzola, latte, latte di soia, latte di mandorla, latte di avena, uovo,
        uova, burro, formaggio, panna, parmigiano, grana, pecorino, stracchino, scamorza""",
    Section.MEAT: """
        meat, beef, pork, chicken, turkey, lamb, veal, mince, minced meat, steak, sausage, bacon,
        ham, salami, fish, salmon, tuna steak, cod, shrimp, prawn, seafood, squid, mussels,
        carne, manzo, maiale, pollo, tacchino, agnello, vitello, macinato, bistecca, salsiccia,
        salsicce, pancetta, prosciutto, salame, speck, bresaola, mortadella, pesce, salmone,
        merluzzo, gamberi, calamari, cozze, vongole""",
    Section.FROZEN: """
        frozen, ice cream, ice cubes, frozen peas, frozen pizza, fish fingers, frozen berries,
        frozen vegetables, frozen spinach, frozen fish, surgelati, surgelato, gelato, gelati,
        piselli surgelati, pizza surgelata, bastoncini di pesce, ghiaccio""",
    Section.DRY: """
        pasta, spaghetti, penne, lasagne, noodles, rice, risotto, couscous, quinoa, bulgur, oats,
        cereal, muesli, granola, flour, yeast, baking powder, baking soda, sugar, salt,
        black pepper, spices, cinnamon, oil, olive oil, sunflower oil, vinegar, soy sauce,
        ketchup, mustard, mayonnaise, mayo, pesto, tomato sauce, tomato paste, chopped tomatoes,
        sauce, stock, stock cubes, broth, soup, beans, lentils, chickpeas, corn, peas, olives,
        capers, tuna, canned tuna, honey, jam, peanut butter, nutella, nuts, almonds, walnuts,
        raisins, seeds, coconut milk, riso, farina, lievito, zucchero, sale, pepe, spezie,
        cannella, olio, olio di oliva, aceto, salsa, senape, maionese, passata,
        passata di pomodoro, pelati, sugo, dado, brodo, fagioli, lenticchie, ceci, mais, piselli,
        olive, capperi, tonno, miele, marmellata, noci, mandorle, uvetta, avena, cereali""",
    Section.SNACKS: """
        chocolate, biscuit, cookie, crackers, chips, crisps, popcorn, candy, sweets, chewing gum,
        pretzels, snack, cioccolato, cioccolata, biscotti, patatine, caramelle, taralli,
        merendine""",
    Section.DRINKS: """
        water, sparkling water, juice, orange juice, apple juice, coffee, tea, green tea, beer,
        wine, red wine, white wine, prosecco, gin, vodka, rum, cola, coke, coca cola, lemonade,
        tonic, tonic water, soda, acqua, succo, succo di arancia, caffe, te, birra, vino,
        vino rosso, vino bianco, aranciata, spremuta, camomilla, tisana""",
    Section.HOUSEHOLD: """
        washing powder, detergent, fabric softener, dish soap, dishwasher tablets, dishwasher,
        bleach, cleaner, glass cleaner, sponge, kitchen roll, kitchen paper, paper towels,
        toilet paper, napkins, bin bags, rubbish bags, trash bags, foil, cling film,
        baking paper, candles, batteries, light bulb, matches, detersivo, ammorbidente,
        candeggina, spugna, spugne, carta igienica, carta da cucina, scottex, tovaglioli,
        sacchetti, pellicola, alluminio, carta forno, candele, pile, lampadina, lampadine,
        fiammiferi""",
    Section.CARE: """
        shampoo, conditioner, soap, hand soap, shower gel, toothpaste, toothbrush, dental floss,
        mouthwash, deodorant, razor, shaving foam, sunscreen, sun cream, hand cream, face cream,
        body lotion, cotton pads, tampons, sanitary pads, tissues, plasters, ibuprofen,
        paracetamol, vitamins, balsamo, sapone, bagnoschiuma, dentifricio, spazzolino,
        filo interdentale, collutorio, deodorante, rasoio, lamette, crema solare, crema mani,
        fazzoletti, cerotti, assorbenti, cotone""",
    Section.BABY: """
        nappies, diapers, baby food, baby wipes, wipes, baby milk, cat food, dog food,
        cat litter, pannolini, omogeneizzati, salviette, latte in polvere, cibo per gatti,
        cibo per cani, crocchette, lettiera""",
}


@cache
def _built_in() -> dict[str, Section]:
    return {name_key(w): section for section, words in _WORDS.items() for w in words.split(",")}


def guess(key: str) -> Section:
    """The longest known phrase in the name; of two as long the last, so "apple juice" is a drink.
    "carrots" is found as "carrot" and "boxes" as "box", and nothing cleverer."""
    words = "".join(c if c.isalnum() else " " for c in key).split()
    known = _built_in()
    for size in range(min(len(words), LONGEST_PHRASE), 0, -1):
        for start in range(len(words) - size, -1, -1):
            phrase = " ".join(words[start : start + size])
            for form in (phrase, phrase.removesuffix("s"), phrase.removesuffix("es")):
                if form in known:
                    return known[form]
    return Section.OTHER


def section_of(key: str, said: Product | None) -> str:
    return (said.section if said else "") or guess(key).value


# 094. Nappies and cat food are more frequent there than baby food.
NOT_FOOD = {Section.HOUSEHOLD, Section.CARE, Section.BABY}
_PLACES = {
    Section.PRODUCE: Place.FRIDGE,
    Section.DAIRY: Place.FRIDGE,
    Section.MEAT: Place.FRIDGE,
    Section.FROZEN: Place.FREEZER,
}


def is_food(key: str, said: Product | None) -> bool:
    """Only food goes into the pantry when a shopping is finished."""
    if said is not None and said.food is not None:
        return said.food
    return section_of(key, said) not in NOT_FOOD


def place_of(key: str, said: Product | None) -> str:
    built_in = _PLACES.get(section_of(key, said), Place.CUPBOARD)
    return (said.place if said else "") or built_in.value

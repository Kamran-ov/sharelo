"""SQL expressions behind expense search (032). Not a service: these are query expressions
shared by the model's index and the search filter, so the planner sees one expression."""

from django.db.models import CharField, F, Func, TextField


class SearchText(Func):
    """`public.sharelo_search_text(description, notes, merchant_key)`: folded, NULL-safe.

    The index `expense_search_trgm` is built on exactly this expression; a filter built any
    other way (e.g. `Lower(Unaccent(...))`) cannot use it."""

    function = "public.sharelo_search_text"
    output_field = TextField()

    def __init__(self) -> None:
        super().__init__(F("description"), F("notes"), F("merchant_key"))


class Fold(Func):
    """`public.sharelo_fold(text)`: the same lower + unaccent applied to the search term."""

    function = "public.sharelo_fold"
    output_field = CharField()

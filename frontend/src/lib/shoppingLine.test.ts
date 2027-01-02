import { parseShoppingLine } from "./shoppingLine";

test.each([
  // At the end, at the beginning, glued, with a comma.
  ["milk 2 l", "milk", "2", "l"],
  ["2 l milk", "milk", "2", "l"],
  ["500g flour", "flour", "500", "g"],
  ["flour 500g", "flour", "500", "g"],
  ["1,5 kg potatoes", "potatoes", "1,5", "kg"],
  ["potatoes 1.5 KG", "potatoes", "1.5", "kg"],
  ["beer 33cl", "beer", "33", "cl"],
  ["cream 2 dl", "cream", "2", "dl"],
  ["juice 750 ml", "juice", "750", "ml"],
  ["2 litres of milk", "milk", "2", "l"],
  ["1 kg di patate", "patate", "1", "kg"],
  // Pieces.
  ["6 eggs", "eggs", "6", "piece"],
  ["eggs 6", "eggs", "6", "piece"],
  ["eggs x6", "eggs", "6", "piece"],
  ["eggs x 6", "eggs", "6", "piece"],
  ["6x eggs", "eggs", "6", "piece"],
  ["lemons 3 pcs", "lemons", "3", "piece"],
  // A number with a unit says more than one without.
  ["2 apples 1 kg", "2 apples", "1", "kg"],
  ["1 kg apples 2", "apples 2", "1", "kg"],
  // Part of the name.
  ["milk", "milk", "", "piece"],
  ["milk 3.5%", "milk 3.5%", "", "piece"],
  ["7up", "7up", "", "piece"],
  ["pasta 2 packs", "pasta 2 packs", "", "piece"],
  ["vitamin b12", "vitamin b12", "", "piece"],
  ["  oat   milk  ", "oat milk", "", "piece"],
  ["of", "of", "", "piece"],
  // Nothing would be left to buy, or nothing that can be stored.
  ["500", "500", "", "piece"],
  ["2 l", "2 l", "", "piece"],
  ["500g", "500g", "", "piece"],
  ["flour 0 g", "flour 0 g", "", "piece"],
  ["flour 5000 kg", "flour 5000 kg", "", "piece"],
  ["", "", "", "piece"],
])("%j is %j, %j %s", (text, name, amount, unit) => {
  expect(parseShoppingLine(text)).toEqual({ name, amount, unit });
});

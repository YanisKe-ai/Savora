/* Testrezepte für den Kochmodus (Auftrag «Kochmodus Überarbeitung», 12.12.2026). Nur für isolierte Testprofile:
   legt drei lokale Rezepte an (Cinnamon Rolls, Karamellsauce, Zitronenpasta). Nie in echte Nutzerdaten schreiben. */
async () => {
  const ing = (amount, unit, name, group) => ({ amount, unit, name, ...(group ? { group } : {}) });
  const mk = (id, title, servings, ingredients, steps) => { const r = emptyRecipe(); r.id = id; r.title = title; r.servings = servings; r.ingredients = ingredients; r.steps = steps.map(t => ({ text: t })); return r; };
  const head = (name) => ({ amount: '', unit: '', name: name + ':' });   // Gruppenüberschrift wie beim Import
  const cin = mk('t_cin', 'Cinnamon Rolls', 6, [
    head('Teig'), ing('120', 'ml', 'Milch'), ing('4', 'g', 'Instant-Trockenhefe'), ing('1', '', 'Ei'), ing('38', 'g', 'Butter'), ing('50', 'g', 'Zucker'), ing('½', 'TL', 'Salz'), ing('250-280', 'g', 'Weizenmehl (zunächst 250 g, Rest nach Bedarf)'),
    head('Füllung'), ing('57', 'g', 'Butter, sehr weich'), ing('100', 'g', 'brauner Zucker'), ing('1', 'EL', 'Zimt'), ing('1', 'kleine Prise', 'Salz (optional)'),
    head('Übergiessen'), ing('60', 'ml', 'Vollrahm, lauwarm und flüssig'),
    head('Glasur'), ing('85', 'g', 'Frischkäse'), ing('38', 'g', 'Butter'), ing('120', 'g', 'Puderzucker'), ing('¾', 'TL', 'Vanilleextrakt'),
    head('Zusätzlich'), ing('', '', 'etwas Butter zum Einfetten'), ing('', '', 'etwas Mehl zum Ausrollen'),
  ], [
    'Lauwarme Milch mit Hefe vermischen. Ei, Butter und Zucker einrühren. Salz und zunächst 250 g Mehl untermischen. 5 Minuten ruhen lassen.',
    '5–7 Minuten kneten. Restliches Mehl nur bei Bedarf ergänzen. Der Teig soll geschmeidig und leicht klebrig bleiben.',
    'Zugedeckt an einem warmen Ort etwa 30 Minuten gehen lassen, bis sich das Volumen nahezu verdoppelt hat.',
    'Butter, braunen Zucker, Zimt und optional Salz für die Füllung verrühren. Teig auf bemehlter Fläche auf 30 × 38 cm ausrollen und gleichmässig bestreichen.',
    'Von der 30-cm-Kante aufrollen. Die 30 cm lange Rolle in sechs 5 cm breite Stücke schneiden. In eine gefettete Form von etwa 20 × 20 cm setzen.',
    'Abdecken und etwa 20 Minuten gehen lassen. Backofen auf 190 °C Ober-/Unterhitze vorheizen.',
    'Lauwarmen Vollrahm über die Schnecken giessen. Etwa 25 Minuten backen; je nach Form 20–30 Minuten. Bei starker Bräunung locker mit Alufolie abdecken. Die Mitte muss durchgebacken sein.',
    'Frischkäse und Butter cremig schlagen. Puderzucker und Vanilleextrakt einrühren. Auf die leicht abgekühlten Schnecken streichen.',
  ]);
  const kar = mk('t_kar', 'Karamellsauce', 4, [
    ing('70', 'g', 'weisser Zucker'), ing('130', 'g', 'brauner Zucker'), ing('60', 'g', 'Butter'), ing('60', 'ml', 'Vollmilch'), ing('60', 'ml', 'Vollrahm'), ing('1', 'Prise', 'Salz'),
  ], [
    'Weissen Zucker karamellisieren Den weissen Zucker gleichmässig in einer Edelstahlpfanne verteilen. Bei mittlerer Hitze etwa 8 Minuten erhitzen, bis er vollständig geschmolzen und bernsteinfarben ist. Nicht rühren, sondern die Pfanne gelegentlich vorsichtig schwenken. Die Farbe ist entscheidend: Den Zucker nicht dunkelbraun werden lassen.',
    'Butter einarbeiten Die Pfanne vom Herd nehmen. Die Butter vorsichtig dazugeben. Achtung: Die Mischung kann stark aufschäumen und spritzen. Mit einem Schwingbesen rühren, bis die Butter vollständig eingearbeitet ist.',
    'Milch und Vollrahm langsam hinzufügen; Vorsicht vor Aufschäumen.',
    'Braunen Zucker auflösen Die Pfanne zurück auf den Herd stellen und den braunen Zucker hinzufügen. Bei niedriger Hitze unter ständigem Rühren etwa 10 Minuten sanft köcheln lassen, bis sich der Zucker vollständig aufgelöst hat und die Sauce cremig ist. Sollten sich beim Hinzufügen der Milch Karamellklumpen gebildet haben, diese unter vorsichtigem Erwärmen auflösen.',
    'Mit einer Prise Salz abschmecken.',
    'Abfüllen, etwa 1 Stunde bei Raumtemperatur abkühlen lassen, anschliessend verschliessen und kühlen.',
  ]);
  const pas = mk('t_pas', 'Zitronenpasta', 2, [
    ing('200', 'g', 'Spaghetti'), ing('2', 'Zehen', 'Knoblauch'), ing('2', 'EL', 'Olivenöl'), ing('100', 'ml', 'Rahm'), ing('1', '', 'Zitrone, Saft'), ing('30', 'g', 'Parmesan'),
  ], [
    'Spaghetti 10 Minuten kochen.',
    'Knoblauch in Olivenöl 2 Minuten dünsten, dann Rahm und Zitronensaft hinzufügen.',
    'Alles mischen und mit Parmesan servieren.',
  ]);
  for (const r of [cin, kar, pas]) await dbPut(r);
  await loadRecipes();
  return [cin.id, kar.id, pas.id];
}

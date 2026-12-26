# Even Steven

A small command line program for friends who come home from a trip and want to know who owes whom.

They keep a plain text file, one line per expense, written the way people write:

    Ana paid 84.50 for dinner
    Ben paid 30 for petrol, for Ana, Ben
    Cleo paid 120 for the cabin, for everyone but Ben

- "for everyone" is meant when nobody is named after the comma.
- It works out what each person paid, what their share was, and the fewest payments that settle everything.
- Money is exact to the cent. Cents that cannot be split evenly are never lost or invented.
- A line it does not understand is named with its line number, and the rest still counts.
- It prints one compact picture in the terminal: a bar per person for paid and owed, then the payments as sentences.
- With no arguments it shows an example trip, so the first run already shows something.

Keep it small: no accounts, no network, no currencies other than one.

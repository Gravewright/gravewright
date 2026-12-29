# Treasure chests

[Documentation](../README.md) · [Português (Brasil)](../pt-BR/treasure.md) · [User guide](user-guide.md)

A chest holds items and money that players take. It shares its items, image and place on the
map with [merchants](merchants.md), and works with any game system.

## Create a chest

On the table, open **Panels → Treasure** and choose **New chest**. Only the GM creates and
changes chests. Items are added as in a [merchant](merchants.md#stock-it), without prices: each
has a quantity of at least 1 and an eye that hides it from players.

| Option | What players see |
| --- | --- |
| Neither | Nothing: they do not know that the chest exists |
| Visible while closed | The chest, its name and its image, marked as closed |
| Open to players | The description, the money and the items that are not hidden |

An item stays hidden until you show it, for example after a test. Players are not told
that something is hidden: a chest with only hidden items looks empty to them.

Merchants and chests together can be up to 200 in a campaign, with up to 300 items each.

## Put it on a map

Drag the chest to the map, or use **Place on map**. It is moved, sized and removed like a
[merchant](merchants.md#put-it-on-a-map), and a double click opens it. Without an image, its
figure shows whether it is closed, open or empty. Under the fog, in unexplored cells or in
total darkness, players neither see it nor find it in **Panels**. Distance does not matter. A
chest without a place is reached from anywhere.

## Take the loot

Each player takes what they want, without the GM's approval:

- **Items**, one or several of each. What is taken leaves the chest, and the last one goes to
  whoever takes it first.
- **Money**, any part of it.
- **Split** divides the money equally. The button shows how many shares and how much each is;
  what does not divide stays in the chest. The GM has it too.

The money is divided among one character of each player: those with a token on the map where
the players are or, when nobody has one, all of them. A character of two players counts once.
If the shares changed since the player saw them, nothing is divided. Everything taken is
recorded in the chat.

When the system declares [trade rules](modules.md#trade-rules), items and money enter the
sheets together with the chest's side, or nothing changes. Otherwise the table adjusts the
sheets by hand, and when no character is on the map the money is divided among all players.

## Integration

The `trade` domain of the [public API](api.md#merchants-and-chests) reads and changes chests.
Campaign exports, snapshots and clones treat them like merchants. This feature adds the
`gravewright_trade` migration `0002_chests`.

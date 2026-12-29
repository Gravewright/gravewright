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

## Drops of a creature

Choose a **Sheet** in the chest, or drag it from **Actors** onto the window, and the chest
becomes the drops of that sheet: only a list, which players never see and which has no place on
the map. A sheet has one list of drops.

When a token of the sheet receives the [death marker](user-guide.md#mark-a-token-as-dead), a chest appears at its
corner, and a click opens it. The marker counts whoever sets it: the GM, the combat tracker, the
system or a module.

- **Each token has its own loot**, copied from the list when it is first marked. Five goblins
  leave five loots, and taking from one changes neither the others nor the list.
- **Open to players** is on when the sheet is linked, so the loot can be taken at once. With
  only **Visible while closed**, the chest appears closed; with neither, only the GM sees it.
- **Hidden items** stay hidden in every loot. To reveal one, open the chest on the creature and
  use the eye.
- **Removing the marker** takes the loot out of reach. Marking the token again brings the same one
  back, without what was already taken. Deleting the loot makes the next marking copy the list again.
- Players reach the loot only while they see the dead token. It has the token's name, or none
  when players cannot read that name.

Changing the list does not change the loot of creatures already marked. A list without items and
money leaves nothing. Deleting a token deletes its loot; deleting the sheet keeps its list as a
closed chest. Choosing **No sheet** also makes the list a closed chest again.

## Integration

The `trade` domain of the [public API](api.md#merchants-and-chests) reads and changes chests.
Campaign exports, snapshots and clones treat them like merchants. This feature adds the
`gravewright_trade` migrations `0002_chests` and `0003_drops`. An export without actors and scenes
leaves the loot of tokens out.

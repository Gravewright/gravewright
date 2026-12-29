# Merchants

[Documentation](../README.md) · [Português (Brasil)](../pt-BR/merchants.md) · [User guide](user-guide.md)

A merchant holds items, prices and money for a campaign. It works with any game
system: the core stores quantities and amounts, and never reads a character sheet.

## Create a merchant

On the table, open **Panels → Merchants** and choose **New merchant**. Only the GM
creates and changes merchants. Each field is saved when you leave it.

| Field | Meaning |
| --- | --- |
| Image | A campaign image, chosen from the library or uploaded there |
| Money | What the merchant has. Amounts keep two decimal places |
| Currency | Up to 12 characters shown after each amount, such as `gp` |
| Buys at (%) | The share of an item's price that the merchant pays, 50 by default |
| Open to players | Players see the merchant only while this is on |

A campaign can have up to 200 merchants, with up to 300 items each.

## Stock it

**Add items** searches the campaign's items and its compendiums. You can also drag
an item from **Items** or **Compendiums** onto the window. For each one, set:

- **Price**, starting at 0.
- **Quantity**. An empty field means it never runs out.
- **The eye**, which hides the item from players.

An entry linked to a campaign item follows it: renaming the item renames the entry.
Deleting the item leaves a copy with the merchant. Compendium entries are copied when
they are added. When a system has editions, a merchant shows the items of the
selected edition and keeps the others for when it is selected again.

## What players receive

The server sends a player only open merchants: name, description, image, money,
the percentage paid and the items on display. It never sends closed merchants,
hidden items, how many are hidden, image file names or the items' own data. A player
can open an item's sheet from the shop only with permission to read that item.
Streamers see the same as players.

## Integration

The `trade` domain of the [public API](api.md#merchants) reads and changes the same
records. Campaign exports, snapshots and clones include merchants, and clone options
can omit them with `trade: false`. This feature adds the `gravewright_trade`
migration `0001_stocks`.

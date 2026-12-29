# Merchants

[Documentation](../README.md) · [Português (Brasil)](../pt-BR/merchants.md) · [User guide](user-guide.md)

A merchant holds items, prices and money for a campaign, and players buy from it and
sell to it. It works with any game system. When the system's package describes where its
sheets keep money and items, a trade changes the sheet too.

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

**Add items**, already open in an empty merchant, searches the equipment of the campaign
and of its compendiums, with the price of each. Classes, spells and creature attacks are
left out. You can also drag an item from **Items** or **Compendiums** onto the window, or
write one there with its name and price, in any system. For each one, set:

- **Price**. It starts with the item's own price, such as `15 gp` or `1.500 PO`, or at 0 when
  the item states none. It follows a campaign item until you write another.
- **Quantity**. An empty field means it never runs out.
- **The eye**, which hides the item from players.

An entry linked to a campaign item follows it: renaming the item renames the entry.
Deleting the item leaves a copy with the merchant. Compendium entries are copied when
they are added. When a system has editions, a merchant shows the items of the
selected edition and keeps the others for when it is selected again.

## Put it on a map

Drag a merchant from the window, by its card or its image, to the map. **Place on map**, the
pin in the shop's bar, puts it in the middle of the view. A merchant can have several places.

- **Double click**, or Enter with the keyboard, opens the shop.
- The GM drags it to move it. A right click has the size in cells, **Open to players** and
  **Remove from map**; Delete also removes it. The merchant itself stays.
- The GM sees a closed merchant in gray with a dashed border, and one that players cannot see
  because of the fog or unexplored cells with reduced opacity.

Players reach a merchant that has a place only where they see it: on the map they are in,
open, and outside the fog, unexplored cells and total darkness. Elsewhere, the merchant is
not in **Panels** either, and trades with it are refused. Distance does not matter. A
merchant without a place is reached from anywhere.

## Buy and sell

A player opens the merchant and sees two columns: **Buy**, with what is for sale, and
**Sell**, with what their character can sell. With more than one character, they choose
which one trades. The GM sees **Sale**, to stock and price the items, and **Purchase**, to
buy the items of the chosen character. In a narrow window, one column follows the other. Each trade happens at once, without the GM's approval, and is
recorded in the chat with the character, item, quantity and total.

- **Buying** takes the quantity from the merchant and adds the price to its money. The last
  item goes to whoever buys it first.
- **Selling** pays the merchant's share of the price, rounded down. The merchant refuses
  what it cannot pay. The item goes on display at its full price, together with an identical
  one if there is one. At 0%, the merchant does not buy.
- A trade happens only at the price the player saw. If it changed, nothing is traded.

What happens to the sheet depends on the system:

| System | Buying | Selling |
| --- | --- | --- |
| Declares [trade rules](modules.md#trade-rules) | The money leaves the sheet and the item enters it, together with the merchant's side or not at all | The player chooses from the sheet's items; the item leaves and the money enters |
| Does not | The sheet stays as it is; the table adjusts it by hand | The player writes the item, its price and the quantity; the table adjusts the sheet by hand |

With trade rules, an item without a price cannot be sold, and one sold in packs, such as 20
arrows, is sold by the full pack. Trades made by a GM through the API are recorded only for
GMs. An unlinked token's own sheet cannot trade; the character can.

## What players receive

The server sends a player only open merchants within reach: name, description, image, money,
the percentage paid and the items on display. It never sends closed merchants,
hidden items, how many are hidden, image file names or the items' own data. A player
can open an item's sheet from the shop only with permission to read that item.
Streamers see the same as players.

## Integration

The `trade` domain of the [public API](api.md#merchants-and-chests) reads and changes the same
records. Campaign exports, snapshots and clones include merchants, and clone options
can omit them with `trade: false`. This feature adds the `gravewright_trade`
migration `0001_stocks`. Places on maps are scene objects of kind `stockPins`, and need no
migration.

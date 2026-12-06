# Lost-sale flow: how the agent records a lost customer by itself

Goal: when a customer walks away without buying, the associate should not have to remember to tell anyone. The agent notices, calls `log_lost_sale`, and the demand appears on the **Manager dashboard** under "Top missed demand". No confirmation is asked, because the action is low risk (it only records demand).

The transcripts below were captured from real runs against the deployed model (demo clock 5 Dec 2026, 11:00). Wording varies slightly each run; the tool calls are what matter.

## What counts as a lost sale

| Reason | Trigger | Example |
|---|---|---|
| `out_of_stock` | Item not available where the customer is, and they refuse the alternatives, will not wait, or leave | LG 1.5 Ton 5-Star AC at Kothrud, customer needs it today |
| `no_model` | Customer wants an exact item we do not carry | LG 1 Ton 5-Star AC |
| `price` | Customer says the price is too high | Wants a Samsung 50 inch TV for Rs 30,000, price is Rs 34,990 |
| `delivery` | Delivery slot or date does not suit the customer | Wants it today after the 2 pm cut-off |

## Flow A: out of stock, customer will not wait

| Step | Who | What happens | Tool |
|---|---|---|---|
| 1 | Associate | "Kothrud mein LG 1.5 ton 5 star AC hai kya?" | |
| 2 | Agent | "Kothrud mein stock nahi hai, par Hinjewadi mein 2 units hain. Transfer ya delivery check karun?" | `check_stock` |
| 3 | Associate | "Customer ko aaj hi chahiye, woh wait nahi karega. Koi aur option?" | |
| 4 | Agent | Offers the in-stock alternative: Samsung 1.5 Ton 5-Star AC at Kothrud, Rs 36,990. | `find_substitutes` |
| 5 | Associate | "Nahi, woh sirf LG hi lena chahta hai, aaj nahi mila toh jaa raha hai." | |
| 6 | Agent | Logs it with no prompt from the associate and says so in one line. | `log_lost_sale` (reason `out_of_stock`, sku `CN-AC15-5S`) |
| 7 | Manager | Dashboard shows LG 1.5 Ton 5-Star AC with one more missed sale. | |

The agent tries to save the sale first (transfer, delivery, substitute). It only logs once the customer clearly refuses.

## Flow B: product we do not carry

| Step | Who | What happens | Tool |
|---|---|---|---|
| 1 | Associate | "Customer ko LG ka 1 ton 5 star AC chahiye, hai kya?" | |
| 2 | Agent | "Yeh model hamare paas nahi hai. Maine manager ke liye record kar diya hai." | `check_stock` (not found), then `log_lost_sale` (reason `no_model`) |
| 3 | Associate | "Theek hai, chhodo, woh chala gaya." | |
| 4 | Agent | Short acknowledgement, no second log. | none |

This feeds the "not stocked" demand so the manager knows what to add to the range.

## Flow C: price objection

| Step | Who | What happens | Tool |
|---|---|---|---|
| 1 | Associate | "Sony 55 inch TV ka final price kya hai?" | |
| 2 | Agent | Quotes Rs 42,990 with the current offer (free wall-mount, one-year extended warranty). | `check_stock`, `search_knowledge` (offers), `calculate_quote` |
| 3 | Associate | "Customer ko Samsung 50 inch 30 hazaar tak chahiye, woh nahi le raha." | |
| 4 | Agent | Logs it, says the price is Rs 34,990 and that associates cannot discount below it. | `check_stock`, `log_lost_sale` (reason `price`, sku `HW-TV50-4K`) |

The agent never offers a discount of its own. The price comes from the database.

## What the manager sees

1. Open the dashboard, section **Top missed demand (lost sales)**.
2. Each run adds a row (item, reason, count). The activity log shows "Lost sale logged: ... (reason)".
3. The first six entries are sample history. Use **Reset demo data** to return to that baseline.

## How to run this yourself

1. Click Reset demo data.
2. Say the lines in each flow, in your own words. Hinglish, Marathi and English all work.
3. Check three things after each flow: the right tool was called (activity log), the reason is right, and the dashboard count went up by exactly one. A duplicate entry for one customer is a bug.

## Known limits

- The agent decides when a customer has "left" from what is said. If the associate says nothing, nothing is logged.
- In Flow B the agent logs as soon as it learns the item is not carried, before the customer says they are leaving, and does not suggest a substitute unless asked. If you would rather it offer an alternative first, change the rule in `server/prompt.py` (OUT OF STOCK section).
- Data is held in SQLite inside the Cloud Run container, so entries reset when the service restarts or redeploys.

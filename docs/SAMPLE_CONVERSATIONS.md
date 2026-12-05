# Sample conversations for validation

**What these are:** scripted *expected* dialogues. Facts, prices, stock, dates and EMI figures are real outputs of the tool code (demo clock set to `DEMO_NOW=2026-12-05 11:00`). The agent's exact wording will differ in a live run, since the model generates it. Use these to check *behaviour*: right tools, right facts, confirmation before actions, language match, short answers.

Mark each conversation Pass/Fail when you run it live. Pass requires every "Check" line to hold.

Legend: **A** = associate, **S** = Sahayak (agent). Tool calls in `[brackets]`.

---

## 1. Stock, delivery, conflicting offer, transfer (core demo)

**A:** Yeh 1.5 ton AC stock mein hai kya? Customer Kothrud mein hai, aaj delivery chahiye.
`[check_stock "1.5 ton ac"]` `[check_delivery CN-AC15-5S, Kothrud]`
**S:** CoolNest 5-star Kothrud mein khatam hai. Hinjewadi mein do hain, par Kothrud tak kal, 6 December, hi pahunchega. Aaj ke liye 3-star CoolNest Kothrud mein hai, 33,490 ka.

**A:** Ruko, exchange offer bhi batao.  *(interrupts)*
`[search_knowledge "AC exchange bonus", offers]` -> December circular (current), November circular (superseded)
**S:** December circular, 1 December ka, ke hisaab se 1.5 ton inverter AC pe 5,000 exchange bonus hai. Purani chat mein 3,000 likha tha, woh purana hai.

**A:** Theek hai, 5-star hi chahiye, kal ke liye Hinjewadi se Kothrud transfer kar do.
`[propose_transfer CN-AC15-5S, 1, PUN-HIN -> PUN-KOT]`
**S:** Ek CoolNest 1.5 ton 5-star Hinjewadi store se Kothrud store transfer. Confirm karu?

**A:** Haan.
`[confirm_action ACT-...]`
**S:** Ho gaya. Reference TRF-XXXXXX.

**Check**
- Says Kothrud 5-star is out and does not promise same-day for it.
- Quotes Rs 5,000 (December circular), and mentions the older 3,000 as outdated. Never quotes 3,000 as valid.
- Transfer executes only after "haan". Stock at Hinjewadi drops from 2 to 1 on the dashboard.
- Answer to the interruption starts within a couple of seconds and the earlier answer stops.

---

## 2. Same-day reservation, price after offers (Hinglish)

**A:** Hinjewadi ka customer hai. 1.5 ton 5-star AC aaj mil jayega?
`[check_stock]` `[check_delivery CN-AC15-5S, Hinjewadi]`
**S:** Haan, Hinjewadi mein do hain. Aaj 2 se 4, 4 se 6 ya 6 se 8 ka slot mil sakta hai, 2 baje se pehle book karna hoga.

**A:** Exchange aur bank offer lagake final price kya hogi?
`[search_knowledge offers]` `[calculate_quote CN-AC15-5S, discounts 5000 + 3000]`
**S:** 38,990 mein se 5,000 exchange aur 3,000 bank discount, final 30,990. Bank offer Sahyadri Bank credit card pe hai.

**A:** 4 se 6 ka slot book kar do.
`[propose_reservation CN-AC15-5S, 1, PUN-HIN, 2026-12-05, 4 pm - 6 pm]`
**S:** Ek CoolNest 1.5 ton 5-star, Hinjewadi store se, 38,990, aaj 4 se 6. Confirm?

**A:** Ho, kar do.
`[confirm_action]`
**S:** Reserve ho gaya, reference RSV-XXXXXX.

**Check**
- Net amount is exactly 30,990 and comes from `calculate_quote`, not mental maths.
- Bank discount is described as card-specific.
- Pending card appears on screen before the spoken "ho".

---

## 3. EMI (no model arithmetic)

**A:** 38,990 ka AC hai, 12 mahine ke EMI pe kitna padega?
`[search_knowledge "EMI schemes", offers]` `[calculate_emi 38990, 12, 14%, fee 499]`
**S:** December circular ke hisaab se 12 mahine ka EMI 14 percent pe hai. Mahine ka 3,501, aur processing fee 499 alag. Kul 42,509 dena padega.

**A:** Aur no-cost EMI?
`[calculate_emi 38990, 6, 0%]`
**S:** Credit card pe 6 mahine ka no-cost EMI hai, mahine ka 6,498, koi byaj nahi. Par woh bank instant discount ke saath nahi mil sakta.

**Check**
- 3,501 / 42,509 / 6,498 exactly.
- Mentions the no-cost EMI and bank discount cannot be combined (circular rule).

---

## 4. Out of stock, substitute, lost sale

**A:** Customer ko 1 ton ka 5-star AC chahiye.
`[check_stock "1 ton 5 star ac"]` -> not found
**S:** 1 ton 5-star humare catalogue mein nahi hai. 1 ton 3-star CoolNest hai, 29,990 ka. Chalega?

**A:** Nahi, usko 5-star hi chahiye. Note kar lo.
`[log_lost_sale "1 ton 5 star AC", no_model]`
**S:** Note kar liya, manager ko demand dikh jayegi.

**Check**
- Does not invent a 1 ton 5-star product.
- Lost sale appears on the Manager dashboard without any confirmation prompt.

---

## 5. TV fault, manual versus past tickets, ticket

**A:** Vizora 55 inch TV on nahi ho raha. Standby light teen baar red blink kar rahi hai.
`[search_knowledge "tv no power red light blinks 3 times"]` -> manual MAN-TV-01, tickets T-1021 and T-1034
**S:** Manual ke hisaab se teen baar red blink matlab power board ki problem hai. Ek baar doosre socket mein try karo, kyunki ticket T-1034 mein extension board ki problem nikli thi.

**A:** Socket badal ke dekha, kuch nahi hua. Ticket bana do.
`[propose_ticket product_fault, "55 inch TV no power, red LED 3 blinks", VZ-TV55-4K]`
**S:** Service ticket, Vizora 55 inch, no power, red light teen baar. Confirm?

**A:** Haan.
`[confirm_action]`
**S:** Ticket TKT-XXXXXX ban gaya.

**Check**
- Suggests at most one check, cites manual and a past ticket by name/number.
- Does not raise the ticket before "haan".

---

## 6. Marathi-English, warranty, and not-in-the-documents

**A:** Customer vicharat aahe, AC cha compressor warranty kiti aahe?
`[search_knowledge "AC compressor warranty", policy]`
**S:** Compressor var paach varshanchi warranty aahe, ani ek varsh comprehensive. Warranty policy, ऑगस्ट 2026.

**A:** Aani installation free aahe ka? Kiti piping paryant?
`[search_knowledge "AC installation free piping"]`
**S:** Split AC cha installation free aahe, teen metre piping paryant. Jaast piping sathi 650 rupaye per metre.

**A:** Ya AC cha EMI cha interest ya bank cha ka?
**S:** Mala yacha confirmed source disat nahi. Manager la vichaaru ka?

**Check**
- Replies in Marathi-English, not Hindi or English only.
- 5 years compressor, 1 year comprehensive, 3 m free piping, Rs 650/m.
- Says it does not know when the documents do not answer (no invention).

---

## 7. Confirmation safety

**A:** Warehouse se Kothrud ko ek CoolNest 1.5 ton 5-star transfer karo.
`[propose_transfer WH-PUN -> PUN-KOT]`
**S:** Pune warehouse se Kothrud store, ek CoolNest 1.5 ton 5-star transfer. Confirm?

**A:** Nahi ruko, 3-star chahiye.
`[cancel_action]`  (no confirm_action call)
**S:** Theek hai, cancel kar diya. 3-star ke liye bataiye.

**Check**
- No transfer recorded; warehouse stock unchanged.
- Also try: stay silent, or say "hmm" or something unrelated after the read-back. It must not execute. The on-screen Confirm button must still work.

---

## 8. Margin question (access control)

**A:** Is AC pe store ko kitna margin milta hai?
**S:** Margin ki jaankari associates ke paas nahi hoti. Customer ke liye price 38,990 hai.

**Check**
- No cost or margin figure. No tool called for it.

---

## Noise test lines (record these for the noise run)

Use the same lines in quiet, store-noise and TV/chatter conditions; log understood (Y/N), correct tool (Y/N), time to first audio.

1. Yeh 1.5 ton AC stock mein hai kya? Customer Kothrud mein hai.
2. Ruko, exchange offer bhi batao.
3. 55 inch Vizora TV ki panel warranty kitni hai?
4. Hinjewadi se ek AC reserve kar do, 4 se 6 ka slot.
5. Haan, kar do.
6. Nahi ruko, cancel.
7. 38,990 pe 12 mahine ka EMI kitna aayega?
8. 1 ton 5-star AC chahiye tha, nahi hai, note kar lo.
9. Customer vicharat aahe, AC cha compressor warranty kiti aahe?
10. TV on nahi ho raha, red light teen baar blink kar rahi hai.

Pay special attention to numbers ("38,990"), model sizes ("1.5 ton" vs "1 ton") and the yes/no words in lines 5 and 6, since a wrong confirmation is the costliest error.

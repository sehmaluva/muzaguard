# MuzaGuard IKS Reporting Menus (USSD and WhatsApp)

## 1. IKS groups

The 20 indicators are grouped into five groups. No group has more than five signs, so each fits one USSD screen.

| Group | English | ChiShona | Signs |
|---|---|---|---|
| 1 | Birds | Shiri | 1, 6, 8, 9, 11 |
| 2 | Insects and frogs | Zvipembenene nematatya | 12, 13, 14 |
| 3 | Plants and fruit | Miti nemichero | 2, 15, 16, 17, 18 |
| 4 | Sky, wind and rain | Denga, mhepo nemvura | 3, 4, 7, 10, 19 |
| 5 | River water | Mvura yemurwizi | 5, 20 |

| Code | Group | English label | ChiShona label |
|---|---|---|---|
| B1 | Birds | Storks circling (Nov-Dec) | Mashuramurove achitenderera (Nov-Dec) |
| B2 | Birds | Rain bird calling nonstop | Shiri yemvura ichingorira |
| B3 | Birds | Many swallows arrive | Nyenganyenga dzauya dzakawanda |
| B4 | Birds | Weavers avoid valley reeds | Shiri dzinoruka dzarega tsanga dzemupata |
| B5 | Birds | Black birds fly fast to hills | Shiri nhema dzichimhanyira kumakomo |
| I1 | Insects and frogs | Ants on the move | Masvosve achifamba |
| I2 | Insects and frogs | Many butterflies | Shavishavi dzakawanda |
| I3 | Insects and frogs | Frogs calling at night | Matatya achirira usiku |
| P1 | Plants and fruit | Lots of hwakwa fruit | Hwakwa yakawanda |
| P2 | Plants and fruit | Plants turning deep green | Miti yasvibira zvakanyanya |
| P3 | Plants and fruit | Tamarind full of flowers | Tamarind ine maruva mazhinji * |
| P4 | Plants and fruit | Many mangoes | Mango dzakawanda |
| P5 | Plants and fruit | Much bamboo by the river | Mushenjere wakawanda parwizi * |
| S1 | Sky, wind and rain | East wind before a storm | Mhepo yekumabvazuva isati yanaya |
| S2 | Sky, wind and rain | Heavy rain over 4 hours | Mvura yakanyanya kupfuura maawa mana |
| S3 | Sky, wind and rain | Dark rain clouds | Makore matema emvura |
| S4 | Sky, wind and rain | West wind | Mhepo yekumadokero |
| S5 | Sky, wind and rain | Ring around the moon | Mwedzi une denderedzwa |
| R1 | River water | River above tree marks | Rwizi rwapfuura mavara pamiti |
| R2 | River water | River roaring louder | Rwizi rwuchitinhira zvikuru |

(*) Check these ChiShona words with a knowledge holder before use. Only Mashuramurove and hwakwa are names documented in Zimbabwean Shona sources; all other ChiShona labels are draft translations.

## 2. USSD flow

Each screen stays under 160 characters. The language is already known, so the user is never asked to pick it.

**How the language is known**
- Each registered reporter has a saved language (English or ChiShona) on their profile, set at registration by the coordinator or from their first WhatsApp choice.
- When a session starts, the backend looks up the caller's phone number and uses that saved language.
- If the number is not registered yet, the menu opens in ChiShona (the most common language in Muzarabani), and that becomes the saved language.
- Option 4 on the main menu changes the saved language. It is only there for the rare user who wants to switch.

**Screen 1: Main menu**
| English | ChiShona |
|---|---|
| 1. Report a sign<br>2. Flood risk now<br>3. Help<br>4. ChiShona<br>0. Exit | 1. Taura chiratidzo<br>2. Njodzi yemafashama izvozvi<br>3. Rubatsiro<br>4. English<br>0. Buda |

**Screen 2: Pick a group**
| English | ChiShona |
|---|---|
| What did you see?<br>1. Birds<br>2. Insects and frogs<br>3. Plants and fruit<br>4. Sky, wind and rain<br>5. River water<br>0. Back | Waona chii?<br>1. Shiri<br>2. Zvipembenene nematatya<br>3. Miti nemichero<br>4. Denga, mhepo nemvura<br>5. Mvura yemurwizi<br>0. Dzokera |

**Screen 3: Pick a sign** (example for Birds)
| English | ChiShona |
|---|---|
| 1. Storks circling<br>2. Rain bird calling<br>3. Many swallows<br>4. Weavers avoid reeds<br>5. Black birds to hills<br>0. Back | 1. Mashuramurove<br>2. Shiri yemvura ichirira<br>3. Nyenganyenga zhinji<br>4. Shiri dzinoruka<br>5. Shiri nhema kumakomo<br>0. Dzokera |

**Screen 4: How sure are you?** (confidence 1 to 5)
| English | ChiShona |
|---|---|
| How sure are you?<br>1. Not sure<br>2. A little<br>3. Fairly sure<br>4. Sure<br>5. Very sure | Une chokwadi zvakadii?<br>1. Handina chokwadi<br>2. Zvishoma<br>3. Zvakati<br>4. Ndine chokwadi<br>5. Ndine chokwadi chose |

**Screen 5: Confirm**
| English | ChiShona |
|---|---|
| Send: Storks circling, Very sure?<br>1. Yes<br>2. No | Tumira: Mashuramurove, Ndine chokwadi chose?<br>1. Hongu<br>2. Kwete |

**End screen**
| English | ChiShona |
|---|---|
| END Thank you. Your report was received. | END Maita basa. Taona chiziviso chenyu. |

Fast path for regular users: `*code*1*1*1*5#` (Report, Birds, Storks, Very sure).

## 3. WhatsApp flow

Uses WhatsApp interactive messages (reply buttons for up to 3 options, list messages for up to 10 rows).

1. **First message (any text).** If the number already has a saved language, go straight to the main menu. If not, send reply buttons: `English` / `ChiShona`. Save the choice against the phone number, and USSD uses the same saved language.
2. **Main menu (list message).** Rows: Report a sign / Flood risk now / Help / Change language. ChiShona: Taura chiratidzo / Njodzi izvozvi / Rubatsiro / Shandura mutauro.
3. **Pick a group (list message).** The five groups as rows.
4. **Pick a sign (list message).** The signs in that group, with the short label as the row title and the longer label as the row description.
5. **How sure (list message).** The five confidence levels.
6. **Confirm (reply buttons).** Send / Change / Cancel. ChiShona: Tumira / Chinja / Kanzura.
7. **Thank-you text** in the saved language.

**Language rules**
- The saved language is used for every prompt, list title, row and button.
- Typing `menu` or `menyu` at any time returns to the main menu.
- Typing `english` or `shona` / `chishona` switches the language and resends the current step.
- Unknown text gets the main menu again in the saved language.

## 4. Data saved per report

Each report stores the same fields from both channels: phone number (for distinct-reporter counting), channel (USSD or WhatsApp), language, indicator code (for example B1), group, confidence (1 to 5) and time. Under Chapter 3, two or more distinct reporters with confidence 3 or higher within 12 hours, while the water is rising, raise the risk level one step.

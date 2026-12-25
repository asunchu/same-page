# Same Page in Codex (not released yet)

## Install

1. Run `codex plugin marketplace add /path/to/this/folder`.
2. Run `codex plugin add same-page@same-page`.
3. Start `codex`.
4. Type `/hooks`.
5. Trust the two Same Page hooks. Without this, Codex is not reminded to draw. An update that changes them needs trust again.

## Check it

1. Type: `I want to plan a small herb garden on my balcony. It gets sun only in the morning, and I always forget to water.`
2. Open the link that Codex gives you. The board should show cards about sun and water.
3. Type: `Which is better, pots or a planter box?` A new picture should appear on top.
4. Drag or rename a card.
5. Type: `What did I just change?` Codex should name your change.

## Remove

Run `codex plugin remove same-page@same-page`.

## Results

Measured on 24 December 2026 with Codex 0.178.0 and gpt-6.3-astra. The conversations and the judge are the same as for Claude Code. The developer's own Codex instructions and skills were on.

| Conversations not used for tuning, medium thinking | Before the Codex fixes | Now |
| --- | --- | --- |
| Total score | 0.879 | 0.898 |
| Draws at the right time | 1.00 | 1.00 |
| Fitting kind of picture | 1.00 | 1.00 |
| Shows what you said | 0.87 | 0.86 |
| Speed | 0.38 | 0.51 |
| Average reply | 28 words | 21 words |

On the seven hard practice conversations, "ultra" thinking scored 0.92. Its first drawing took 4.5 seconds (median).

| One conversation of about six messages | Without | With |
| --- | --- | --- |
| New input tokens | 5,282 | 7,771 |
| Reused input tokens | 65,968 | 153,637 |
| Output tokens | 1,119 | 885 |
| Seconds per message | 8.5 | 12.2 |
| Words per reply | 141 | 22 |

| "Wait, where are we?" | Questions answered | Words to read |
| --- | --- | --- |
| The last reply, without Same Page | 46% | 146 |
| The whole chat, without Same Page | 86% | 1,017 |
| The board and the last reply | 69% | 272 |

## Limits

- The evaluations load Same Page into Codex for one run at a time. They do not use an installed copy.
- "Shows what you said" is the weakest quality score.
- Some global instructions tell Codex to read a skill before it makes a diagram. Same Page says that a board sketch does not need one.
- Codex voice has not been tested from start to end.
- Before 0.2.2, an install from a local folder copied the whole project. Codex then took up to a minute or more to list hooks. Voice could not start while a hook was being trusted. An install now copies only `plugin/`.

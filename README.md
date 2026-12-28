# Same Page

A picture that grows while you talk with your agent.

Talking an idea through with an agent is fast. Keeping up with it is hard: the answers are long, and you lose the thread. Same Page keeps one shared picture beside the conversation. **You talk, and the agent draws.** The picture carries the idea, so the replies stay short.

![A long text answer beside a short answer with a picture. Then the picture grows, changes and is corrected as a person asks why AI agents forget.](docs/video/same-page.gif)

**Lost the thread of a long agent answer? Here, one picture grows beside the talk.** The video lasts just over a minute and has no sound. [Download it as MP4](docs/video/same-page.mp4?raw=true).

*The board is the real page. The conversation and its drawings are scripted, with a wait of about 3.6 seconds before each drawing.*

## Try it

You need Claude Code and Python 3. In Claude Code, on version 2.1.275 or later:

```
/plugin install same-page --marketplace asunchu/same-page
```

To try it without installing, clone this repository and run:

```bash
claude --plugin-dir ./same-page/plugin
```

Start talking about anything. The agent gives you a link to the board with its first drawing. To see what is on a board later, open the same link.

The plugin starts by itself in each new session. Boards stay on your computer, in `~/.same-page/boards`.

## What it does

- **It picks the kind of picture.** Idea map, workflow, architecture, message sequence, comparison, timeline, chart, app mock-up or free sketch.
- **It keeps every picture.** A new kind of question starts a new picture on top. The earlier ones stay below.
- **It shows change.** When you work on something that exists already, it marks the parts that are new, changed or going.
- **It can be replayed.** Drag the slider to see how the idea grew.
- **You can correct it.** Move, edit or delete anything. The agent sees your change at its next turn, and is told to build on it.

The canvas is [Excalidraw](https://github.com/excalidraw/excalidraw). It runs on your computer, and the page loads nothing from the internet.

## How well it works

Measured on 24 December 2026 with scripted conversations, most of them not about software. The scores run from 0 to 1. All of this comes from small tests with models as judges, so read it as a guide.

**The instructions improved by testing.** Three rounds compared rewrites on 15 practice conversations. The best one was then scored once on 12 conversations that had not been used for tuning.

| Conversations not used for tuning | First version | Now |
| --- | --- | --- |
| Total score | 0.914 | 0.947 |
| Draws at the right time | 0.96 | 1.00 |
| Fitting kind of picture | 0.97 | 1.00 |
| Shows what you said | 0.95 | 0.92 |
| Speed | 0.67 | 0.76 |
| Average reply | 41 words | 27 words |

The one score that fell is "shows what you said". The difference may be noise, but it is the one to watch.

**What it costs.** This is one conversation of about six messages, against the same conversation without Same Page. Prices are list prices.

| Model | Without | With | Extra | First drawing | Total score | Words per reply |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku | $0.009 | $0.009 | 9% | 3.5 s | 0.84 | 272 → 36 |
| Sonnet | $0.104 | $0.137 | 31% | 3.5 s | 0.95 | 170 → 27 |
| Opus | $0.228 | $0.275 | 20% | 4.2 s | 0.95 | 238 → 32 |

On Sonnet that is about 325,000 tokens for the conversation. About 303,000 of them are earlier text that is read again from the cache at a lower price. The agent itself writes about 2,900.

**"Wait, where are we?"** A fresh model stood in for a person who had lost the thread. It answered questions about the goal, the decisions, the open points and the latest change, from one view only.

| What it could see | Questions answered | Words to read |
| --- | --- | --- |
| The last reply, without Same Page | 34% | 169 |
| The whole chat, without Same Page | 86% | 1,213 |
| The board and the last reply | 71% | 333 |

This used seven conversations, once each. A model reads the board as text, so it does not prove that a person finds the board easier.

**The link to the picture.** Once there is a picture, every reply must end with a link that opens it. The evaluations open each link and check that it holds this conversation's board. On 28 December 2026, all 31 practice replies passed with Claude Code, and all 31 with Codex. Version 0.1.1 passed 0 of 4. This score stays out of the total, so older totals still compare.

## What is not done

- **Opening by itself.** The agent is asked to open the first picture beside the conversation. The evaluations cannot see if an app does that, or if it opens the link inside the app.

- **Voice calls.** Many turns in a voice call are answered by the voice assistant and never reach the session, so the board misses them. Hooks on voice turns have not been tested.
- **Other agents.** Claude Code and Codex are tested. See [Same Page in Codex](docs/codex.md). The board is a standard MCP server, so others should be able to use it. [The research notes](docs/research.md) say what each one allows.
- **Clicking inside an app mock-up** has not been confirmed.
- **The model is not fixed.** The drawing uses the model of your session. A separate, cheaper model for drawing has not been tried.

## Safety

- The page and its server answer only on your own computer, and refuse requests from other websites.
- Board files are readable only by your account. A board's address holds a random id, so treat the link as private.
- App mock-ups run sealed: they cannot reach the board or load anything from outside.
- **Do not use it on a computer you share with people you do not trust.** Same Page checks that the page is its own before it gives you the link. Another account could still take over the port later, after the session that serves the page ends.

## How it is built

| Part | What it is |
| --- | --- |
| `plugin/` | Everything that an install copies, and nothing else. |
| `plugin/server/same_page.py` | The board, the MCP server, the page server and the hooks. Python only. |
| `plugin/instructions.md`, `plugin/reminder.md` | What the agent is told at the start, and with each message. |
| `web/` | The page. `npm install` and `npm run build` rebuild it. The built copy is in `plugin/web/dist`. |
| `evals/run.py`, `evals/codex.py` | Score conversations with Claude Code or Codex, including the link in each reply. |
| `evals/climb.py` | Compares copies of the plugin and says if one is really better. A copy that loses links never wins. |
| `evals/cost.py` | Compares tokens, price and time with and without Same Page. |
| `evals/where.py` | The "wait, where are we?" test. |
| `docs/video/` | The demo video. `npm install` and `npm run record` there rebuild it. |
| `tests/` | `python3 -m unittest discover tests` |

The evaluations use your own Claude account and count against your usage.

`demo.html` is a first attempt. It is not used any more.

## Licence

Same Page is under the [MIT licence](LICENSE). The built page includes Excalidraw and other open source work. Their licences are in [plugin/web/dist/THIRD_PARTY_LICENSES.txt](plugin/web/dist/THIRD_PARTY_LICENSES.txt).
